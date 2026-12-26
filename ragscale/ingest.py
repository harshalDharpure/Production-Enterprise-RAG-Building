"""Convert a versioned Markdown manifest into RAGScale corpus JSON."""
import argparse
import json
from pathlib import Path
from .engine import load_documents

def convert(manifest: Path,output: Path):
    manifest=manifest.resolve()
    root=manifest.parent
    entries=json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(entries,list) or not entries:
        raise ValueError("manifest must be a nonempty array")
    documents=[]
    for entry in entries:
        d=dict(entry)
        path=(root/d.pop("path")).resolve()
        if not path.is_relative_to(root) or path.suffix.lower() not in {".md",".txt"}:
            raise ValueError("source must be Markdown or text within the manifest directory")
        if path.stat().st_size>2_000_000:
            raise ValueError("source exceeds the 2 MB demo limit")
        d["text"]=path.read_text(encoding="utf-8")
        documents.append(d)
    output.parent.mkdir(parents=True,exist_ok=True)
    temp=output.with_suffix(output.suffix+".tmp")
    try:
        temp.write_text(json.dumps(documents,indent=2)+"\n",encoding="utf-8")
        load_documents(corpus=temp)
        temp.replace(output)
    finally:
        if temp.exists():temp.unlink()
    return len(documents)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    print(f"Converted {convert(args.manifest,args.output)} documents to {args.output}")
