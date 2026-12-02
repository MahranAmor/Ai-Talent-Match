"""Fine-tune mDeBERTa-v3 for stage 3 level 3 on the automatically labelled synthetic CVs.

Train: T00 train profiles + varied templates T01-T04 (repeated x3, so the varied styles are not
drowned by the 120 original CVs). Dev: T00 dev profiles + T05, T06, used to pick the best epoch.
Test profiles and templates stay closed. The 192M-parameter word embedding table (250k words, 100
languages) is frozen: training fits a 6 GB GPU and the model keeps its French and English knowledge.
Saves data/models/ner_mdeberta/.

The deployed model: --augment 2 --negatives --seed 44, trained on a Kaggle T4 in fp16
(scripts/prepare_ner_kaggle.py, scripts/kaggle_train_ner.py), chosen among seeds 42-44 by
synthetic dev loss. Comparison of the runs: reports/overfitting.md.
"""
import argparse
import json
import time
from pathlib import Path

from ner_data import examples
from profileur.ner import MAX_TOKENS, TAGS, token_tags, windows

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "models" / "ner_mdeberta"
VARIED_REPEAT = 3


def encode(tokenizer, items):
    """items: (doc, spans) -> one tokenised example per window."""
    out = []
    for doc, spans in items:
        for w_start, w_end in windows(doc):
            text = doc.text[w_start:w_end]
            local = [(a - w_start, b - w_start, t) for a, b, t in spans if a >= w_start and b <= w_end]
            enc = tokenizer(text, return_offsets_mapping=True, truncation=True, max_length=MAX_TOKENS)
            enc["labels"] = token_tags(enc.pop("offset_mapping"), text, local)
            out.append(dict(enc))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="microsoft/mdeberta-v3-base")
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(OUT), help="where to save the model (seed runs use their own folder)")
    ap.add_argument("--augment", type=int, default=0,
                    help="add N rewritten copies of each training profile in real-CV entry formats (ner_augment.py)")
    ap.add_argument("--negatives", action="store_true",
                    help="with --augment: add lines naming invented projects and events, unlabelled (ner_augment.named_lines)")
    ap.add_argument("--allow-cpu", action="store_true",
                    help="train without a GPU (about 45 times slower, and without bf16: not comparable)")
    args = ap.parse_args()
    out = Path(args.out)

    import torch
    if not torch.cuda.is_available() and not args.allow_cpu:
        raise SystemExit("No CUDA GPU visible: stopping instead of silently training on the CPU "
                         "(about 2.5 hours per run, without bf16). Check the GPU, or pass --allow-cpu.")
    from transformers import (AutoModelForTokenClassification, AutoTokenizer, DataCollatorForTokenClassification,
                              Trainer, TrainingArguments, set_seed)
    set_seed(args.seed)
    t0 = time.time()
    train, dev = [], []
    for source, repeat in (("synthetic", 1), ("varied", VARIED_REPEAT)):
        items = [(doc, spans) for _, doc, spans in examples(source, ["train"])]
        train += items * repeat
        dev += [(doc, spans) for _, doc, spans in examples(source, ["dev"])]
    if args.augment:  # training profiles only: dev and test are never rewritten
        from build_skills import training_profiles
        from ner_augment import augmented
        extra = list(augmented(list(training_profiles()), variants=args.augment, seed=args.seed,
                               negatives=args.negatives))
        train += extra
        print(f"augmentation: {len(extra)} rewritten training CVs in real-CV entry formats")
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    train_set, dev_set = encode(tokenizer, train), encode(tokenizer, dev)
    print(f"train {len(train)} CVs -> {len(train_set)} windows | dev {len(dev)} CVs -> {len(dev_set)} windows "
          f"| prepared in {time.time() - t0:.0f}s")

    model = AutoModelForTokenClassification.from_pretrained(
        args.model, num_labels=len(TAGS), id2label=dict(enumerate(TAGS)), label2id={t: i for i, t in enumerate(TAGS)})
    frozen = 0
    for name, param in model.named_parameters():
        if "word_embeddings" in name:
            param.requires_grad = False
            frozen += param.numel()
    total = sum(p.numel() for p in model.parameters())
    print(f"parameters: {total / 1e6:.0f}M, frozen word embeddings: {frozen / 1e6:.0f}M")

    bf16 = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    training = TrainingArguments(
        output_dir=str(out.parent / f"ner_runs_{out.name}"), per_device_train_batch_size=args.batch,
        per_device_eval_batch_size=16, learning_rate=args.lr, num_train_epochs=args.epochs, weight_decay=0.01,
        warmup_ratio=0.1, eval_strategy="epoch", save_strategy="epoch", load_best_model_at_end=True,
        metric_for_best_model="eval_loss", save_total_limit=1, logging_steps=50, report_to=[], seed=args.seed,
        bf16=bf16, dataloader_num_workers=0)
    trainer = Trainer(model=model, args=training, train_dataset=train_set, eval_dataset=dev_set,
                      data_collator=DataCollatorForTokenClassification(tokenizer))
    trainer.train()
    trainer.save_model(str(out))
    tokenizer.save_pretrained(str(out))
    history = [e for e in trainer.state.log_history if "loss" in e or "eval_loss" in e]
    (out / "learning_curve.json").write_text(json.dumps(history, indent=1), encoding="utf-8")
    best = min((e["eval_loss"], e["epoch"]) for e in trainer.state.log_history if "eval_loss" in e)
    print(f"saved {out} (best dev loss {best[0]:.4f} at epoch {best[1]:.0f}, bf16={bf16}) "
          f"in {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
