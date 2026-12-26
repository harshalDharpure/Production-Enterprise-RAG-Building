"""Reproducible synthetic benchmark, with separate cold accuracy and warm workload."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import platform
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import numpy as np
from .engine import Engine, load_documents
from .chunking import make_chunks

CASES=[
 ("How many PTO days can I carry over?","pto",2,"0 PTO days"),
 ("How do I reset the corporate VPN?","vpn",1,"revoke the existing device session"),
 ("What is the API recovery time objective?","deploy",1,"15 minutes"),
 ("How often are database backups created?","backup",1,"6 hours"),
 ("When should I report a security incident?","security",1,"30 minutes"),
 ("How do I roll back the API?","deploy",1,"previous verified container image"),
 ("When must I submit travel reimbursement claims?","expense",1,"30 calendar days"),
 ("What is required before requesting production access?","onboard",1,"security training"),
 ("What is the hotel limit per night?","expense",1,"150 USD per night"),
 ("Which kubectl command performs rollout undo?","deploy",1,"kubectl rollout undo deployment/api"),
 ("How many moons does Jupiter have?",None,None,None)
]
PARAPHRASES=["Please reset the corporate VPN","Please roll back the API","Please tell me the API recovery time objective"]

def percentile(data,p):
    return round(float(np.percentile(data,p)),3) if data else None

def run(docs=1000,repeats=12,concurrency=4):
    cases=CASES.copy()
    if docs:
        for i in sorted(set([0,docs//2,docs-1])):
            cases.append((f"What is the SVC{i:05d} retry budget?",f"service-{i:05d}",1,f"{i%5+1} attempts"))
    results={}
    with TemporaryDirectory() as tmp:
        engine=Engine(tmp,extra=docs,remote=False)
        try:
            for mode,index in engine.indices.items():
                cold=[]; retrieval_hits=0; relevant=0; correct=0; abstentions=0
                details=[]
                for question,key,version,snippet in cases:
                    r=engine.ask("acme",question,mode)
                    cold.append(r["latency_ms"])
                    found=any(x["document"]==key and x["version"]==version for x in r["trace"]["retrieved"]) if key else None
                    ok=(any(c["document"]==key and c["version"]==version and snippet.casefold() in c["quote"].casefold() for c in r["citations"]) if key else r["status"]=="abstained")
                    if key:
                        relevant+=1
                        retrieval_hits+=int(found)
                    else:
                        abstentions+=int(ok)
                    correct+=int(ok)
                    details.append({"query":question,"expected_document":key,"expected_version":version,"expected_snippet":snippet,"retrieval_hit":found,"correct":ok,"answer":r["answer"]})
                workload=([q for q,*_ in cases]+PARAPHRASES)*repeats
                before=engine.metrics("acme")[mode]
                start=perf_counter()
                with ThreadPoolExecutor(max_workers=concurrency) as pool:
                    responses=list(pool.map(lambda q:engine.ask("acme",q,mode),workload))
                duration=perf_counter()-start
                after=engine.metrics("acme")[mode]
                delta={k:v-before.get(k,0) for k,v in after.items()}
                chunks=make_chunks(load_documents(docs),mode=="optimized")
                source_docs=load_documents(docs)
                code=next(d.text.split("```")[1] for d in source_docs if d.key=="deploy")
                table=next(d.text[d.text.index("| Expense"): ] for d in source_docs if d.key=="expense")
                results[mode]={
                    "structure_integrity":{"full_code_block":any("```"+code+"```" in c.text for c in chunks),"full_expense_table":any(table in c.text for c in chunks)},
                    "retired_pto_chunks":sum(c.tenant=="acme" and c.key=="pto" and c.version==1 for c in chunks),
                    "chunks":index.count,"vector_matrix_bytes":index.vector_bytes,
                    "vector_bytes_per_chunk":index.vector_bytes/index.count,
                    "cold_retrieval_hit_at_5":round(retrieval_hits/relevant,4),
                    "cold_answer_accuracy":round(correct/len(cases),4),
                    "cold_unknown_abstentions":abstentions,
                    "cold_p50_ms":percentile(cold,50),"cold_p95_ms":percentile(cold,95),
                    "warm_requests":len(workload),"warm_p50_ms":percentile([r["latency_ms"] for r in responses],50),"warm_p95_ms":percentile([r["latency_ms"] for r in responses],95),
                    "warm_throughput_qps":round(len(workload)/duration,2),"warm_response_cache_hit_rate":round((delta.get("l1_hits",0)+delta.get("l2_hits",0))/len(workload),4),
                    "warm_counters":delta,"cold_cases":details}
        finally:
            engine.close()
    return {"configuration":{"synthetic_extra_docs":docs,"base_docs":9,"repeats":repeats,"concurrency":concurrency,"python":platform.python_version(),"platform":platform.platform(),"embedding":"offline 384-d signed hashing","notes":"Single-machine, in-process exact search; mixed repeated workload; no LLM/network cost measured. Cold means first query per case, not empty OS caches. Raw vector matrices exclude lexical structures and payloads."},"results":results}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs",type=int,default=1000)
    parser.add_argument("--repeats",type=int,default=12)
    parser.add_argument("--concurrency",type=int,default=4)
    parser.add_argument("--output",default="benchmarks/local.json")
    args=parser.parse_args()
    if min(args.repeats,args.concurrency)<1 or args.docs<0:
        parser.error("docs >= 0; repeats and concurrency >= 1")
    result=run(args.docs,args.repeats,args.concurrency)
    path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps({mode:{k:v for k,v in data.items() if k!="cold_cases"} for mode,data in result["results"].items()},indent=2))
    print("Wrote",path)
if __name__=="__main__":
    main()
