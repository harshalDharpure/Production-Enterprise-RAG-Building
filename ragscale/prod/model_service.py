"""Private Sentence Transformers service, isolated from the RAG API process."""
import hmac,os
from contextlib import asynccontextmanager
from threading import BoundedSemaphore
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.security import HTTPBearer,HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

class Embed(BaseModel):
    texts:list[str]=Field(min_length=1,max_length=64)
    kind:Literal["query","document"]="query"
class Rerank(BaseModel):
    query:str=Field(min_length=1,max_length=1500)
    texts:list[str]=Field(min_length=1,max_length=64)
@asynccontextmanager
async def lifespan(app):
    from sentence_transformers import SentenceTransformer,CrossEncoder
    import torch
    state=app.state
    state.key=os.environ["MODEL_API_KEY"]
    if len(state.key)<32:raise ValueError("model API key must be at least 32 characters")
    state.names={"embed_model":os.getenv("EMBED_MODEL","BAAI/bge-small-en-v1.5"),"embed_revision":os.getenv("EMBED_REVISION","main"),"embed_query_prefix":os.getenv("EMBED_QUERY_PREFIX","Represent this sentence for searching relevant passages: "),"rerank_model":os.getenv("RERANK_MODEL","cross-encoder/ms-marco-MiniLM-L-6-v2"),"rerank_revision":os.getenv("RERANK_REVISION","main")}
    device=os.getenv("MODEL_DEVICE","cpu")
    state.embed=SentenceTransformer(state.names["embed_model"],revision=state.names["embed_revision"],device=device,trust_remote_code=False)
    state.rerank=CrossEncoder(state.names["rerank_model"],revision=state.names["rerank_revision"],device=device,trust_remote_code=False,max_length=512)
    state.names["dimension"]=state.embed.get_sentence_embedding_dimension()
    state.sigmoid=torch.nn.Sigmoid()
    state.slots=BoundedSemaphore(int(os.getenv("MODEL_CONCURRENCY","2")))
    yield
app=FastAPI(title="RAGScale Private Model Service",lifespan=lifespan,docs_url=None,redoc_url=None)
bearer=HTTPBearer(auto_error=False)
def auth(request:Request,c:HTTPAuthorizationCredentials|None=Depends(bearer)):
    if not c or not hmac.compare_digest(c.credentials.encode(),request.app.state.key.encode()):raise HTTPException(401,"Invalid credentials")
def bounded(texts,limit=2000):
    if any(not x.strip() or len(x)>limit for x in texts):raise HTTPException(400,"Invalid text length")
@app.get("/health")
def health():return {"status":"ok"}
@app.get("/ready",dependencies=[Depends(auth)])
def ready(request:Request):return request.app.state.names
@app.post("/embed",dependencies=[Depends(auth)])
def embed(body:Embed,request:Request):
    bounded(body.texts);state=request.app.state
    prefix=state.names["embed_query_prefix"] if body.kind=="query" else ""
    texts=[prefix+x for x in body.texts]
    token_ids=state.embed.tokenizer(texts,truncation=False,add_special_tokens=True)["input_ids"]
    if any(len(x)>state.embed.max_seq_length for x in token_ids):raise HTTPException(422,"Text exceeds embedding token budget")
    if not state.slots.acquire(False):raise HTTPException(503,"Model busy")
    try:return {"vectors":state.embed.encode(texts,normalize_embeddings=True,batch_size=16,show_progress_bar=False).tolist()}
    finally:state.slots.release()
@app.post("/rerank",dependencies=[Depends(auth)])
def rerank(body:Rerank,request:Request):
    bounded(body.texts);state=request.app.state
    if not state.slots.acquire(False):raise HTTPException(503,"Model busy")
    try:
        scores=state.rerank.predict([(body.query,x) for x in body.texts],batch_size=16,activation_fn=state.sigmoid,show_progress_bar=False)
        return {"scores":scores.tolist()}
    finally:state.slots.release()
