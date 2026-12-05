"""Dense offer retrieval with the A1 fine-tuned e5 (data/models/e5_esco), chosen by the model benchmark
(reports/bench_choices.md, confirmed on the fresh test, reports/bench_fresh.md).

Offers are cut into the same chunks as the Qdrant index (sections.chunk_offer); an offer scores its best
chunk. Chunk vectors are computed once per corpus and cached next to it (<corpus>.e5_esco.npy).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from .schema import JobOffer
from .sections import chunk_offer


class DenseIndex:
    def __init__(self, offers: list[JobOffer], model_dir: Path, cache: Path | None = None, device: str | None = None):
        from sentence_transformers import SentenceTransformer
        if device is None:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model = SentenceTransformer(str(model_dir), device=device)
        self.chunks = [(c.text, o.offer_id) for o in offers for c in chunk_offer(o)]
        self.owner = np.array([oid for _, oid in self.chunks])
        key = hashlib.sha256("\n".join(f"{oid}\t{t}" for t, oid in self.chunks).encode("utf-8")).hexdigest()[:16]
        path = cache.with_name(f"{cache.stem}.e5_esco.{key}.npy") if cache else None
        if path and path.exists():
            self.vecs = np.load(path)
        else:
            self.vecs = self.model.encode(["passage: " + t for t, _ in self.chunks], normalize_embeddings=True,
                                          batch_size=32, convert_to_numpy=True)
            if path:
                np.save(path, self.vecs)

    def search(self, query: str, k: int = 150, allowed: set[str] | None = None) -> list[tuple[str, float]]:
        q = self.model.encode(["query: " + query], normalize_embeddings=True, convert_to_numpy=True)[0]
        best: dict[str, float] = {}
        for oid, s in zip(self.owner, self.vecs @ q):
            if allowed is None or oid in allowed:
                if s > best.get(oid, -2.0):
                    best[oid] = float(s)
        return sorted(best.items(), key=lambda x: -x[1])[:k]


def rrf(*lists: list[tuple[str, float]], k: int = 60) -> list[tuple[str, float]]:
    """Reciprocal rank fusion (k = 60)."""
    s: dict[str, float] = {}
    for lst in lists:
        for r, (oid, _) in enumerate(lst):
            s[oid] = s.get(oid, 0.0) + 1 / (k + r + 1)
    return sorted(s.items(), key=lambda x: -x[1])
