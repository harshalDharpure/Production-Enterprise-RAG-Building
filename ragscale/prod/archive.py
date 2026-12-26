"""Operator-only cold vector archive. No automatic deletion or alias activation.

Streams Qdrant immutable collection points (both vector types and ACL payloads)
as a checksummed gzip JSONL file. Copy to an approved cold/object-storage tier.
Restore into a new compatible staging collection; publish separately.
"""
import argparse,gzip,hashlib,json,math,re,uuid
from pathlib import Path
from .config import Settings,DependencyError
from .clients import Qdrant
from .ingest import wait_healthy

def file_sha(path):
    with Path(path).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def _check_name(s,name):
    if not re.fullmatch("rs_"+s.index_profile+r"_[A-Za-z0-9_-]+",name):
        raise ValueError("collection and model profile mismatch")

def _point(p,s):
    if not isinstance(p,dict) or not isinstance(p.get("payload"),dict):raise ValueError("invalid point")
    payload=p["payload"];vector=p.get("vector")
    if not isinstance(vector,dict):raise ValueError("missing vectors")
    dense=vector.get("dense");sparse=vector.get("sparse")
    if not isinstance(dense,list) or len(dense)!=s.dimension or any(type(x) not in (int,float) or not math.isfinite(x) for x in dense):raise ValueError("invalid dense dimension or values")
    if not isinstance(sparse,dict) or not isinstance(sparse.get("indices"),list) or not isinstance(sparse.get("values"),list):raise ValueError("invalid sparse vector")
    ids=sparse["indices"];vals=sparse["values"]
    if len(ids)!=len(vals) or any(type(i) is not int or i<0 or i>=2**32 for i in ids) or len(ids)!=len(set(ids)) or any(type(x) not in (int,float) or not math.isfinite(x) for x in vals):raise ValueError("invalid sparse values")
    if any(not isinstance(payload.get(k),str) or not payload[k] for k in ("id","tenant","key","title","text")) or type(payload.get("version")) is not int or payload["version"]<1:raise ValueError("invalid payload")
    groups=payload.get("groups")
    if not isinstance(groups,list) or not groups or any(not isinstance(x,str) or not x for x in groups) or ("*" in groups and len(groups)!=1):raise ValueError("invalid ACL")
    if str(uuid.uuid5(uuid.NAMESPACE_URL,payload["id"]))!=str(p.get("id")):raise ValueError("point identifier mismatch")
    return {"id":p["id"],"payload":payload,"vector":{"dense":dense,"sparse":sparse}}

def export(q,s,name,path):
    _check_name(s,name)
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    expected=q.count(name);count=0;offset=None
    if expected<=0:raise ValueError("empty collection")
    # exclusive creation: never overwrite an existing backup
    with path.open("xb") as raw:
        with gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as f:
            def line(x):f.write(json.dumps(x,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()+b"\n")
            line({"format":"ragscale-vector-archive-v1","collection":name,"index_profile":s.index_profile,"dimension":s.dimension,"points":expected})
            while True:
                body={"limit":128,"with_payload":True,"with_vector":True}
                if offset is not None:body["offset"]=offset
                page=q.http.call("POST",f"/collections/{name}/points/scroll?consistency=majority",body)["result"]
                for p in page["points"]:
                    line(_point(p,s));count+=1
                    if count>expected:raise DependencyError("collection changed during export")
                nxt=page.get("next_page_offset")
                if nxt is None:break
                if nxt==offset or not page["points"]:raise DependencyError("scroll failed to advance")
                offset=nxt
    if count!=expected or q.count(name)!=expected:raise DependencyError("archive count mismatch; discard incomplete archive")
    return {"file":str(path),"sha256":file_sha(path),"points":count,"bytes":path.stat().st_size,"collection":name}

def _read(s,path):
    with gzip.open(path,"rt",encoding="utf-8") as f:
        first=f.readline(1_000_000)
        header=json.loads(first)
        if header.get("format")!="ragscale-vector-archive-v1" or header.get("index_profile")!=s.index_profile or header.get("dimension")!=s.dimension or type(header.get("points")) is not int or header["points"]<=0:raise ValueError("archive profile mismatch")
        yield header
        while True:
            line=f.readline(1_000_000)
            if not line:break
            if not line.endswith("\n"):raise ValueError("oversized or incomplete record")
            yield _point(json.loads(line),s)

def restore(q,s,path,sha256,timeout=300):
    if not re.fullmatch(r"[a-f0-9]{64}",sha256) or file_sha(path)!=sha256:raise ValueError("archive checksum mismatch")
    # Validate entire archive before creating collection, then stream again.
    data=_read(s,path);header=next(data);count=sum(1 for _ in data)
    if count!=header["points"]:raise ValueError("archive point count mismatch")
    if q.peers()<s.replicas:raise DependencyError("insufficient Qdrant peers")
    name="rs_"+s.index_profile+"_"+uuid.uuid4().hex[:16]
    q.create(name)
    data=_read(s,path);next(data);batch=[]
    for p in data:
        batch.append(p)
        if len(batch)==64:
            q.http.call("PUT",f"/collections/{name}/points?wait=true&ordering=strong",{"points":batch});batch=[]
    if batch:q.http.call("PUT",f"/collections/{name}/points?wait=true&ordering=strong",{"points":batch})
    wait_healthy(q,name,count,timeout)
    return {"collection":name,"points":count,"published":False,"sha256":sha256}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    e=sub.add_parser("export");e.add_argument("--collection",required=True);e.add_argument("--output",required=True,type=Path)
    r=sub.add_parser("restore");r.add_argument("--input",required=True,type=Path);r.add_argument("--sha256",required=True);r.add_argument("--timeout",type=int,default=300)
    a=p.parse_args();s=Settings.from_env();q=Qdrant(s)
    try:print(json.dumps(export(q,s,a.collection,a.output) if a.command=="export" else restore(q,s,a.input,a.sha256,a.timeout),indent=2))
    finally:q.close()
if __name__=="__main__":main()
