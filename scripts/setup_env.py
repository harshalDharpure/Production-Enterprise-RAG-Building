"""Generate a non-committed environment file and Prometheus token/Redis config."""
import argparse,json,os,secrets
from pathlib import Path

def token():return secrets.token_hex(32)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",default=".env.production")
    args=p.parse_args()
    path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():raise SystemExit("Refusing to overwrite existing secrets")
    qdrant,admin,redis,models,llm,metrics,acme,northwind,reader=(token() for _ in range(9))
    values={
      "QDRANT_URL":"http://qdrant-router:6333","QDRANT_API_KEY":qdrant,"QDRANT_ADMIN_KEY":admin,
      "REDIS_PASSWORD":redis,"REDIS_URL":f"redis://:{redis}@redis:6379/0",
      "MODEL_URL":"http://models:8001","MODEL_API_KEY":models,
      "EMBED_MODEL":"BAAI/bge-small-en-v1.5","EMBED_REVISION":"main","EMBED_QUERY_PREFIX":"Represent this sentence for searching relevant passages: ","EMBED_DIM":"384",
      "RERANK_MODEL":"cross-encoder/ms-marco-MiniLM-L-6-v2","RERANK_REVISION":"main",
      "LLM_URL":"http://vllm:8002/v1","LLM_API_KEY":llm,"LLM_MODEL":"ragscale-chat","LLM_REVISION":"main",
      "HF_CHAT_MODEL":"Qwen/Qwen2.5-1.5B-Instruct","QDRANT_SHARDS":"3","QDRANT_REPLICAS":"2","QDRANT_WRITE_CONSISTENCY":"2",
      "METRICS_TOKEN":metrics,"RAG_KEYS":json.dumps({"acme-engineer":{"token":acme,"tenant":"acme","groups":["engineering"]},"acme-reader":{"token":reader,"tenant":"acme","groups":[]},"northwind-user":{"token":northwind,"tenant":"northwind","groups":[]}},separators=(",",":")),
      "GRAFANA_PASSWORD":token(),"MAX_INFLIGHT":"8","REQUESTS_PER_MINUTE":"300","DEPENDENCY_TIMEOUT_S":"30"}
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,"w") as f:
        for k,v in values.items():f.write(f"{k}='{v}'\n")
    secret_dir=Path("secrets");secret_dir.mkdir(mode=0o700,exist_ok=True)
    os.chmod(secret_dir,0o700)
    metric_file=secret_dir/"prometheus-token"
    fd=os.open(metric_file,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,"w") as f:f.write(metrics+"\n")
    os.chmod(metric_file,0o444)
    print(f"Generated {path} and {metric_file}. Use the RAG_KEYS entry for the browser token; never commit these files.")
if __name__=="__main__":main()
