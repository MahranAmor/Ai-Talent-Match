"""Kaggle GPU job: fine-tune multilingual-e5-base on ESCO name pairs, then encode the ESCO label lists.

Input (private Kaggle dataset, from scripts/prepare_e5_esco.py): pairs.jsonl, forms_skills.json,
forms_occupations.json. Loss: in-batch negatives (MultipleNegativesRankingLoss) with one pair per
concept in each batch, so two names of one concept are never pushed apart. Output in
/kaggle/working: e5_esco/ (the model) and index_skills.npy, index_occupations.npy (float16,
e5 "passage: " prefix, normalised), in the order of the label lists.
"""
import glob
import json
import os
import random
import subprocess
import sys

os.environ["WANDB_DISABLED"] = "true"  # Kaggle preinstalls wandb, which asks for a login
os.environ["WANDB_MODE"] = "disabled"
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "sentence-transformers==4.1.0"], check=True)
import numpy as np  # noqa: E402
import torch  # noqa: E402
from sentence_transformers import InputExample, SentenceTransformer, losses  # noqa: E402
from torch.utils.data import DataLoader  # noqa: E402

BATCH, EPOCHS, LR = 128, 1, 2e-5
src = os.path.dirname(glob.glob("/kaggle/input/**/pairs.jsonl", recursive=True)[0])
out = "/kaggle/working"
print("GPU:", torch.cuda.get_device_name(0) if torch.cuda.is_available() else None, "data:", src, flush=True)

pairs = [json.loads(l) for l in open(f"{src}/pairs.jsonl", encoding="utf-8")]
random.Random(7).shuffle(pairs)
batches, open_batches = [], []
for p in pairs:  # greedy: put each pair in the first open batch without its concept
    for b in open_batches:
        if p["concept"] not in b["c"]:
            b["p"].append(p); b["c"].add(p["concept"])
            if len(b["p"]) == BATCH:
                batches.append(b["p"]); open_batches.remove(b)
            break
    else:
        open_batches.append({"p": [p], "c": {p["concept"]}})
        if len(open_batches) > 64:  # keep the search short; leftovers are dropped
            open_batches.pop(0)
random.Random(8).shuffle(batches)
ordered = [x for b in batches for x in b]
print(len(pairs), "pairs ->", len(batches), "batches of", BATCH, flush=True)

model = SentenceTransformer("intfloat/multilingual-e5-base", device="cuda")
data = [InputExample(texts=["query: " + p["query"], "passage: " + p["passage"]]) for p in ordered]
loader = DataLoader(data, batch_size=BATCH, shuffle=False)  # order keeps the one-pair-per-concept batches
loss = losses.MultipleNegativesRankingLoss(model)
model.fit(train_objectives=[(loader, loss)], epochs=EPOCHS, warmup_steps=int(0.1 * len(loader)),
          optimizer_params={"lr": LR}, use_amp=True, show_progress_bar=False)
model.save(f"{out}/e5_esco")

for kind in ("skills", "occupations"):
    forms = json.load(open(f"{src}/forms_{kind}.json", encoding="utf-8"))
    emb = model.encode(["passage: " + f for f in forms], batch_size=512, normalize_embeddings=True,
                       show_progress_bar=False, convert_to_numpy=True)
    np.save(f"{out}/index_{kind}.npy", emb.astype(np.float16))
    print(kind, emb.shape, flush=True)
print("done")
