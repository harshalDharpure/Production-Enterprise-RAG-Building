"""Domain adaptation of a sentence embedding model with hard negatives."""
import argparse,json
from pathlib import Path
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",default="BAAI/bge-small-en-v1.5")
    p.add_argument("--train",default="evaluation/train.json")
    p.add_argument("--validation",default="evaluation/validation.json")
    p.add_argument("--output",default="artifacts/embedding")
    p.add_argument("--epochs",type=float,default=2)
    a=p.parse_args()
    from datasets import Dataset
    from sentence_transformers import SentenceTransformer,SentenceTransformerTrainer,SentenceTransformerTrainingArguments,losses
    from sentence_transformers.training_args import BatchSamplers
    model=SentenceTransformer(a.model,trust_remote_code=False)
    train=json.loads(Path(a.train).read_text());valid=json.loads(Path(a.validation).read_text())
    assert not {x["document"] for x in train}&{x["document"] for x in valid},"split leakage"
    def rows(data):
        return Dataset.from_list([{"anchor":"Represent this sentence for searching relevant passages: "+r["query"],"positive":r["positive"],"negative":r["negative"]} for r in data if r["positive"]])
    trainer=SentenceTransformerTrainer(model=model,args=SentenceTransformerTrainingArguments(output_dir=a.output,num_train_epochs=a.epochs,per_device_train_batch_size=16,per_device_eval_batch_size=16,learning_rate=2e-5,batch_sampler=BatchSamplers.NO_DUPLICATES,eval_strategy="epoch",save_strategy="epoch",save_total_limit=2,report_to=[],seed=42),train_dataset=rows(train),eval_dataset=rows(valid),loss=losses.MultipleNegativesRankingLoss(model))
    trainer.train();metrics=trainer.evaluate();model.save_pretrained(a.output)
    Path(a.output,"validation_metrics.json").write_text(json.dumps(metrics,indent=2))
if __name__=="__main__":main()
