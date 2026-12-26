"""Operator-only direct retrieval ablation against the same published generation."""
import argparse,json,math,time
from pathlib import Path
from statistics import mean
from ragscale.prod.config import Settings,Auth
from ragscale.prod.clients import Qdrant,Models

def metrics(hits,relevant,version,k):
    ranked=hits[:k]
    seen=set();binary=[]
    for _,c in ranked:
        relevant_hit=c.key in relevant and c.version==version and c.key not in seen
        binary.append(int(relevant_hit));seen.add(c.key)
    discounts=lambda labels:sum(v/math.log2(i+2) for i,v in enumerate(labels))
    return {"recall":sum(binary)/max(1,len(relevant)),"mrr":next((1/(i+1) for i,v in enumerate(binary) if v),0),"ndcg":discounts(binary)/max(1e-8,discounts([1]*min(k,len(relevant))))}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset",default="evaluation/test.json")
    p.add_argument("--output",default="evaluation/reports/retrieval-ablation.json")
    p.add_argument("--k",type=int,default=5)
    args=p.parse_args()
    s=Settings.from_env();a=Auth(json.loads(s.keys));q=Qdrant(s);m=Models(s)
    reports={name:[] for name in ("dense","hybrid_rrf","hybrid_cross_encoder")}
    try:
        version=q.resolve();m.ready()
        for case in json.loads(Path(args.dataset).read_text()):
            if not case["documents"]:continue
            principal=a.authenticate(json.loads(s.keys)[case["principal"]]["token"])
            v=m.embed([case["query"]])[0]
            for mode in reports:
                start=time.perf_counter()
                hits=q.retrieve(version,principal,case["query"],v,max(args.k*4,12),hybrid=mode!="dense")
                if mode=="hybrid_cross_encoder":
                    scores=m.rerank(case["query"],[c.title+"\n"+c.text for _,c in hits])
                    hits=[(score,c) for score,(_,c) in sorted(zip(scores,hits),key=lambda x:-x[0])]
                values=metrics(hits,set(case["documents"]),case["version"],args.k)
                reports[mode].append({**values,"query_id":case["id"],"latency_ms":(time.perf_counter()-start)*1000})
        result={"generation":version,"k":args.k,"notes":"Embedding time excluded equally; sequential real retrieval, no response caching; synthetic labels.","modes":{}}
        for name,rows in reports.items():
            ordered=sorted(r["latency_ms"] for r in rows)
            result["modes"][name]={"cases":len(rows),**{key:mean(r[key] for r in rows) for key in ("recall","mrr","ndcg")},"p95_ms":ordered[math.ceil(.95*len(ordered))-1],"details":rows}
        out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps({k:{x:y for x,y in v.items() if x!="details"} for k,v in result["modes"].items()},indent=2))
    finally:q.close();m.close()
if __name__=="__main__":main()
