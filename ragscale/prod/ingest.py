"""Operator-only ingestion: immutable generation, replica verification, atomic publication."""
import argparse,json,re,uuid,time
from pathlib import Path
from dataclasses import asdict
from ..chunking import Document,Chunk,adaptive
from .config import Settings,digest,DependencyError
from .clients import Qdrant,Models
from .documents import parse,ALLOWED
from .semantic_chunking import semantic_chunks

def read_corpus(path,models=None):
    rows=json.loads(Path(path).read_text(encoding="utf8"))
    if not isinstance(rows,list) or not rows:raise ValueError("nonempty corpus required")
    latest={};seen=set();root=Path(path).resolve().parent
    for raw in rows:
        row=dict(raw)
        groups=row.pop("groups",["*"])
        if not isinstance(groups,list) or not groups or any(not isinstance(g,str) or not g for g in groups) or ("*" in groups and len(groups)!=1):
            raise ValueError("invalid document groups")
        if "path" in row:
            if "text" in row:raise ValueError("supply path or text, not both")
            source=(root/row.pop("path")).resolve()
            if not source.is_relative_to(root) or source.suffix.lower() not in ALLOWED:
                raise ValueError("invalid manifest path")
            row["text"]=parse(source)
        doc=Document(**row)
        if any(not isinstance(x,str) or not x.strip() for x in (doc.tenant,doc.key,doc.title,doc.text)) or ":" in doc.tenant or ":" in doc.key or len(doc.title)>160 or type(doc.version) is not int or doc.version<1:
            raise ValueError("invalid document metadata")
        ident=(doc.tenant,doc.key,doc.version)
        if ident in seen:raise ValueError("duplicate document version")
        seen.add(ident)
        key=ident[:2]
        if key not in latest or doc.version>latest[key][0].version:
            latest[key]=(doc,tuple(sorted(set(groups))))
    items=[]
    for doc,groups in latest.values():
        parts=semantic_chunks(doc.text,models) if models is not None else adaptive(doc.text,max_words=90,overlap=.15)
        for i,text in enumerate(parts):
            if len(doc.title+"\n"+text)>1900:
                # Prefer explicit operator repair over silently truncating code/tables.
                raise ValueError(f"oversized atomic block in {doc.key}; split source into smaller sections")
            items.append((Chunk(f"{doc.tenant}:{doc.key}:v{doc.version}:{i}",doc.tenant,doc.key,doc.version,doc.title,text),groups))
    if not items:raise ValueError("empty index")
    return items

def wait_healthy(q,name,expected,timeout=300):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        collection=q.collection(name)
        if collection.get("status")=="green" and q.count(name)==expected:
            # Verify both local and remote replica states, not just a successfully accepted write.
            info=q.http.call("GET",f"/collections/{name}/cluster")["result"]
            shards=[*info.get("local_shards",[]),*info.get("remote_shards",[])]
            distinct={(s["shard_id"],s.get("peer_id",info.get("peer_id"))) for s in shards if s.get("state")=="Active"}
            if len(distinct)>=q.s.shards*q.s.replicas:return
        time.sleep(2)
    raise DependencyError("staged index not healthy or replica/count checks failed")

def build(s,q,models,items,publish=False,timeout=300):
    models.ready()
    if q.peers()<s.replicas:raise DependencyError("insufficient Qdrant peers for configured replication")
    name="rs_"+s.index_profile+"_"+uuid.uuid4().hex[:16]
    q.create(name)
    for i in range(0,len(items),32):
        batch=items[i:i+32]
        vectors=models.embed([c.title+"\n"+c.text for c,_ in batch],kind="document")
        q.batch(name,batch,vectors)
    wait_healthy(q,name,len(items),timeout)
    if publish:q.publish(name)
    return {"collection":name,"chunks":len(items),"published":publish,"index_profile":s.index_profile,"corpus_sha256":digest([(asdict(c),groups) for c,groups in items])}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus",type=Path)
    parser.add_argument("--publish",action="store_true")
    parser.add_argument("--activate",help="Activate/rollback to a previously validated compatible immutable generation")
    parser.add_argument("--output",type=Path)
    parser.add_argument("--timeout",type=int,default=300)
    args=parser.parse_args()
    if bool(args.corpus)==bool(args.activate):parser.error("specify exactly one of --corpus or --activate")
    if args.activate and not args.publish:parser.error("--activate requires --publish")
    s=Settings.from_env()
    q=Qdrant(s);models=Models(s)
    import redis
    client=redis.Redis.from_url(s.redis_url,socket_connect_timeout=3,socket_timeout=3)
    # Single operator writer. Lock only around alias publication, not expensive embedding.
    try:
        if args.corpus:
            models.ready()
            result=build(s,q,models,read_corpus(args.corpus,models),False,args.timeout)
        else:
            name=args.activate
            if not re.fullmatch(r"rs_"+s.index_profile+r"_[0-9a-f]{16}",name):raise ValueError("incompatible generation")
            count=q.count(name)
            if count<1:raise ValueError("empty generation")
            wait_healthy(q,name,count,args.timeout)
            result={"collection":name,"chunks":count,"published":False}
        if args.publish:
            with client.lock("rs:publish:"+s.alias,timeout=120,blocking_timeout=5):
                q.publish(result["collection"])
                if q.resolve()!=result["collection"]:raise DependencyError("alias verification failed")
                result["published"]=True
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps(result,indent=2))
    finally:
        client.close();q.close();models.close()
if __name__=="__main__":main()
