"""Compare two real quality reports for the same cases (before and after adaptation)."""
import argparse,json
from pathlib import Path
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("before");p.add_argument("after");a=p.parse_args()
    x,y=[json.loads(Path(f).read_text()) for f in (a.before,a.after)]
    if sorted(r["id"] for r in x["details"])!=sorted(r["id"] for r in y["details"]):raise SystemExit("Reports use different cases")
    if x["errors"] or y["errors"] or x["acl_violations"] or y["acl_violations"]:raise SystemExit("Failed or unsafe benchmark cannot be treated as a quality improvement")
    metrics=("answer_accuracy","recall_at_5","mrr_at_5","abstention_accuracy","p95_ms","qps")
    print(json.dumps({k:{"before":x[k],"after":y[k],"delta":y[k]-x[k]} for k in metrics if x[k] is not None and y[k] is not None},indent=2))
if __name__=="__main__":main()
