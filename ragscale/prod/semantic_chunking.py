"""Model-assisted structure-aware chunking with deterministic resource bounds."""
import re
import numpy as np
from ..chunking import blocks

MAX_CHARS = 1550

def _prose_parts(text, max_words=65):
    # Sentence boundaries retain original punctuation; break abnormally long sentences
    # at word boundaries, not in the middle of code or tables.
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        words = sentence.split()
        current = []
        for word in words:
            if len(word) > 700:
                raise ValueError("oversized prose token; repair the source")
            if current and (len(current) >= max_words or len(" ".join(current))+len(word)+1 > 850):
                yield " ".join(current)
                current = []
            current.append(word)
        if current:
            yield " ".join(current)

def semantic_chunks(text, models, threshold=.55, max_words=90, overlap=.15):
    """Split adjacent prose using real normalized model embeddings.

    Fenced code, tables, lists and headings are never split. On size/topic
    boundaries copy a bounded tail of prior prose only (not code/table rows).
    """
    if not 0 <= threshold <= 1 or max_words < 16 or not 0 <= overlap <= .2:
        raise ValueError("invalid semantic chunk settings")
    units=[]
    for block, atomic in blocks(text):
        if atomic:
            if len(block)>MAX_CHARS:
                raise ValueError("oversized atomic block; split the source structurally")
            units.append((block, True))
        else:
            units.extend((part, False) for part in _prose_parts(block))
    # Only prose units are embedded for semantic boundaries. Bounded batches.
    indices=[i for i,(_,atomic) in enumerate(units) if not atomic]
    vectors={}
    for start in range(0,len(indices),32):
        ids=indices[start:start+32]
        values=models.embed([units[i][0] for i in ids],kind="document")
        if len(values)!=len(ids):raise ValueError("invalid segment embeddings")
        for i,v in zip(ids,values,strict=True):
            a=np.asarray(v,dtype=float);norm=float(np.linalg.norm(a))
            if a.ndim!=1 or not np.isfinite(a).all() or norm<=0:raise ValueError("invalid segment vector")
            vectors[i]=a/norm
    result=[];pending=[];previous=None;heading=None
    for i,(part,atomic) in enumerate(units):
        is_heading=atomic and part.lstrip().startswith("#")
        if is_heading:
            if pending:result.append("\n\n".join(t for t,_,_ in pending))
            pending=[];previous=None;heading=part
            pending.append((part,True,None));continue
        current=vectors.get(i)
        candidate="\n\n".join([*(t for t,_,_ in pending),part])
        topic=previous is not None and current is not None and float(np.dot(previous,current))<threshold
        too_big=len(candidate)>MAX_CHARS or len(candidate.split())>max_words
        if pending and (topic or too_big):
            old="\n\n".join(t for t,_,_ in pending)
            result.append(old)
            tail=[]
            # Retain strategic overlap on a size boundary; never mix different topics.
            if not topic and not atomic and not pending[-1][1]:
                tail=pending[-1][0].split()[-max(1,int(max_words*overlap)):] if overlap else []
            pending=[]
            if heading and len(heading)+len(part)+4<=MAX_CHARS and len(heading.split())+len(part.split())<=max_words:
                pending.append((heading,True,None))
            if tail:
                overlap_text=" ".join(tail)
                trial="\n\n".join([*(t for t,_,_ in pending),overlap_text,part])
                if len(trial)<=MAX_CHARS and len(trial.split())<=max_words:
                    pending.append((overlap_text,False,previous))
        pending.append((part,atomic,current))
        previous=current
    if pending:result.append("\n\n".join(t for t,_,_ in pending))
    if any(len(x)>MAX_CHARS for x in result):raise ValueError("semantic chunk budget exceeded")
    return result
