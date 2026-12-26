"""Merge a trained PEFT adapter into a Hugging Face model directory for vLLM."""
import argparse
from pathlib import Path
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--adapter",default="artifacts/selector-lora")
    p.add_argument("--output",default="artifacts/selector-merged")
    a=p.parse_args()
    if Path(a.output).exists():raise SystemExit("output exists; use new directory")
    import torch
    from peft import AutoPeftModelForCausalLM
    from transformers import AutoTokenizer
    model=AutoPeftModelForCausalLM.from_pretrained(a.adapter,torch_dtype=torch.float32,trust_remote_code=False,device_map="cpu")
    model.merge_and_unload().save_pretrained(a.output,safe_serialization=True)
    AutoTokenizer.from_pretrained(a.adapter,trust_remote_code=False).save_pretrained(a.output)
if __name__=="__main__":main()
