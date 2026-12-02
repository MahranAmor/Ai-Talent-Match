"""Kaggle GPU job: stage 3 level 3 NER runs (mDeBERTa-v3), from scripts/prepare_ner_kaggle.py data.

Same settings as scripts/train_ner.py (4 epochs, lr 5e-5, batch 8, frozen word embeddings, best
epoch by dev loss). Precision: fp16 (a T4 has no bf16). Runs: format augmentation alone and with
the invented project/event lines, seeds 42, 43, 44. Each best model is saved in float16 to
/kaggle/working/<run>/ with its learning curve.
"""
import glob
import json
import os
import subprocess
import sys
import time

os.environ["WANDB_DISABLED"] = "true"
os.environ["WANDB_MODE"] = "disabled"
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "transformers==4.57.6", "sentencepiece", "protobuf"],
               check=True)  # the version used locally (Kaggle ships 5.x)
import torch  # noqa: E402
from transformers import (AutoModelForTokenClassification, AutoTokenizer, DataCollatorForTokenClassification,  # noqa: E402
                          Trainer, TrainingArguments, set_seed)

TYPES = ["SKILL", "JOB_TITLE", "ORGANIZATION", "SCHOOL", "DEGREE"]
TAGS = ["O"] + [f"{p}-{t}" for t in TYPES for p in ("B", "I")]
MAX_TOKENS = 384
MODEL = "microsoft/mdeberta-v3-base"
src = os.path.dirname(glob.glob("/kaggle/input/**/base.jsonl", recursive=True)[0])
OUT = "/kaggle/working"
RUNS = [(f"{kind}_s{seed}", kind, seed) for kind in ("aug", "augneg") for seed in (42, 43, 44)]


def token_tags(offsets, text, spans):  # as profileur.ner.token_tags
    tags = []
    for s, e in offsets:
        if s == e:
            tags.append(-100)
            continue
        while s < e and text[s].isspace():
            s += 1
        tag = "O"
        for a, b, typ in spans:
            if a <= s < b:
                tag = ("B-" if s == a else "I-") + typ
                break
        tags.append(TAGS.index(tag))
    return tags


def load(name):
    return [json.loads(l) for l in open(f"{src}/{name}", encoding="utf-8")]


def encode(tokenizer, rows):
    out = []
    for r in rows:
        enc = tokenizer(r["text"], return_offsets_mapping=True, truncation=True, max_length=MAX_TOKENS)
        enc["labels"] = token_tags(enc.pop("offset_mapping"), r["text"], r["spans"])
        out.append(dict(enc))
    return out


print("GPU:", torch.cuda.get_device_name(0), flush=True)
tokenizer = AutoTokenizer.from_pretrained(MODEL)
base, dev = encode(tokenizer, load("base.jsonl")), encode(tokenizer, load("dev.jsonl"))
for name, kind, seed in RUNS:
    t0 = time.time()
    set_seed(seed)
    train = base + encode(tokenizer, load(f"{kind}_s{seed}.jsonl"))
    model = AutoModelForTokenClassification.from_pretrained(
        MODEL, num_labels=len(TAGS), id2label=dict(enumerate(TAGS)), label2id={t: i for i, t in enumerate(TAGS)})
    for pname, param in model.named_parameters():
        if "word_embeddings" in pname:
            param.requires_grad = False
    args = TrainingArguments(
        output_dir=f"/tmp/runs_{name}", per_device_train_batch_size=8, per_device_eval_batch_size=16,
        learning_rate=5e-5, num_train_epochs=4, weight_decay=0.01, warmup_ratio=0.1, eval_strategy="epoch",
        save_strategy="epoch", load_best_model_at_end=True, metric_for_best_model="eval_loss", save_total_limit=1,
        logging_steps=50, report_to=[], seed=seed, fp16=True, dataloader_num_workers=2)
    trainer = Trainer(model=model, args=args, train_dataset=train, eval_dataset=dev,
                      data_collator=DataCollatorForTokenClassification(tokenizer))
    trainer.train()
    history = [e for e in trainer.state.log_history if "loss" in e or "eval_loss" in e]
    best = min((e["eval_loss"], e["epoch"]) for e in history if "eval_loss" in e)
    trainer.model.half().save_pretrained(f"{OUT}/{name}", safe_serialization=True)
    tokenizer.save_pretrained(f"{OUT}/{name}")
    json.dump(history, open(f"{OUT}/{name}/learning_curve.json", "w"), indent=1)
    print(f"{name}: {len(train)} windows, best dev loss {best[0]:.4f} at epoch {best[1]:.0f}, "
          f"{(time.time() - t0) / 60:.1f} min", flush=True)
    del trainer, model
    torch.cuda.empty_cache()
print("done")
