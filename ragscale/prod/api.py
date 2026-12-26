"""Deployable stateless FastAPI application; production dependencies are required."""
from contextlib import asynccontextmanager
from pathlib import Path
from threading import BoundedSemaphore
import hmac,json,logging,uuid
from fastapi import FastAPI,Depends,HTTPException,Request
from fastapi.responses import FileResponse,PlainTextResponse,JSONResponse
from fastapi.security import HTTPBearer,HTTPAuthorizationCredentials
from pydantic import BaseModel,Field
from typing import Literal
from .config import Settings,Auth,DependencyError
from .clients import Qdrant,Models,LLM
from .cache import SharedCache
from .service import Pipeline

log=logging.getLogger("ragscale.production")
class Query(BaseModel):
    query:str=Field(min_length=1,max_length=1500)
    mode:Literal["optimized"]="optimized"
    k:int=Field(default=5,ge=1,le=10)
    use_cache:bool=True


class BodyLimit:
    def __init__(self,app,limit=16384):
        self.app=app;self.limit=limit
    async def __call__(self,scope,receive,send):
        if scope["type"]!="http" or scope.get("method")!="POST":
            return await self.app(scope,receive,send)
        # Buffer at most 16 KiB before handing to FastAPI; no model/document uploads through query API.
        body=bytearray()
        while True:
            message=await receive()
            if message["type"]=="http.disconnect":return
            body.extend(message.get("body",b""))
            if len(body)>self.limit:
                response=JSONResponse(status_code=413,content={"detail":"Request too large"})
                return await response(scope,receive,send)
            if not message.get("more_body",False):break
        sent=False
        async def replay():
            nonlocal sent
            if not sent:
                sent=True;return {"type":"http.request","body":bytes(body),"more_body":False}
            return await receive()
        return await self.app(scope,replay,send)

def create_app(settings=None,pipeline=None):
    @asynccontextmanager
    async def lifespan(app):
        s=settings or Settings.from_env()
        app.state.settings=s
        app.state.auth=Auth(json.loads(s.keys))
        app.state.pipe=pipeline or Pipeline(s,Qdrant(s),Models(s),LLM(s),SharedCache(s))
        app.state.semaphore=BoundedSemaphore(s.max_inflight)
        try:yield
        finally:app.state.pipe.close()
    app=FastAPI(title="RAGScale Enterprise Production",version="3.0.0",lifespan=lifespan,docs_url="/docs")
    app.add_middleware(BodyLimit)
    bearer=HTTPBearer(auto_error=False)
    def principal(request:Request,credential:HTTPAuthorizationCredentials|None=Depends(bearer)):
        p=request.app.state.auth.authenticate(credential.credentials) if credential else None
        if not p:raise HTTPException(401,"Invalid credentials",headers={"WWW-Authenticate":"Bearer"})
        return p
    @app.middleware("http")
    async def security_headers(request,call_next):
        response=await call_next(request)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Referrer-Policy"]="no-referrer"
        if request.url.path in ("/","/console.css","/console.js"):
            response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"
        return response
    @app.exception_handler(DependencyError)
    async def upstream(request,exc):
        request.app.state.pipe.metrics.inc("dependency","failure")
        return JSONResponse(status_code=503,content={"detail":"Dependency unavailable; retry later"},headers={"Retry-After":"5"})
    @app.get("/",include_in_schema=False)
    def home():return FileResponse(Path(__file__).parent.parent/"static"/"production.html")
    @app.get("/console.css",include_in_schema=False)
    def css():return FileResponse(Path(__file__).parent.parent/"static"/"console.css",media_type="text/css")
    @app.get("/console.js",include_in_schema=False)
    def js():return FileResponse(Path(__file__).parent.parent/"static"/"console.js",media_type="application/javascript")
    @app.get("/health")
    def health():return {"status":"ok","profile":"production"}
    @app.get("/ready")
    def ready(request:Request):
        request.app.state.pipe.ready()
        return {"status":"ready"}
    @app.get("/session")
    def session(p=Depends(principal)):
        return {"tenant":p.tenant,"subject":p.subject,"groups":list(p.groups),"profile":"production"}
    @app.get("/metrics")
    def stats(request:Request,p=Depends(principal)):return request.app.state.pipe.counters(p)
    @app.get("/internal/metrics",include_in_schema=False)
    def metrics(request:Request,credential:HTTPAuthorizationCredentials|None=Depends(bearer)):
        if not credential or not hmac.compare_digest(credential.credentials.encode(),request.app.state.settings.metrics_token.encode()):
            raise HTTPException(401,"Invalid scrape token")
        return PlainTextResponse(request.app.state.pipe.metrics.exposition(),media_type="text/plain; version=0.0.4")
    @app.post("/query")
    def query(body:Query,request:Request,p=Depends(principal)):
        pipe=request.app.state.pipe
        if not pipe.cache.rate(p):
            pipe.metrics.inc("request","rate_limited")
            raise HTTPException(429,"Rate limit exceeded",headers={"Retry-After":"60"})
        if not request.app.state.semaphore.acquire(blocking=False):
            pipe.metrics.inc("request","overloaded")
            raise HTTPException(503,"Busy; retry later",headers={"Retry-After":"2"})
        rid=uuid.uuid4().hex;pipe.metrics.active(1)
        try:
            with pipe.metrics.time("request"):
                result=pipe.ask(p,body.query,body.k,body.use_cache)
            pipe.metrics.inc("request","ok")
            log.info("rag_request request_id=%s status=%s latency_ms=%.2f",rid,result["status"],result["latency_ms"])
            return {**result,"request_id":rid}
        except ValueError:
            pipe.metrics.inc("request","invalid")
            raise HTTPException(400,"Invalid query")
        except Exception:
            pipe.metrics.inc("request","failed")
            raise
        finally:
            pipe.metrics.active(-1);request.app.state.semaphore.release()
    return app
app=create_app()
