"""Opt-in actual Redis + replicated Qdrant contract test. Requires dedicated test cluster."""
import os,sys,time,unittest,uuid
from dataclasses import replace
from ragscale.prod.config import Principal
from ragscale.prod.clients import Qdrant
from ragscale.prod.cache import SharedCache
from ragscale.prod.ingest import wait_healthy
from ragscale.chunking import Chunk
from test_production import config

@unittest.skipUnless(os.getenv("RUN_LIVE_SERVICES")=="1","requires dedicated live Qdrant/Redis services")
class LiveServices(unittest.TestCase):
    def test_real_redis_and_three_node_qdrant(self):
        s=replace(config(),qdrant_url=os.environ["LIVE_QDRANT_URL"],qdrant_key=os.environ["LIVE_QDRANT_KEY"],redis_url=os.environ["LIVE_REDIS_URL"],alias="ci_"+uuid.uuid4().hex[:12],shards=3,replicas=2,write_consistency=2,timeout=20)
        q=Qdrant(s);cache=SharedCache(s)
        name="rs_"+s.index_profile+"_"+uuid.uuid4().hex[:16]
        created=False;published=False
        try:
            end=time.monotonic()+120
            while time.monotonic()<end:
                try:
                    if q.peers()>=3 and cache.ready():break
                except Exception:pass
                time.sleep(2)
            self.assertGreaterEqual(q.peers(),3)
            q.create(name);created=True
            chunks=[(Chunk("acme:public:v1:0","acme","public",1,"VPN","Reset the corporate VPN using multifactor authentication."),("*",)),(Chunk("acme:restricted:v1:0","acme","restricted",1,"Security","Restricted change window is Tuesday."),("engineering",)),(Chunk("northwind:public:v1:0","northwind","public",1,"VPN","Northwind uses a different corporate VPN."),("*",))]
            q.batch(name,chunks,[[1,0,0],[0,1,0],[1,0,0]])
            wait_healthy(q,name,3,180);q.publish(name);published=True
            self.assertEqual(q.resolve(),name)
            alice=Principal("live-alice-"+uuid.uuid4().hex,"acme",())
            hits=q.retrieve(name,alice,"VPN reset",[1,0,0],5)
            self.assertEqual([c.id for _,c in hits],["acme:public:v1:0"])
            scope=(alice.acl_scope,name,"live",5,"simple")
            r={"route":"simple","status":"answered","answer":"test"}
            cache.put(scope,"VPN reset",[1,0,0],r)
            self.assertEqual(cache.exact(scope,"VPN reset"),r)
            self.assertIsNone(cache.exact(("other-scope",),"VPN reset"))
            self.assertTrue(cache.rate(alice))
        finally:
            if published:
                q.http.call("POST","/collections/aliases",{"actions":[{"delete_alias":{"alias_name":s.alias}}]})
            if created:q.http.call("DELETE",f"/collections/{name}")
            cache.close();q.close()
