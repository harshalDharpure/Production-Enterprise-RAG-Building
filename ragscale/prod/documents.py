"""Bounded local file parsers for Markdown, text, text PDFs and DOCX.
Scanned PDFs require OCR upstream. Parsing is an operator-side job, not a public upload API.
"""
from pathlib import Path
from zipfile import ZipFile

ALLOWED={".md",".txt",".pdf",".docx"}
MAX_SOURCE=20_000_000
MAX_EXTRACTED=2_000_000

def parse(path:Path):
    if path.suffix.lower() not in ALLOWED or path.stat().st_size>MAX_SOURCE:
        raise ValueError("unsupported or oversized source document")
    suffix=path.suffix.lower()
    if suffix in (".md",".txt"):
        text=path.read_text(encoding="utf8")
    elif suffix==".pdf":
        from pypdf import PdfReader
        reader=PdfReader(path)
        if reader.is_encrypted or len(reader.pages)>400:raise ValueError("encrypted or oversized PDF")
        blocks=[]
        for i,page in enumerate(reader.pages,1):
            text=page.extract_text() or ""
            if text.strip():blocks.append(f"## Page {i}\n\n{text.strip()}")
            if sum(map(len,blocks))>MAX_EXTRACTED:raise ValueError("PDF extracted-text budget exceeded")
        text="\n\n".join(blocks)
    else:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        with ZipFile(path) as archive:
            if sum(x.file_size for x in archive.infolist())>50_000_000:raise ValueError("DOCX uncompressed size exceeds limit")
        doc=Document(path);blocks=[]
        for child in doc.element.body.iterchildren():
            tag=child.tag.rsplit("}",1)[-1]
            if tag=="p":
                p=Paragraph(child,doc)
                if p.text.strip():
                    prefix="# " if p.style and p.style.name.startswith("Heading") else ""
                    blocks.append(prefix+p.text)
            elif tag=="tbl":
                table=Table(child,doc)
                rows=[[cell.text.replace("|","\\|").replace("\n"," ") for cell in row.cells] for row in table.rows]
                if rows:
                    header="| "+" | ".join(rows[0])+" |"
                    separator="| "+" | ".join(["---"]*len(rows[0]))+" |"
                    blocks.append("\n".join([header,separator,*["| "+" | ".join(row)+" |" for row in rows[1:]]]))
        text="\n\n".join(blocks)
    if not text.strip() or len(text)>MAX_EXTRACTED:
        raise ValueError("no extractable text or extracted text exceeds budget")
    return text
