"""Production retrieve-rerank-verify pipeline. Models are never trusted for ACL or citation IDs."""
import re
from collections import Counter
from contextlib import contextmanager
from threading import Lock
from time import perf_counter
from ..engine import RISK, plan, evidence_lines
from ..embedding import features
from .config import DependencyError
from .metrics import Metrics

class Pipeline:
    def __init__(self,settings,vector,models,llm,cache,metrics=None):
        self.s=settings;self.vector=vector;self.models=models;self.llm=llm;self.cache=cache
        self.metrics=metrics or Metrics()
        self.lock=Lock();self.stats={}
    def ready(self):
        self.cache.ready();self.vector.resolve();self.models.ready();self.llm.ready()
    def close(self):
        for client in (self.vector,self.models,self.llm,self.cache):client.close()
    def counters(self,p):
        with self.lock:return {"baseline":{},"optimized":dict(self.stats.get(p.subject,{}))}
    def _record(self,p,status,trace):
        with self.lock:
            self.stats.setdefault(p.subject,Counter()).update(requests=1,answered=int(status=="answered"),l1_hits=int(trace["cache"]=="L1"),l2_hits=int(trace["cache"]=="L2"),embedding_hits=trace["embedding_hits"],shard_searches=trace["shard_searches"],llm_calls=trace["llm_calls"],llm_failures=trace["llm_failures"])
    def ask(self,p,query,k=5,use_cache=True):
        if not query.strip() or len(query)>1500 or not 1<=k<=10:raise ValueError("invalid query")
        start=perf_counter()
        tasks=plan(query)
        route="verified" if RISK.search(query) or len(tasks)>1 else "simple"
        trace={"plan":tasks,"cache":"miss","embedding_hits":0,"shard_searches":0,
               "hot_payload_hits":0,"llm_calls":0,"llm_failures":0,"retrieved":[],"reranked":0,
               "stage_ms":{},"usage":{"prompt_tokens":0,"completion_tokens":0}}
        @contextmanager
        def timed(stage):
            t=perf_counter()
            try:
                with self.metrics.time(stage):yield
            finally:
                trace["stage_ms"][stage]=round(trace["stage_ms"].get(stage,0)+(perf_counter()-t)*1000,3)
        with timed("resolve_index"):
            generation=self.vector.resolve()
        trace["generation"]=generation
        scope=(p.acl_scope,generation,self.s.pipeline_profile,k,route)
        def finish(result):
            result={**result,"query":query,"mode":"optimized","route":route,"trace":trace,"latency_ms":round((perf_counter()-start)*1000,3),"generation":generation}
            self.metrics.inc("cache",trace["cache"])
            self.metrics.inc("answer",result["status"])
            self._record(p,result["status"],trace)
            return result
        if use_cache:
            with timed("cache"):
                cached=self.cache.exact(scope,query)
            if cached:trace["cache"]="L1";return finish(cached)
        def emb(q):
            with timed("embedding"):
                v,hit=self.cache.embedding(p.acl_scope,q,self.models) if use_cache else (self.models.embed([q])[0],False)
            trace["embedding_hits"]+=int(hit);return v
        query_vector=emb(query)
        if route=="simple" and use_cache:
            with timed("cache"):
                cached=self.cache.semantic(scope,query,query_vector)
            if cached:trace["cache"]="L2";return finish(cached)
        accepted=[];missing=[]
        for task in tasks:
            vector=query_vector if task==query.strip(" ?") or task==query else emb(task)
            with timed("vector_search"):
                candidates=self.vector.retrieve(generation,p,task,vector,min(40,max(k*4,12)))
            trace["shard_searches"]+=1+int(bool(features(task))) # hybrid requests, not physical shard count
            if not candidates:missing.append(task);continue
            with timed("rerank"):
                scores=self.models.rerank(task,[c.title+"\n"+c.text for _,c in candidates])
            ranked=sorted(zip(scores,candidates),key=lambda x:(-x[0],x[1][1].id))
            relevant=[c for score,(_,c) in ranked[:k] if score>=self.s.relevance_threshold]
            trace["reranked"]+=len(candidates)
            trace["retrieved"].extend({"chunk_id":c.id,"document":c.key,"version":c.version,"source":c.title,"score":round(score,4),"rrf":round(rrf,6)} for score,(rrf,c) in ranked[:k])
            if not relevant:missing.append(task);continue
            # Cheap simple route: select best direct sentence via cross-encoder.
            proposed=[]
            if route=="simple":
                choices=[(c,line) for c in relevant for line in evidence_lines(c.text) if 4<=len(line.split()) and len(line)<=1200][:64]
                if choices:
                    with timed("quote_rerank"):
                        line_scores=self.models.rerank(task,[line for _,line in choices])
                    i=max(range(len(choices)),key=lambda i:line_scores[i])
                    if line_scores[i]>=self.s.relevance_threshold:
                        c,line=choices[i];proposed=[{"chunk_id":c.id,"quote":line}]
            if route=="verified" or not proposed:
                trace["llm_calls"]+=1;self.metrics.inc("llm","attempt")
                try:
                    # Bounded context: at most six chunks; ingestion caps each chunk.
                    candidates_for_model=relevant[:6]
                    with timed("llm"):
                        proposed,usage=self.llm.select(task,candidates_for_model)
                    relevant=candidates_for_model
                    for field in ("prompt_tokens","completion_tokens"):
                        n=usage.get(field,0) if isinstance(usage,dict) else 0
                        if isinstance(n,int) and 0<=n<=1_000_000:
                            self.metrics.inc("llm_tokens",field,n);trace["usage"][field]+=n
                except DependencyError:
                    trace["llm_failures"]+=1;self.metrics.inc("llm","failure");proposed=[]
            lookup={c.id:c for c in relevant}
            verified=[]
            for claim in proposed[:2]:
                if not isinstance(claim,dict):continue
                cid,quote=claim.get("chunk_id"),claim.get("quote")
                if not isinstance(cid,str) or not isinstance(quote,str) or cid not in lookup or not 4<=len(quote.split()) or len(quote)>1200 or quote not in lookup[cid].text:continue
                verified.append((lookup[cid],quote))
            if verified:
                with timed("verify"):
                    quote_scores=self.models.rerank(task,[q for _,q in verified])
                final=[{"chunk_id":c.id,"quote":q,"source":c.title,"version":c.version,"document":c.key} for (c,q),score in zip(verified,quote_scores) if score>=self.s.relevance_threshold]
                accepted.extend(final)
                if not final:missing.append(task)
            else:missing.append(task)
        unique=list({(c["chunk_id"],c["quote"]):c for c in accepted}.values())
        status="answered" if unique and not missing else "partial" if unique else "abstained"
        answer="\n".join(f'{c["quote"]} [{i+1}]' for i,c in enumerate(unique))
        if missing:answer+=("\n" if answer else "")+"Insufficient verified evidence for: "+"; ".join(missing)
        response={"status":status,"answer":answer,"citations":unique,"route":route}
        if use_cache:
            with timed("cache"):self.cache.put(scope,query,query_vector,response)
        return finish(response)
