"""Redis-backed L1/L2/L3 with ACL and generation isolation. No unscoped caches."""
import json, math, re
from time import time
import numpy as np
from ..engine import safety_signature
from ..embedding import features
from .config import digest,DependencyError

def protected_literals(query):
    return tuple(re.findall(r"`[^`]+`|/[\w./-]+|\b[A-Z][A-Z0-9_-]{1,}\b|\b\w+[-_]\w+\b",query))

RATE_LUA="""local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return n"""
class SharedCache:
    def __init__(self,settings,client=None):
        self.s=settings
        if client is None:
            import redis
            client=redis.Redis.from_url(settings.redis_url,decode_responses=True,socket_connect_timeout=2,socket_timeout=2,health_check_interval=30)
        self.r=client
    def ready(self):
        try:return bool(self.r.ping())
        except Exception as e:raise DependencyError("redis unavailable") from e
    def rate(self,principal):
        key="rs:rate:"+digest([principal.subject,principal.tenant,int(time()//60)])
        try:return int(self.r.eval(RATE_LUA,1,key,70))<=self.s.requests_per_minute
        except Exception as e:raise DependencyError("rate limiter unavailable") from e
    def _q(self,query):return query.strip()  # preserve case/identifiers and internal whitespace
    def _key(self,scope,q):return "rs:answer:"+digest([scope,self._q(q)])
    def _index(self,scope):return "rs:semantic:"+digest(scope)
    def exact(self,scope,q):
        try:
            raw=self.r.get(self._key(scope,q))
            return json.loads(raw)["response"] if raw else None
        except Exception:return None
    def semantic(self,scope,q,vector):
        try:
            keys=self.r.zrevrange(self._index(scope),0,31)
            if not keys:return None
            best=None;score=self.s.semantic_threshold
            for raw in self.r.mget(keys):
                if not raw:continue
                item=json.loads(raw);other=item["query"]
                if item["response"]["route"]!="simple" or safety_signature(q)!=safety_signature(other) or protected_literals(q)!=protected_literals(other):continue
                a,b=set(features(q)),set(features(other))
                if len(a&b)/max(1,len(a|b))<.80:continue
                sim=float(np.dot(vector,item["vector"]))
                if sim>=score:best=item["response"];score=sim
            return best
        except Exception:return None
    def put(self,scope,q,vector,response):
        if response["status"]!="answered":return
        key=self._key(scope,q);index=self._index(scope);ttl=self.s.cache_ttl
        try:
            pipe=self.r.pipeline(transaction=True)
            pipe.setex(key,ttl,json.dumps({"query":self._q(q),"vector":vector,"response":response}))
            if response["route"]=="simple":
                pipe.zadd(index,{key:time()});pipe.zremrangebyrank(index,0,-65);pipe.expire(index,ttl)
            pipe.execute()
        except Exception:pass # cache failure is non-fatal; rate limiting remains fail-closed
    def embedding(self,scope,query,models):
        key="rs:embedding:"+digest([scope,self.s.index_profile,query])
        try:
            raw=self.r.get(key)
            if raw:
                v=json.loads(raw)
                if len(v)==self.s.dimension and all(math.isfinite(x) for x in v) and abs(float(np.linalg.norm(v))-1)<.01:return v,True
        except Exception:pass
        v=models.embed([query])[0]
        try:self.r.setex(key,self.s.cache_ttl,json.dumps(v))
        except Exception:pass
        return v,False
    def close(self):
        self.r.close()
