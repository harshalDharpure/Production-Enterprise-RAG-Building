import importlib.util,json,tempfile,unittest
from pathlib import Path
from ragscale.prod.documents import parse
from ragscale.prod.ingest import read_corpus
from training.train_llm import masked_tokens
ROOT=Path(__file__).resolve().parents[1]

class AssetTests(unittest.TestCase):
    def test_evaluation_disjoint(self):
        tr=json.loads((ROOT/"evaluation/train.json").read_text())
        va=json.loads((ROOT/"evaluation/validation.json").read_text())
        te=json.loads((ROOT/"evaluation/test.json").read_text())
        self.assertFalse({x["document"] for x in tr}&{x["document"] for x in va})
        self.assertFalse(({x["document"] for x in tr}|{x["document"] for x in va})&{d for x in te if x["category"]=="held_out_service" for d in x["documents"]})
        self.assertEqual(len(te),139)
        chunks=read_corpus(ROOT/"evaluation/corpus.json")
        self.assertFalse(any(c.version==1 and c.key.startswith("service-") for c,_ in chunks))
    def test_masked_assistant_tokens(self):
        class Tok:
            def apply_chat_template(self,messages,tokenize,add_generation_prompt):
                return [1,2,3] if add_generation_prompt else [1,2,3,4,5]
        row=json.loads((ROOT/"evaluation/train.json").read_text())[0]
        result=masked_tokens(Tok(),row,100)
        self.assertEqual(result["labels"],[-100,-100,-100,4,5])
    def test_stream_benchmark_usage(self):
        import httpx
        from scripts.benchmark_vllm import measure
        chunks=[{"choices":[{"delta":{"content":"one"}}]},{"choices":[{"delta":{"content":" two"}}]},{"choices":[],"usage":{"prompt_tokens":7,"completion_tokens":2}}]
        body="".join("data: "+json.dumps(c)+"\n\n" for c in chunks)+"data: [DONE]\n\n"
        with httpx.Client(base_url="http://test/v1",transport=httpx.MockTransport(lambda r:httpx.Response(200,text=body))) as h:
            r=measure(h,"model","question",8)
        self.assertTrue(r["success"]);self.assertEqual(r["completion_tokens"],2);self.assertIsNotNone(r["tpot_s"])
    def test_ablation_metrics(self):
        from evaluation.retrieval_ablation import metrics
        from ragscale.chunking import Chunk
        chunks=[(1.,Chunk("a","acme","x",1,"t","wrong")),(.5,Chunk("b","acme","r",2,"t","correct"))]
        result=metrics(chunks,{"r"},2,5)
        self.assertEqual(result["recall"],1);self.assertEqual(result["mrr"],.5)
    def test_markdown_ingest(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp,"test.md");p.write_text("# Runbook\nRestart safely.")
            self.assertIn("Restart safely",parse(p))
    @unittest.skipUnless(importlib.util.find_spec("docx"),"requires document parser extra")
    def test_docx_table(self):
        from docx import Document
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp,"doc.docx");d=Document();d.add_heading("Expense",level=1)
            t=d.add_table(rows=2,cols=2);t.cell(0,0).text="Type";t.cell(0,1).text="Limit";t.cell(1,0).text="Meals";t.cell(1,1).text="50 USD";d.save(p)
            parsed=parse(p)
            self.assertIn("| Meals | 50 USD |",parsed);self.assertIn("# Expense",parsed)
    @unittest.skipUnless(importlib.util.find_spec("pypdf"),"requires document parser extra")
    def test_empty_pdf_rejected(self):
        from pypdf import PdfWriter
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp,"empty.pdf");w=PdfWriter();w.add_blank_page(100,100);w.write(p)
            with self.assertRaises(ValueError):parse(p)
