"""Production contract and integration-boundary tests; no cloud/API/model calls."""
import json,unittest,tempfile,os
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from ragscale.prod.config import Settings,Auth,Principal,DependencyError
from ragscale.prod.clients import Qdrant,Models,LLM,sparse,acl_filter
from ragscale.prod.cache import SharedCache
from ragscale.prod.service import Pipeline
from ragscale.prod.api import create_app
from ragscale.prod.ingest import read_corpus,build
from ragscale.chunking import Chunk

def config():
    keys={"alice":{"token":"a"*64,"tenant":"acme","groups":["engineering"]},"reader":{"token":"r"*64,"tenant":"acme","groups":[]},"bob":{"token":"b"*64,"tenant":"northwind","groups":[]}}
    return Settings.from_env({"QDRANT_URL":"http://qdrant.local","QDRANT_API_KEY":"q"*64,"REDIS_URL":"redis://example:6379","MODEL_URL":"http://model.local","MODEL_API_KEY":"m"*64,"LLM_URL":"http://llm.local/v1","LLM_API_KEY":"l"*64,"METRICS_TOKEN":"t"*64,"RAG_KEYS":json.dumps(keys),"EMBED_DIM":"3","REQUESTS_PER_MINUTE":"3"})
S=config()
ALICE=Principal("alice","acme",("engineering",))
READER=Principal("reader","acme",())
BOB=Principal("bob","northwind",())
V=[1.,0.,0.]
class FakeRedis:
    """Small deterministic test double; live Redis tests use real Redis separately."""
    def __init__(self):self.data={};self.z={};self.calls={}
    def ping(self):return True
    def close(self):pass
    def eval(self,script,n,key,ttl):
        self.calls[key]=self.calls.get(key,0)+1;return self.calls[key]
    def get(self,key):return self.data.get(key)
    def setex(self,key,ttl,val):self.data[key]=val;return True
    def zrevrange(self,key,a,b):return sorted(self.z.get(key,{}),key=self.z.get(key,{}).get,reverse=True)[a:b+1]
    def mget(self,keys):return [self.data.get(k) for k in keys]
    def pipeline(self,transaction=True):return self
    def zadd(self,k,v):self.z.setdefault(k,{}).update(v)
    def zremrangebyrank(self,*args):pass
    def expire(self,*args):pass
    def execute(self):pass

class ModelStub:
    def __init__(self):self.calls=0
    def ready(self):return True
    def embed(self,texts,kind="query"):self.calls+=1;return [V for _ in texts]
    def rerank(self,query,texts):
        from ragscale.embedding import features
        # deterministic test relevance only, independent of a trained model.
        return [0.9 if set(features(query))&set(features(x)) else .01 for x in texts]
    def close(self):pass

class VectorStub:
    def __init__(self):
        self.name="rs_"+S.index_profile+"_first";self.searches=[]
    def resolve(self):return self.name
    def retrieve(self,name,p,q,v,limit):
        self.searches.append((name,p,q))
        if "unknown" in q:return []
        if p.tenant=="acme" and "engineering" in p.groups and "restricted" in q:
            return [(0.03,Chunk("acme:restricted:v1:0","acme","restricted",1,"Restricted","The restricted change window is Tuesday at 19:00 UTC."))]
        if "restricted" in q:return []
        text="Employees may carry over 0 PTO days into the following year." if p.tenant=="acme" else "Employees may carry over 5 PTO days into the following year."
        if "VPN" in q:text="To reset the corporate VPN, revoke the existing session."
        return [(0.03,Chunk(f"{p.tenant}:pto:v2:0",p.tenant,"pto",2,"Policy",text))]
    def close(self):pass

class LLMStub:
    def __init__(self,fabricate=False):self.fabricate=fabricate;self.calls=0
    def ready(self):pass
    def select(self,query,chunks):
        self.calls+=1
        return [{"chunk_id":chunks[0].id,"quote":"Everybody gets infinite PTO." if self.fabricate else chunks[0].text}],{"prompt_tokens":10,"completion_tokens":5}
    def close(self):pass

def pipeline(llm=None):
    return Pipeline(S,VectorStub(),ModelStub(),llm or LLMStub(),SharedCache(S,FakeRedis()))

class ConfigTests(unittest.TestCase):
    def test_config_requires_long_tokens(self):
        with self.assertRaises(ValueError):Auth({"x":{"tenant":"a","token":"short"}})
    def test_principal_scope(self):
        a=Auth(json.loads(S.keys));self.assertEqual(a.authenticate("a"*64),ALICE)
        self.assertIsNone(a.authenticate("x"*64));self.assertNotEqual(ALICE.acl_scope,READER.acl_scope)
    def test_sparse(self):
        x=sparse("how do I reset VPN");self.assertEqual(x,sparse("how do I reset VPN"));self.assertEqual(x["indices"],sorted(set(x["indices"])))
    def test_acl(self):
        f=acl_filter(ALICE);self.assertEqual(f["must"][0]["match"]["value"],"acme");self.assertEqual(f["must"][1]["match"]["any"],["*","engineering"])

