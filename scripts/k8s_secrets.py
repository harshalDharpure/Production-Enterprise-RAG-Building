"""Render Kubernetes secret manifests directly to kubectl stdin. Never commit output."""
import argparse,json,shlex
from pathlib import Path

def envfile(path):
    result={}
    for line in Path(path).read_text().splitlines():
        if not line.strip() or line.startswith("#"):continue
        key,val=line.split("=",1)
        result[key]=shlex.split(val)[0]
    return result

def secret(name,keys,env):
    return {"apiVersion":"v1","kind":"Secret","metadata":{"name":name,"namespace":"ragscale"},"type":"Opaque","stringData":{k:env[k] for k in keys}}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--env",default=".env.production");a=p.parse_args()
    e=envfile(a.env);e.update(QDRANT_URL="http://qdrant:6333",MODEL_URL="http://models:8001",LLM_URL="http://vllm:8002/v1")
    names=["QDRANT_URL","QDRANT_API_KEY","REDIS_URL","MODEL_URL","MODEL_API_KEY","EMBED_MODEL","EMBED_REVISION","EMBED_QUERY_PREFIX","EMBED_DIM","RERANK_MODEL","RERANK_REVISION","LLM_URL","LLM_API_KEY","LLM_MODEL","LLM_REVISION","QDRANT_SHARDS","QDRANT_REPLICAS","QDRANT_WRITE_CONSISTENCY","METRICS_TOKEN","RAG_KEYS","MAX_INFLIGHT","REQUESTS_PER_MINUTE","DEPENDENCY_TIMEOUT_S"]
    items=[secret("ragscale-runtime",names,e),secret("ragscale-operator",["QDRANT_ADMIN_KEY","REDIS_PASSWORD"],e),secret("ragscale-models",["MODEL_API_KEY","EMBED_MODEL","EMBED_REVISION","EMBED_QUERY_PREFIX","RERANK_MODEL","RERANK_REVISION"],e),secret("ragscale-vllm",["HF_CHAT_MODEL","LLM_MODEL","LLM_REVISION","LLM_API_KEY"],e),secret("ragscale-monitoring",["METRICS_TOKEN","GRAFANA_PASSWORD"],e)]
    print(json.dumps({"apiVersion":"v1","kind":"List","items":items}))
if __name__=="__main__":main()
