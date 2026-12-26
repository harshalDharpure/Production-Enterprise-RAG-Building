import hmac
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from .engine import Engine

STATIC=Path(__file__).parent/"static"

def create_app(data_dir=None,extra=None,remote=True,keys=None):
    if keys is None:
        keys=json.loads(os.getenv("RAGSCALE_KEYS",'{"acme":"acme-demo-token","northwind":"northwind-demo-token"}'))
    if not isinstance(keys,dict) or not keys or any(not isinstance(k,str) or not isinstance(v,str) or not v for k,v in keys.items()) or len(set(keys.values()))!=len(keys):
        raise ValueError("RAGSCALE_KEYS must map tenants to distinct non-empty bearer tokens")
    @asynccontextmanager
    async def lifespan(app):
        app.state.engine=Engine(data_dir or os.getenv("RAGSCALE_DATA_DIR",".ragscale"),extra=extra if extra is not None else int(os.getenv("RAGSCALE_EXTRA_DOCS","0")),remote=remote)
        yield
        app.state.engine.close()
    app=FastAPI(title="RAGScale Enterprise",version="0.1.0",lifespan=lifespan)
    bearer=HTTPBearer(auto_error=False)
    def tenant(credentials: HTTPAuthorizationCredentials|None=Depends(bearer)):
        if credentials:
            for name,token in keys.items():
                if hmac.compare_digest(credentials.credentials.encode(),token.encode()):
                    return name
        raise HTTPException(401,"Invalid bearer token",headers={"WWW-Authenticate":"Bearer"})
    class Query(BaseModel):
        query: str=Field(min_length=1,max_length=1500)
        mode: Literal["baseline","optimized"]="optimized"
        k: int=Field(default=5,ge=1,le=20)
        use_cache: bool=True
    @app.get("/",include_in_schema=False)
    def home():
        return FileResponse(STATIC/"production.html")
    @app.get("/classic",include_in_schema=False)
    def classic():return FileResponse(STATIC/"index.html")
    @app.get("/console.css",include_in_schema=False)
    def css():return FileResponse(STATIC/"console.css",media_type="text/css")
    @app.get("/console.js",include_in_schema=False)
    def js():return FileResponse(STATIC/"console.js",media_type="application/javascript")
    @app.get("/health")
    def health():
        return {"status":"ok","profile":"local-lab"}
    @app.get("/ready")
    def ready():return {"status":"ready"}
    @app.get("/session")
    def session(user: str=Depends(tenant)):return {"tenant":user,"subject":user,"groups":[],"profile":"local-lab"}
    @app.get("/metrics")
    def metrics(user: str=Depends(tenant)):
        return app.state.engine.metrics(user)
    @app.post("/query")
    def query(body: Query,user: str=Depends(tenant)):
        try:
            return app.state.engine.ask(user,body.query,body.mode,body.k,body.use_cache)
        except ValueError as exc:
            raise HTTPException(400,"Invalid request") from exc
    return app
app=create_app()