class ClientContracts(unittest.TestCase):
    def test_model_profile_and_vector_shape(self):
        def handler(req):
            if req.url.path=="/ready":
                return httpx.Response(200,json={"embed_model":S.embed_model,"embed_revision":S.embed_revision,"embed_query_prefix":S.embed_query_prefix,"rerank_model":S.rerank_model,"rerank_revision":S.rerank_revision,"dimension":3})
            return httpx.Response(200,json={"vectors":[[2,0,0]]})
        m=Models(S,httpx.MockTransport(handler));self.assertTrue(m.ready());self.assertEqual(m.embed(["q"]),[V])
        with self.assertRaises(DependencyError):m.embed(["a","b"])
        m.close()
    def test_model_invalid_scores(self):
        m=Models(S,httpx.MockTransport(lambda r:httpx.Response(200,json={"scores":[2]})))
        with self.assertRaises(DependencyError):m.rerank("q",["x"])
        m.close()
    def test_qdrant_hybrid_pinned_acl_and_fusion(self):
        calls=[];name="rs_"+S.index_profile+"_abc"
        def handler(req):
            calls.append(req)
            if req.url.path=="/aliases":return httpx.Response(200,json={"result":{"aliases":[{"alias_name":S.alias,"collection_name":name}]}})
            body=json.loads(req.content)
            self.assertEqual(body["filter"],acl_filter(ALICE))
            self.assertIn(body["using"],["dense","sparse"])
            self.assertIn(name,req.url.path)
            return httpx.Response(200,json={"result":{"points":[{"payload":{"id":"acme:x:v1:0","tenant":"acme","key":"x","version":1,"title":"X","text":"VPN reset instructions are available.","groups":["engineering"]}}]}})
        q=Qdrant(S,httpx.MockTransport(handler));self.assertEqual(q.resolve(),name)
        results=q.retrieve(name,ALICE,"VPN reset",V,8)
        self.assertEqual(len(results),1);self.assertAlmostEqual(results[0][0],2/61);self.assertEqual(len(calls),3);q.close()
    def test_qdrant_reject_cross_tenant(self):
        q=Qdrant(S,httpx.MockTransport(lambda _:httpx.Response(200,json={"result":{"points":[{"payload":{"tenant":"northwind","groups":["*"]}}]}})))
        with self.assertRaises(DependencyError):q.retrieve("pinned",ALICE,"VPN",V,5)
        q.close()
    def test_llm_structured_request(self):
        def handler(req):
            self.assertEqual(req.url.path,"/v1/chat/completions")
            body=json.loads(req.content);self.assertEqual(body["response_format"]["type"],"json_object")
            return httpx.Response(200,json={"choices":[{"message":{"content":json.dumps({"claims":[{"chunk_id":"id","quote":"A source quote."}]})}}],"usage":{"completion_tokens":5}})
        llm=LLM(S,httpx.MockTransport(handler))
        claims,usage=llm.select("Q",[Chunk("id","acme","x",1,"X","A source quote.")])
        self.assertEqual(claims[0]["chunk_id"],"id");self.assertEqual(usage["completion_tokens"],5);llm.close()
    def test_bad_alias_profile(self):
        q=Qdrant(S,httpx.MockTransport(lambda r:httpx.Response(200,json={"result":{"aliases":[{"alias_name":S.alias,"collection_name":"wrong"}]}})))
        with self.assertRaises(DependencyError):q.resolve()
        q.close()

