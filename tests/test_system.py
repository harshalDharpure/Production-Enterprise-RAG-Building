import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fastapi.testclient import TestClient
from ragscale.api import create_app
from ragscale.chunking import adaptive, make_chunks, Document
from ragscale.embedding import Encoder
from ragscale.ingest import convert
from ragscale.engine import Engine, ResponseCache, verify, load_documents

class ChunkingTests(unittest.TestCase):
    def test_structure(self):
        code="```bash\nkubectl get pods\nkubectl rollout status deployment/api\n```"
        table="| Name | Value |\n| --- | --- |\n| Timeout | 30 |"
        chunks=adaptive("# Heading\n\n"+code+"\n\n"+table,max_words=8)
        self.assertTrue(any(code in c for c in chunks))
        self.assertTrue(any(table in c for c in chunks))
    def test_prose_overlap(self):
        text=" ".join("word"+str(i) for i in range(40))
        chunks=adaptive(text,max_words=10,overlap=.2)
        self.assertTrue(any("word8 word9" in c for c in chunks[1:]))
    def test_latest_tenant_scoped(self):
        chunks=make_chunks(load_documents(),True)
        self.assertFalse(any(c.tenant=="acme" and c.key=="pto" and c.version==1 for c in chunks))
        self.assertTrue(any(c.tenant=="northwind" and c.key=="pto" for c in chunks))
    def test_ingestion(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            (root/"runbook.md").write_text("# Operations\nRestart the service safely.")
            manifest=root/"manifest.json"
            manifest.write_text(json.dumps([{"tenant":"acme","key":"runbook","version":1,"title":"Runbook","path":"runbook.md"}]))
            self.assertEqual(convert(manifest,root/"corpus.json"),1)
            self.assertIn("Restart",load_documents(corpus=root/"corpus.json")[0].text)
    def test_embedding_reuse(self):
        enc=Encoder(capacity=2)
        _,hit=enc.encode("hello");self.assertFalse(hit)
        _,hit=enc.encode("hello");self.assertTrue(hit)
        enc.encode("two");enc.encode("three")
        _,hit=enc.encode("hello");self.assertFalse(hit)
    def test_expired_cache(self):
        cache=ResponseCache(ttl=0)
        vec=Encoder().encode("query")[0]
        cache.put(("scope",),"query",vec,{"status":"answered","route":"simple"})
        self.assertIsNone(cache.get(("scope",),"query")[1])

class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=TemporaryDirectory()
        cls.engine=Engine(cls.tmp.name,remote=False)
    @classmethod
    def tearDownClass(cls):
        cls.engine.close();cls.tmp.cleanup()
    def test_current_policy(self):
        r=self.engine.ask("acme","How many PTO days can I carry over?")
        self.assertEqual(r["status"],"answered")
        self.assertIn("0 PTO days",r["answer"])
        self.assertTrue(all(c["version"]==2 for c in r["citations"]))
    def test_tenant_isolation(self):
        q="How many PTO days can I carry over?"
        a=self.engine.ask("acme",q)
        b=self.engine.ask("northwind",q)
        self.assertIn("0 PTO days",a["answer"])
        self.assertIn("5 PTO days",b["answer"])
        self.assertTrue(all(c["chunk_id"].startswith("northwind:") for c in b["citations"]))
    def test_exact_cache(self):
        self.engine.ask("acme","How often are database backups created?")
        r=self.engine.ask("acme","How often are database backups created?")
        self.assertEqual(r["trace"]["cache"],"L1")
        self.assertEqual(r["trace"]["shard_searches"],0)
    def test_semantic_cache(self):
        self.engine.ask("acme","How do I reset the corporate VPN?",k=3)
        r=self.engine.ask("acme","Please reset the corporate VPN",k=3)
        self.assertEqual(r["trace"]["cache"],"L2")
    def test_risk_disables_semantic_cache(self):
        self.engine.ask("acme","How many PTO days can I carry over?",k=3)
        r=self.engine.ask("acme","Please tell me PTO days carry over",k=3)
        self.assertNotEqual(r["trace"]["cache"],"L2")
    def test_cache_scope_top_k(self):
        self.engine.ask("acme","VPN reset",k=1)
        r=self.engine.ask("acme","VPN reset",k=2)
        self.assertEqual(r["trace"]["cache"],"miss")
    def test_unknown(self):
        r=self.engine.ask("acme","How many moons does Jupiter have?")
        self.assertEqual(r["status"],"abstained")
        self.assertEqual(r["citations"],[])
    def test_multi_query(self):
        r=self.engine.ask("acme","How do I roll back the API and what is the recovery time objective?")
        self.assertEqual(len(r["trace"]["plan"]),2)
        self.assertIn("15 minutes",r["answer"])
        self.assertIn("previous verified container image",r["answer"])
    def test_table_quote(self):
        r=self.engine.ask("acme","What is the hotel limit per night?")
        self.assertIn("| Hotel | 150 USD per night |",r["answer"])
    def test_code_quote(self):
        r=self.engine.ask("acme","Which kubectl command performs rollout undo?")
        self.assertIn("kubectl rollout undo deployment/api",r["answer"])
    def test_quantized_vector_memory(self):
        a,b=self.engine.indices["baseline"],self.engine.indices["optimized"]
        self.assertEqual((a.vector_bytes/a.count)/(b.vector_bytes/b.count),4)
    def test_fabricated_quote(self):
        idx=self.engine.indices["optimized"]
        hits=idx.search("acme","PTO",self.engine.encoder.encode("PTO")[0],5)
        self.assertFalse(verify([{"chunk_id":hits[0][1].id,"quote":"All employees receive a million dollars."}],hits))
    def test_payload_tier(self):
        idx=self.engine.indices["optimized"]
        cid=idx.shards["acme"][0].ids[0]
        idx.store.hot.clear()
        _,first=idx.store.get(cid)
        _,second=idx.store.get(cid)
        self.assertFalse(first);self.assertTrue(second)
    def test_remote_route_and_exact_evidence(self):
        with patch.object(self.engine,"llm_url","http://mock.local/v1"):
            with patch("ragscale.engine.request_json",return_value={"choices":[{"message":{"content":json.dumps({"claims":[{"chunk_id":"acme:pto:v2:0","quote":"Employees may carry over 0 PTO days into the following year."}]})}}]}) as call:
                r=self.engine.ask("acme","What is the current PTO carryover policy?",k=4)
                self.assertEqual(r["status"],"answered")
                self.assertEqual(r["trace"]["llm_calls"],1)
                self.engine.ask("acme","What is the VPN reset method?",k=4)
                self.assertEqual(call.call_count,1)
    def test_remote_failure_fallback(self):
        with patch.object(self.engine,"llm_url","http://mock.local/v1"):
            with patch("ragscale.engine.request_json",side_effect=TimeoutError):
                r=self.engine.ask("acme","How many PTO days carry over?",k=6)
        self.assertEqual(r["status"],"answered")
        self.assertEqual(r["trace"]["llm_failures"],1)
    def test_remote_invalid_claim_rejected(self):
        with patch.object(self.engine,"llm_url","http://mock.local/v1"):
            with patch("ragscale.engine.request_json",return_value={"choices":[{"message":{"content":json.dumps({"claims":[{"chunk_id":"acme:pto:v2:0","quote":"Everyone gets unlimited leave."}]})}}]}):
                r=self.engine.ask("acme","What is the PTO policy?",k=2)
        self.assertEqual(r["status"],"abstained")
        self.assertEqual(r["trace"]["llm_calls"],1)

class APITests(unittest.TestCase):
    def test_api(self):
        with TemporaryDirectory() as d, TestClient(create_app(d,remote=False)) as c:
            self.assertEqual(c.get("/").status_code,200)
            self.assertEqual(c.get("/health").status_code,200)
            self.assertEqual(c.post("/query",json={"query":"VPN reset"}).status_code,401)
            h={"Authorization":"Bearer acme-demo-token"}
            r=c.post("/query",headers=h,json={"query":"VPN reset"})
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()["status"],"answered")
            self.assertEqual(c.get("/metrics",headers=h).json()["optimized"]["requests"],1)
            self.assertEqual(c.post("/query",headers=h,json={"query":"VPN","k":21}).status_code,422)
            self.assertEqual(c.post("/query",headers=h,json={"query":"VPN","mode":"invalid"}).status_code,422)

if __name__=="__main__":
    unittest.main()
