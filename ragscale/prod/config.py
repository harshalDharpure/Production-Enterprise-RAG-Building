"""Production configuration and server-derived authorization scopes."""
import hashlib, hmac, json, os, re
from dataclasses import dataclass
from typing import Mapping

class DependencyError(RuntimeError):
    """Dependency failure; API returns a generic retryable error."""

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()

@dataclass(frozen=True)
class Principal:
    subject: str
    tenant: str
    groups: tuple[str,...]
    @property
    def acl_scope(self):
        return digest([self.tenant,self.groups])

class Auth:
    def __init__(self, data):
        if not isinstance(data,dict) or not data:
            raise ValueError("RAG_KEYS must be nonempty")
        self.entries=[]
        seen=set()
        for name,item in data.items():
            token=item["token"]
            groups=item.get("groups",[])
            if not isinstance(token,str) or len(token)<32 or token in seen or not isinstance(groups,list) or any(not isinstance(g,str) or not g or g=="*" for g in groups) or not isinstance(item["tenant"],str) or not item["tenant"] or not name:
                raise ValueError("invalid credential mapping; unique secrets of at least 32 characters required")
            seen.add(token)
            self.entries.append((hashlib.sha256(token.encode()).digest(),Principal(name,item["tenant"],tuple(sorted(set(groups))))))
    def authenticate(self,token):
        hashed=hashlib.sha256(token.encode()).digest()
        found=None
        for known,principal in self.entries:
            if hmac.compare_digest(hashed,known):
                found=principal
        return found

@dataclass(frozen=True)
class Settings:
    qdrant_url: str
    qdrant_key: str
    redis_url: str
    model_url: str
    model_key: str
    embed_model: str
    embed_revision: str
    embed_query_prefix: str
    rerank_model: str
    rerank_revision: str
    dimension: int
    llm_url: str
    llm_key: str
    llm_model: str
    llm_revision: str
    alias: str
    shards: int
    replicas: int
    write_consistency: int
    timeout: float
    cache_ttl: int
    semantic_threshold: float
    relevance_threshold: float
    requests_per_minute: int
    max_inflight: int
    metrics_token: str
    keys: str
    @property
    def index_profile(self):
        return digest(["chunk-v3-semantic-055",self.embed_model,self.embed_revision,self.embed_query_prefix,self.dimension])[:16]
    @property
    def pipeline_profile(self):
        return digest(["pipeline-v3",self.index_profile,self.rerank_model,self.rerank_revision,self.llm_url,self.llm_model,self.llm_revision,self.relevance_threshold,self.semantic_threshold])[:20]

    @classmethod
    def from_env(cls,env: Mapping[str,str]|None=None):
        e=os.environ if env is None else env
        def need(name):
            value=e.get(name,"")
            if not value: raise ValueError(f"{name} required")
            return value
        obj=cls(
            need("QDRANT_URL"),need("QDRANT_API_KEY"),need("REDIS_URL"),
            need("MODEL_URL"),need("MODEL_API_KEY"),
            e.get("EMBED_MODEL","BAAI/bge-small-en-v1.5"),e.get("EMBED_REVISION","main"),e.get("EMBED_QUERY_PREFIX","Represent this sentence for searching relevant passages: "),
            e.get("RERANK_MODEL","cross-encoder/ms-marco-MiniLM-L-6-v2"),e.get("RERANK_REVISION","main"),
            int(e.get("EMBED_DIM","384")),need("LLM_URL"),need("LLM_API_KEY"),
            e.get("LLM_MODEL","ragscale-chat"),e.get("LLM_REVISION","main"),e.get("QDRANT_ALIAS","ragscale_active"),
            int(e.get("QDRANT_SHARDS","3")),int(e.get("QDRANT_REPLICAS","2")),int(e.get("QDRANT_WRITE_CONSISTENCY","2")),
            float(e.get("DEPENDENCY_TIMEOUT_S","15")),int(e.get("CACHE_TTL_S","300")),
            float(e.get("SEMANTIC_THRESHOLD",".97")),float(e.get("RELEVANCE_THRESHOLD",".40")),
            int(e.get("REQUESTS_PER_MINUTE","60")),int(e.get("MAX_INFLIGHT","8")),need("METRICS_TOKEN"),need("RAG_KEYS"))
        if min(obj.dimension,obj.shards,obj.replicas,obj.write_consistency,obj.cache_ttl,obj.requests_per_minute,obj.max_inflight)<1 or obj.write_consistency>obj.replicas or obj.timeout<=0 or not 0<=obj.relevance_threshold<=1 or not .90<=obj.semantic_threshold<=1 or not re.fullmatch(r"[A-Za-z0-9_-]+",obj.alias):
            raise ValueError("invalid production configuration")
        if min(len(obj.qdrant_key),len(obj.model_key),len(obj.llm_key),len(obj.metrics_token))<32:
            raise ValueError("service secrets must be at least 32 characters")
        Auth(json.loads(obj.keys))
        return obj