class PipelineTests(unittest.TestCase):
    def test_verified_current_and_exact_cache(self):
        p=pipeline();r=p.ask(ALICE,"How many PTO days can I carry over?")
        self.assertIn("0 PTO days",r["answer"]);self.assertEqual(r["trace"]["llm_calls"],1)
        r=p.ask(ALICE,"How many PTO days can I carry over?")
        self.assertEqual(r["trace"]["cache"],"L1");self.assertEqual(r["trace"]["llm_calls"],0)
    def test_tenant_isolation(self):
        p=pipeline();p.ask(ALICE,"PTO days carry over?")
        r=p.ask(BOB,"PTO days carry over?");self.assertIn("5 PTO days",r["answer"]);self.assertEqual(r["trace"]["cache"],"miss")
    def test_group_isolation(self):
        p=pipeline();r=p.ask(ALICE,"What is the restricted change window?")
        self.assertIn("Tuesday",r["answer"]);r=p.ask(READER,"What is the restricted change window?")
        self.assertEqual(r["status"],"abstained")
    def test_index_generation_invalidation(self):
        p=pipeline();p.ask(ALICE,"PTO days carry over?")
        p.vector.name="rs_"+S.index_profile+"_second"
        r=p.ask(ALICE,"PTO days carry over?");self.assertEqual(r["trace"]["cache"],"miss")
        self.assertEqual(p.vector.searches[-1][0],p.vector.name)
    def test_fabricated_quote_rejected(self):
        r=pipeline(LLMStub(True)).ask(ALICE,"PTO days carry over?")
        self.assertEqual(r["status"],"abstained");self.assertFalse(r["citations"])
    def test_simple_and_guarded_l2(self):
        p=pipeline();r=p.ask(ALICE,"How do I reset the corporate VPN?")
        self.assertEqual(r["trace"]["llm_calls"],0)
        r=p.ask(ALICE,"Please reset the corporate VPN")
        self.assertEqual(r["trace"]["cache"],"L2")
    def test_no_cache(self):
        p=pipeline();p.ask(ALICE,"PTO days carry over?")
        r=p.ask(ALICE,"PTO days carry over?",use_cache=False);self.assertEqual(r["trace"]["cache"],"miss")
    def test_rate_limit(self):
        c=SharedCache(S,FakeRedis())
        self.assertEqual([c.rate(ALICE) for _ in range(4)],[True,True,True,False])
    def test_failure_abstains(self):
        class Fail(LLMStub):
            def select(self,*args):raise DependencyError("timeout")
        r=pipeline(Fail()).ask(ALICE,"PTO days carry over?")
        self.assertEqual(r["status"],"abstained");self.assertEqual(r["trace"]["llm_failures"],1)
    def test_unknown_abstains(self):
        self.assertEqual(pipeline().ask(ALICE,"unknown thing")["status"],"abstained")
    def test_metrics(self):
        p=pipeline();p.ask(ALICE,"PTO days carry over?")
        out=p.metrics.exposition()
        self.assertIn('event="answer",outcome="answered"',out);self.assertNotIn("PTO",out)

class IngestTests(unittest.TestCase):
    def test_version_and_group_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d,"c.json");f.write_text(json.dumps([{"tenant":"acme","key":"p","version":1,"title":"T","text":"Old record.","groups":["*"]},{"tenant":"acme","key":"p","version":2,"title":"T","text":"New record.","groups":["engineering"]}]))
            rows=read_corpus(f);self.assertEqual(len(rows),1);self.assertEqual(rows[0][0].version,2);self.assertEqual(rows[0][1],("engineering",))
    def test_path_traversal(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d,"c.json");f.write_text(json.dumps([{"tenant":"acme","key":"x","version":1,"title":"T","path":"../secret.md"}]))
            with self.assertRaises(ValueError):read_corpus(f)
    def test_large_atomic_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d,"c.json");f.write_text(json.dumps([{"tenant":"acme","key":"x","version":1,"title":"T","text":"```\n"+"x"*2000+"\n```"}]))
            with self.assertRaises(ValueError):read_corpus(f)

class ProductionAPI(unittest.TestCase):
    def test_api_auth_metrics_and_rate(self):
        with TestClient(create_app(S,pipeline())) as c:
            self.assertEqual(c.get("/health").status_code,200);self.assertEqual(c.get("/ready").status_code,200)
            self.assertEqual(c.post("/query",json={"query":"PTO"}).status_code,401)
            h={"Authorization":"Bearer "+"a"*64}
            for _ in range(3):
                r=c.post("/query",headers=h,json={"query":"PTO days carry over?"});self.assertEqual(r.status_code,200)
            self.assertEqual(c.post("/query",headers=h,json={"query":"PTO"}).status_code,429)
            self.assertEqual(c.get("/internal/metrics",headers=h).status_code,401)
            self.assertEqual(c.get("/internal/metrics",headers={"Authorization":"Bearer "+"t"*64}).status_code,200)
            self.assertEqual(c.get("/").status_code,200)
            self.assertEqual(c.post("/query",headers=h,content="x"*17000).status_code,413)
    def test_dependency_failure(self):
        p=pipeline()
        with patch.object(p.vector,"resolve",side_effect=DependencyError("private upstream failure")):
            with TestClient(create_app(S,p)) as c:
                r=c.post("/query",headers={"Authorization":"Bearer "+"a"*64},json={"query":"PTO"})
                self.assertEqual(r.status_code,503);self.assertNotIn("private",r.text)

if __name__=="__main__":unittest.main()
