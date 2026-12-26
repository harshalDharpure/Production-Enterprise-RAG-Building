"""Static validation of deployment manifests, evaluation splits and dashboard configs."""
from pathlib import Path
import json, subprocess, sys
import yaml
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
def main():
    files=[*ROOT.glob("compose*.yaml"),*ROOT.glob(".github/workflows/*.yml"),*ROOT.glob("deploy/**/*.yaml"),*ROOT.glob("deploy/**/*.yml")]
    for path in files:
        docs=list(yaml.safe_load_all(path.read_text()))
        assert all(isinstance(d,dict) for d in docs),path
    data={name:json.loads((ROOT/f"evaluation/{name}.json").read_text()) for name in ("train","validation","test","corpus")}
    train={x["document"] for x in data["train"]};valid={x["document"] for x in data["validation"]};test={d for x in data["test"] for d in x["documents"] if x["category"]=="held_out_service"}
    assert not train&valid and not (train|valid)&test
    assert len({x["id"] for x in data["test"]})==len(data["test"])
    from ragscale.prod.ingest import read_corpus
    assert read_corpus(ROOT/"evaluation/corpus.json")
    for path in ROOT.glob("deploy/**/ragscale.json"):
        dash=json.loads(path.read_text());assert len(dash["panels"])>=8
    print(f"Validated {len(files)} YAML files, data splits ({len(train)}/{len(valid)}/{len(test)} service documents), corpus, Grafana dashboards.")
if __name__=="__main__":main()
