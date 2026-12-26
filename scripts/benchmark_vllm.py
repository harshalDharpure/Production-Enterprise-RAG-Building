"""Measure a real OpenAI-compatible vLLM endpoint: TTFT, TPOT, tokens, concurrency."""
import argparse, json, math, os, time, subprocess, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import httpx

def pct(values,p):
    if not values:return None
    a=sorted(values);return round(a[math.ceil(len(a)*p)-1],4)

def measure(http,model,prompt,max_tokens):
    begin=time.perf_counter();first=None;last=None;usage=None
    chunks=0
    try:
        with http.stream("POST","/chat/completions",json={"model":model,"messages":[{"role":"user","content":prompt}],"temperature":0,"max_tokens":max_tokens,"stream":True,"stream_options":{"include_usage":True}}) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.startswith("data:"):continue
                value=line[5:].strip()
                if value=="[DONE]":break
                data=json.loads(value)
                if data.get("usage"):usage=data["usage"]
                content=(data.get("choices") or [{}])[0].get("delta",{}).get("content")
                if content:
                    now=time.perf_counter()
                    if first is None:first=now
                    last=now;chunks+=1
        end=time.perf_counter()
        tokens=usage.get("completion_tokens") if usage else None
        tpot=(last-first)/(tokens-1) if first is not None and tokens and tokens>1 else None
        if first is None:raise RuntimeError("no streamed content")
        return {"success":True,"ttft_s":first-begin,"e2e_s":end-begin,"tpot_s":tpot,"completion_tokens":tokens,"prompt_tokens":usage.get("prompt_tokens") if usage else None,"stream_chunks":chunks}
    except Exception as e:return {"success":False,"error":type(e).__name__,"e2e_s":time.perf_counter()-begin}

def sample_gpu(stop,samples):
    while not stop.is_set():
        try:
            raw=subprocess.check_output(["nvidia-smi","--query-gpu=index,memory.used,memory.total,utilization.gpu","--format=csv,noheader,nounits"],text=True,timeout=4)
            for line in raw.strip().splitlines():
                i,used,total,util=(float(x.strip()) for x in line.split(","))
                samples.append({"gpu":int(i),"memory_used_mib":used,"memory_total_mib":total,"utilization_pct":util})
        except (OSError,subprocess.SubprocessError,ValueError):return
        stop.wait(.5)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url",default=os.getenv("LLM_URL","http://localhost:8002/v1"))
    p.add_argument("--model",default=os.getenv("LLM_MODEL","ragscale-chat"))
    p.add_argument("--requests",type=int,default=40)
    p.add_argument("--concurrency",type=int,default=4)
    p.add_argument("--max-tokens",type=int,default=128)
    p.add_argument("--sample-gpu",action="store_true",help="sample nvidia-smi on the GPU host")
    p.add_argument("--output",default="evaluation/reports/vllm.json")
    args=p.parse_args()
    prompts=["Explain how to verify evidence in an enterprise RAG system in five concise points.","Compare cache invalidation and version-aware retrieval with examples.","Describe the tradeoffs of INT8 search, reranking and distributed sharding.","Explain continuous batching and KV cache at a high level."]
    with httpx.Client(base_url=args.url.rstrip("/"),headers={"Authorization":"Bearer "+os.environ["LLM_API_KEY"]},timeout=120,limits=httpx.Limits(max_connections=args.concurrency)) as http:
        warmup=measure(http,args.model,prompts[0],args.max_tokens)
        if not warmup["success"]:raise SystemExit("Warmup failed")
        stop=threading.Event();samples=[]
        sampler=threading.Thread(target=sample_gpu,args=(stop,samples),daemon=True)
        if args.sample_gpu:sampler.start()
        start=time.perf_counter()
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:rows=list(pool.map(lambda i:measure(http,args.model,prompts[i%len(prompts)],args.max_tokens),range(args.requests)))
        elapsed=time.perf_counter()-start
        stop.set()
        if args.sample_gpu:sampler.join(timeout=5)
        gpu=None
        try:
            resp=http.get(args.url.rstrip("/").removesuffix("/v1")+"/metrics");resp.raise_for_status()
            gpu=[line for line in resp.text.splitlines() if line.startswith(("vllm:gpu_cache_usage_perc","vllm:kv_cache_usage_perc","vllm:num_requests_running","vllm:num_requests_waiting"))]
        except Exception:pass
    good=[r for r in rows if r["success"]]
    tokens=[r["completion_tokens"] for r in good if r["completion_tokens"] is not None]
    report={"model":args.model,"requests":args.requests,"concurrency":args.concurrency,"successes":len(good),"errors":args.requests-len(good),"ttft_p50_s":pct([r["ttft_s"] for r in good],.5),"ttft_p95_s":pct([r["ttft_s"] for r in good],.95),"e2e_p95_s":pct([r["e2e_s"] for r in good],.95),"tpot_p95_s":pct([r["tpot_s"] for r in good if r["tpot_s"] is not None],.95),"output_tokens_per_s":sum(tokens)/elapsed if len(tokens)==len(good) and good else None,"request_throughput":len(good)/elapsed,"gpu_server_samples":gpu,"gpu_host_memory_samples":samples,"gpu_host_peak_memory_mib":{str(i):max(x["memory_used_mib"] for x in samples if x["gpu"]==i) for i in sorted({x["gpu"] for x in samples})},"notes":"Client TTFT and last-minus-first token time include network and stream buffering. Token throughput only when server reports completion usage. GPU host samples measure whole-device VRAM, not per-process allocations; only valid when the sampler runs on the model host.","details":rows}
    out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="details"},indent=2))
    if report["errors"]:raise SystemExit(1)
if __name__=="__main__":main()
