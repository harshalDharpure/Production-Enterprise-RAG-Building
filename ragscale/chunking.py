"""Structure-aware contiguous segmentation with bounded prose overlap."""
import re
from dataclasses import dataclass
from typing import Iterable

@dataclass(frozen=True)
class Document:
    tenant: str
    key: str
    version: int
    title: str
    text: str

@dataclass(frozen=True)
class Chunk:
    id: str
    tenant: str
    key: str
    version: int
    title: str
    text: str

def blocks(text: str) -> Iterable[tuple[str, bool]]:
    """Keep contiguous fenced code, Markdown tables and list groups atomic."""
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        start = i
        fence = re.match(r"^\s*(`{3,}|~{3,})", line)
        if fence:
            i += 1
            marker = fence.group(1)
            while i < len(lines):
                last = re.match(r"^\s*(" + re.escape(marker[0]) + r"{"+str(len(marker))+r",})\s*$", lines[i])
                i += 1
                if last:
                    break
            yield "\n".join(lines[start:i]), True
        elif line.lstrip().startswith("|") or re.match(r"^\s*(?:[-*+] |\d+\. )", line):
            table = line.lstrip().startswith("|")
            i += 1
            while i < len(lines) and (lines[i].lstrip().startswith("|") if table else bool(re.match(r"^\s*(?:[-*+] |\d+\. |\s{2,}\S)", lines[i]))):
                i += 1
            yield "\n".join(lines[start:i]), True
        elif line.startswith("#"):
            i += 1
            yield line, True
        else:
            i += 1
            while i < len(lines) and lines[i].strip() and not re.match(r"^\s*(?:#|`{3}|~{3}|\||[-*+] |\d+\. )", lines[i]):
                i += 1
            yield "\n".join(lines[start:i]), False

def tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower())) - {"a","an","the","of","to","and","in","is","for","are","on","be","by","from"}

def adaptive(text: str, max_words: int=100, overlap: float=.15) -> list[str]:
    if max_words < 8 or not 0 <= overlap < .5:
        raise ValueError("invalid chunk settings")
    result, pending = [], []
    words = 0
    previous = set()
    def flush():
        nonlocal pending, words, previous
        if pending:
            result.append("\n\n".join(pending))
        pending, words, previous = [], 0, set()
    for block, atomic in blocks(text):
        # Split long prose only; atomic blocks may exceed the soft target.
        parts = [block]
        if not atomic and len(block.split()) > max_words:
            words_list = block.split()
            stride = max(1, max_words - int(max_words * overlap))
            parts = [" ".join(words_list[i:i+max_words]) for i in range(0, len(words_list), stride)]
        for part in parts:
            n = len(part.split())
            vocabulary = tokens(part)
            heading = part.startswith("#")
            similarity = len(previous & vocabulary) / max(1, len(previous | vocabulary))
            if pending and (heading or words+n>max_words or (words>=max_words//2 and similarity<.08)):
                flush()
            pending.append(part)
            words += n
            previous = vocabulary
    flush()
    return result

def make_chunks(docs: Iterable[Document], optimized: bool) -> list[Chunk]:
    docs = list(docs)
    if optimized:
        latest = {}
        for d in docs:
            key = d.tenant, d.key
            if key not in latest or d.version > latest[key].version:
                latest[key] = d
        docs = list(latest.values())
    chunks = []
    for d in docs:
        if optimized:
            parts = adaptive(d.text)
        else:
            words = list(re.finditer(r"\S+", d.text))
            parts = [d.text[words[i].start():words[min(i+31,len(words)-1)].end()] for i in range(0,len(words),32)]
        for i, part in enumerate(parts):
            chunks.append(Chunk(f"{d.tenant}:{d.key}:v{d.version}:{i}",d.tenant,d.key,d.version,d.title,part))
    return chunks
