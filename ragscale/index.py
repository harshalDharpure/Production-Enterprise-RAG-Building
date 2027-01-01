"""Tenant-partitioned exact vector search; local shards and SQLite payload tier."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from threading import Lock
import json
import sqlite3
import numpy as np
from .chunking import Chunk
from .embedding import Encoder, features

class PayloadStore:
    def __init__(self, path: Path, chunks: list[Chunk], hot_capacity: int):
        self.path, self.hot_capacity = path, hot_capacity
        self.hot, self.lock = OrderedDict(), Lock()
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS payload (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
            db.execute("DELETE FROM payload")
            db.executemany("INSERT INTO payload VALUES (?,?)",[(c.id,json.dumps(asdict(c))) for c in chunks])
    def get(self, cid: str):
        with self.lock:
            if cid in self.hot:
                self.hot.move_to_end(cid)
                return self.hot[cid],True
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT body FROM payload WHERE id=?",(cid,)).fetchone()
        if row is None:
            raise KeyError(cid)
        value = Chunk(**json.loads(row[0]))
        with self.lock:
            self.hot[cid] = value
            self.hot.move_to_end(cid)
            while len(self.hot)>self.hot_capacity:
                self.hot.popitem(last=False)
        return value,False

class Shard:
    def __init__(self, chunks, encoder, quantized):
        self.ids = [c.id for c in chunks]
        self.lex = [set(features(c.title+" "+c.text)) for c in chunks]
        m = np.stack([encoder.encode(c.title+" "+c.text)[0] for c in chunks])
        self.quantized = quantized
        self.matrix = np.rint(m*127).astype(np.int8) if quantized else m
    def search(self, embedding, query_features, k):
        # Compute only a small batch float decode at a time, avoiding an index-sized copy.
        hits = []
        for start in range(0,len(self.ids),256):
            mat = self.matrix[start:start+256]
            score = (mat.astype(np.float32)/127 if self.quantized else mat) @ embedding
            for offset, val in enumerate(score):
                idx = start+offset
                coverage = len(query_features & self.lex[idx])/max(1,len(query_features))
                hits.append((.65*float(val)+.35*coverage,self.ids[idx]))
        return sorted(hits,key=lambda x:(-x[0],x[1]))[:k]

class Index:
    def __init__(self, chunks, encoder: Encoder, path: Path, shards=4, quantized=True, hot_capacity=128):
        self.store = PayloadStore(path,chunks,hot_capacity)
        self.shards = {}
        self.count = len(chunks)
        groups = {}
        for c in chunks:
            number = int(sha256(c.id.encode()).hexdigest(),16)%shards
            groups.setdefault((c.tenant,number),[]).append(c)
        for (tenant,_), group in groups.items():
            self.shards.setdefault(tenant,[]).append(Shard(group,encoder,quantized))
        self.executor = ThreadPoolExecutor(max_workers=max(1,shards))
        self.vector_bytes = sum(s.matrix.nbytes for shards in self.shards.values() for s in shards)
        self.generation = sha256(json.dumps([asdict(c) for c in chunks],sort_keys=True).encode()).hexdigest()
    def search(self, tenant, query, embedding,k):
        selected = self.shards.get(tenant,[])
        futures = [self.executor.submit(s.search,embedding,set(features(query)),k) for s in selected]
        scored = [item for future in futures for item in future.result()]
        hits = []
        for score,cid in sorted(scored,key=lambda x:(-x[0],x[1]))[:k]:
            c,hot = self.store.get(cid)
            hits.append((score,c,hot))
        return hits
    def close(self):
        self.executor.shutdown()
