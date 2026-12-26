"""Low-cardinality Prometheus exposition without collecting customer text."""
from collections import Counter, defaultdict
from threading import Lock
from time import perf_counter
from contextlib import contextmanager

BUCKETS=(.005,.01,.025,.05,.1,.25,.5,1,2.5,5,10,30,60,120)
class Metrics:
    def __init__(self):
        self.lock=Lock();self.counters=Counter();self.hist=defaultdict(lambda:[0.0,0,[0]*len(BUCKETS)])
        self.inflight=0
    def inc(self,name,label="all",n=1):
        with self.lock:self.counters[(name,label)]+=n
    def observe(self,stage,seconds):
        with self.lock:
            hist=self.hist[stage];hist[0]+=seconds;hist[1]+=1
            for i,b in enumerate(BUCKETS):
                if seconds<=b:hist[2][i]+=1
    @contextmanager
    def time(self,stage):
        begin=perf_counter()
        try:yield
        finally:self.observe(stage,perf_counter()-begin)
    def active(self,delta):
        with self.lock:self.inflight+=delta
    def exposition(self):
        with self.lock:
            lines=["# HELP ragscale_events_total RAGScale event counters","# TYPE ragscale_events_total counter"]
            for (name,label),n in sorted(self.counters.items()):
                lines.append(f'ragscale_events_total{{event="{name}",outcome="{label}"}} {n}')
            lines+=["# HELP ragscale_stage_duration_seconds RAGScale stage latency","# TYPE ragscale_stage_duration_seconds histogram"]
            for stage,(total,count,buckets) in sorted(self.hist.items()):
                for bucket,n in zip(BUCKETS,buckets):
                    lines.append(f'ragscale_stage_duration_seconds_bucket{{stage="{stage}",le="{bucket}"}} {n}')
                lines += [f'ragscale_stage_duration_seconds_bucket{{stage="{stage}",le="+Inf"}} {count}',f'ragscale_stage_duration_seconds_sum{{stage="{stage}"}} {total}',f'ragscale_stage_duration_seconds_count{{stage="{stage}"}} {count}']
            lines += ["# TYPE ragscale_inflight gauge",f"ragscale_inflight {self.inflight}"]
            return "\n".join(lines)+"\n"
