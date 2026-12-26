"""Deterministic offline encoder; optional OpenAI-compatible embedding service."""
import hashlib
import json
import os
import re
import urllib.request
from collections import OrderedDict
from threading import Lock
import numpy as np

ALIASES = {"vacation":"pto","leave":"pto","rollover":"carryover","carry":"carryover","days":"days","revert":"rollback","rollback":"rollback","resetting":"reset","reimbursement":"expense","expenses":"expense","backups":"backup","restore":"restore","incidents":"incident","reports":"report"}
STOP = {"a","an","the","of","to","and","in","is","for","are","on","be","by","from","can","i","how","what","do","we","my","does","with","please","many","much"}

def normalize(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+",text.casefold()))

def features(text: str) -> list[str]:
    words = [ALIASES.get(w,w) for w in normalize(text).split() if w not in STOP]
    return words + ["_".join(pair) for pair in zip(words,words[1:])]

def request_json(url: str, payload: dict, token: str, timeout: float=30) -> dict:
    headers = {"Content-Type":"application/json"}
    if token:
        headers["Authorization"] = "Bearer "+token
    req = urllib.request.Request(url, json.dumps(payload).encode(), headers)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)

class Encoder:
    def __init__(self, dimension: int=384, capacity: int=4096, endpoint: str|None=None):
        self.dimension, self.capacity = dimension, capacity
        self.endpoint = endpoint
        self.model = os.getenv("RAGSCALE_EMBED_MODEL","embedding")
        self.token = os.getenv("RAGSCALE_EMBED_TOKEN","")
        self.cache = OrderedDict()
        self.lock = Lock()

    def encode(self, text: str, cached: bool=True):
        key = normalize(text) if not self.endpoint else text
        if cached:
            with self.lock:
                if key in self.cache:
                    self.cache.move_to_end(key)
                    return self.cache[key], True
        if self.endpoint:
            obj = request_json(self.endpoint.rstrip("/")+"/embeddings", {"model":self.model,"input":text},self.token)
            v = np.asarray(obj["data"][0]["embedding"],dtype=np.float32)
            if v.shape != (self.dimension,) or not np.isfinite(v).all():
                raise ValueError("embedding dimension mismatch or non-finite embedding")
        else:
            v = np.zeros(self.dimension, dtype=np.float32)
            for feat in features(text):
                h = hashlib.blake2b(feat.encode(), digest_size=8).digest()
                v[int.from_bytes(h,"little") % self.dimension] += 1 if h[0]&1 else -1
        norm = np.linalg.norm(v)
        if norm:
            v /= norm
        v.flags.writeable = False
        if cached:
            with self.lock:
                self.cache[key] = v
                self.cache.move_to_end(key)
                while len(self.cache)>self.capacity:
                    self.cache.popitem(last=False)
        return v,False
