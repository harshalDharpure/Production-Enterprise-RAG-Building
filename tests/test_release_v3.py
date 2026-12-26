"""Release regression tests for PDF coverage, tiering, and console behavior."""
import tempfile, unittest, json, uuid
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from ragscale.prod.semantic_chunking import semantic_chunks
from ragscale.prod.archive import export, restore
from ragscale.prod.cache import SharedCache
from ragscale.prod.ingest import read_corpus
from ragscale.prod.api import create_app
from ragscale.api import create_app as lab_app
from test_production import S, ALICE, FakeRedis, pipeline

class TopicModel:
    def embed(self,texts,kind="document"):
        return [[0.,1.,0.] if "network" in t.lower() else [1.,0.,0.] for t in texts]

class SemanticTests(unittest.TestCase):
    def test_embedding_topic_split(self):
        out=semantic_chunks("Payroll and salary dates. Network routing uses a VPN.",TopicModel())
        self.assertEqual(len(out),2)
        self.assertIn("Payroll",out[0]);self.assertIn("Network",out[1])
    def test_structure_preserved(self):
        code="```python\nprint('hello')\n```"
        table="| A | B |\n|---|---|\n| x | y |"
        out=semantic_chunks("## Runbook\n\n"+code+"\n\n"+table,TopicModel())
        self.assertTrue(any(code in x for x in out));self.assertTrue(any(table in x for x in out))
    def test_large_atom_rejected(self):
        with self.assertRaises(ValueError):semantic_chunks("```\n"+"x"*1700+"\n```",TopicModel())
    def test_ingestion_calls_model(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"c.json";p.write_text(json.dumps([{"tenant":"a","key":"k","title":"T","version":1,"text":"Payroll. Network routing."}]))
            out=read_corpus(p,TopicModel())
            self.assertEqual(len(out),2)

class Q:
    def __init__(self):
        self.http=self;self.created=[];self.upserts=[];self.published=False
        self.name="rs_"+S.index_profile+"_test"
        payload={"id":"acme:x:v1:0","tenant":"acme","key":"x","version":1,"title":"Policy","text":"Policy content","groups":["engineering"]}
        self.point={"id":str(uuid.uuid5(uuid.NAMESPACE_URL,payload["id"])),"payload":payload,"vector":{"dense":[1.,0.,0.],"sparse":{"indices":[1],"values":[1.]}}}
    def count(self,name):return 1
    def peers(self):return 3
    def create(self,name):self.created.append(name)
    def publish(self,name):self.published=True
    def call(self,method,path,body=None):
        if "/scroll" in path:return {"result":{"points":[self.point],"next_page_offset":None}}
        self.upserts.extend(body["points"]);return {"result":{"status":"completed"}}

class ArchiveTests(unittest.TestCase):
    def test_roundtrip_acl_vector_and_staged_only(self):
        with tempfile.TemporaryDirectory() as d:
            q=Q();path=Path(d)/"cold.gz";report=export(q,S,q.name,path)
            self.assertEqual(report["points"],1)
            with patch("ragscale.prod.archive.wait_healthy"):
                result=restore(q,S,path,report["sha256"])
            self.assertEqual(q.upserts,[q.point]);self.assertFalse(result["published"]);self.assertFalse(q.published)
    def test_checksum_mismatch_no_create(self):
        with tempfile.TemporaryDirectory() as d:
            q=Q();path=Path(d)/"cold.gz";r=export(q,S,q.name,path)
            with path.open("ab") as f:f.write(b"tampered")
            with self.assertRaises(ValueError):restore(q,S,path,r["sha256"])
            self.assertFalse(q.created)
    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            q=Q();path=Path(d)/"cold.gz";export(q,S,q.name,path)
            with self.assertRaises(FileExistsError):export(q,S,q.name,path)

class ConsoleTests(unittest.TestCase):
    def test_case_sensitive_exact(self):
        c=SharedCache(S,FakeRedis());scope=("acl","generation","profile",5,"simple")
        c.put(scope,"service ABC",[1.,0.,0.],{"status":"answered","route":"simple"})
        self.assertIsNone(c.exact(scope,"service abc"))
    def test_production_assets_session_trace(self):
        with TestClient(create_app(S,pipeline())) as c:
            home=c.get("/");self.assertIn("Ask with confidence",home.text);self.assertIn("Content-Security-Policy",home.headers)
            self.assertEqual(c.get("/console.js").status_code,200)
            self.assertEqual(c.get("/console.css").status_code,200)
            self.assertEqual(c.get("/session").status_code,401)
            h={"Authorization":"Bearer "+"a"*64}
            self.assertEqual(c.get("/session",headers=h).json()["groups"],["engineering"])
            r=c.post("/query",headers=h,json={"query":"How many PTO days carry over?","use_cache":False}).json()
            self.assertIn("stage_ms",r["trace"])
            self.assertEqual(r["trace"]["usage"]["prompt_tokens"],10)
    def test_lab_bypass_and_session(self):
        with tempfile.TemporaryDirectory() as d:
            with TestClient(lab_app(d,remote=False)) as c:
                self.assertEqual(c.get("/health").json()["profile"],"local-lab")
                h={"Authorization":"Bearer acme-demo-token"}
                self.assertEqual(c.get("/session",headers=h).json()["tenant"],"acme")
                body={"query":"How many PTO days can I carry over?","use_cache":False}
                for _ in range(2):
                    r=c.post("/query",headers=h,json=body).json()
                    self.assertEqual(r["trace"]["cache"],"miss")
                    self.assertIn("0 PTO days",r["answer"])

class BusinessCaseTests(unittest.TestCase):
    def test_assumptions_calculated(self):
        from scripts.business_case import estimate
        r=estimate(100,60,10,1,1,0,.1,100,100,50)
        self.assertEqual(r["annual_labor_capacity_value_usd"],12000)
        self.assertEqual(r["annual_generation_cost_delta_usd"],120)
        self.assertEqual(r["year_one_cost_usd"],250)
    def test_reject_invalid_inputs(self):
        from scripts.business_case import estimate
        with self.assertRaises(ValueError):estimate(100,1,10,1.5,1,0,.1,100,100,50)
