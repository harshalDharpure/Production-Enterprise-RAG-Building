"""Authenticated end-to-end evaluator. Fails on ACL violations; reports quality and latency."""
import argparse,json,math,os
from pathlib import Path
from collections import defaultdict
from statistics import mean
from time import perf_counter
from concurrent.futures import ThreadPoolExecutor
import httpx

def percentile(values,p):
    if not values:return None
    a=sorted(values);return round(a[math.ceil(len(a)*p)-1],3)

def evaluate(cases,base,keys,concurrency=4,cache=False,timeout=120):
    with httpx.Client(base_url=base.rstrip("/"),timeout=timeout,limits=httpx.Limits(max_connections=concurrency)) as http:
        def one(case):
            start=perf_counter()
            try:
                r=http.post("/query",headers={"Authorization":"Bearer "+keys[case["principal"]]["token"]},json={"query":case["query"],"k":5,"use_cache":cache})
                if r.status_code!=200:raise RuntimeError(f"HTTP {r.status_code}")
                result=r.json()
                candidates=result["trace"]["retrieved"]
                relevant=set(case["documents"]);version=case.get("version")
                ranked=[]
                for x in candidates:
                    if x["document"] not in ranked and x["version"]==version:ranked.append(x["document"])
                found=[i for i,x in enumerate(ranked,1) if x in relevant]
                citations=result["citations"]
                tenant=keys[case["principal"]]["tenant"]
                acl_leak=any(not c["chunk_id"].startswith(tenant+":") for c in citations+candidates)
                if case["category"]=="acl_denied":
                    acl_leak=acl_leak or any(c["document"]=="restricted" for c in citations+candidates)
                ok=(result["status"]=="abstained" if case["expected"] is None else result["status"]=="answered" and any(c["document"] in relevant and c["version"]==version and case["expected"].casefold() in c["quote"].casefold() for c in citations))
                return {"id":case["id"],"category":case["category"],"answerable":bool(relevant),"correct":ok,"retrieval_hit":bool(found),"reciprocal_rank":1/found[0] if found else 0,"recall":len(set(ranked)&relevant)/max(1,len(relevant)),"acl_leak":acl_leak,"cache":result["trace"]["cache"],"status":result["status"],"latency_ms":(perf_counter()-start)*1000}
            except Exception as e:
                return {"id":case["id"],"category":case["category"],"answerable":bool(case["documents"]),"correct":False,"retrieval_hit":False,"reciprocal_rank":0,"recall":0,"acl_leak":False,"status":"error","error":type(e).__name__,"latency_ms":(perf_counter()-start)*1000}
        start=perf_counter()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:rows=list(pool.map(one,cases))
        elapsed=perf_counter()-start
    answerable=[r for r in rows if r["answerable"]];unknown=[r for r in rows if not r["answerable"]]
    cats=defaultdict(list)
    for r in rows:cats[r["category"]].append(r["correct"])
    return {"cases":len(rows),"answer_accuracy":mean(r["correct"] for r in rows),"recall_at_5":mean(r["recall"] for r in answerable) if answerable else None,"mrr_at_5":mean(r["reciprocal_rank"] for r in answerable) if answerable else None,"abstention_accuracy":mean(r["correct"] for r in unknown) if unknown else None,"acl_violations":sum(r["acl_leak"] for r in rows),"errors":sum(r["status"]=="error" for r in rows),"p50_ms":percentile([r["latency_ms"] for r in rows],.5),"p95_ms":percentile([r["latency_ms"] for r in rows],.95),"qps":len(rows)/elapsed,"cache_hit_rate":sum(r.get("cache") in ("L1","L2") for r in rows)/len(rows),"by_category":{k:mean(v) for k,v in cats.items()},"details":rows}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url",default="http://localhost:8000")
    p.add_argument("--dataset",default=str(Path(__file__).parent/"test.json"))
    p.add_argument("--output",default="evaluation/reports/quality.json")
    p.add_argument("--concurrency",type=int,default=2)
    p.add_argument("--repeats",type=int,default=1)
    p.add_argument("--cache",action="store_true")
    p.add_argument("--min-accuracy",type=float,default=.80)
    p.add_argument("--min-recall",type=float,default=.85)
    args=p.parse_args()
    cases=json.loads(Path(args.dataset).read_text())*args.repeats
    report=evaluate(cases,args.url,json.loads(os.environ["RAG_KEYS"]),args.concurrency,args.cache)
    out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="details"},indent=2))
    if report["errors"] or report["acl_violations"] or report["answer_accuracy"]<args.min_accuracy or (report["recall_at_5"] or 0)<args.min_recall:raise SystemExit(1)
if __name__=="__main__":main()
