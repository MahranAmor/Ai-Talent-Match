"""Stage 4: link skill mentions to ESCO concepts (spec, section 6).

1. Exact match: a mention whose normalized text is an ESCO label (English or French, preferred
   or alternative) is linked directly. When several concepts share the label, a preferred label
   beats an English alternative label, which beats a French alternative label (ESCO's French
   alternative labels hold loose English product names: "Microsoft SQL Server" is a French
   alternative label of "database management systems" but an English one of "SQL Server"). A
   remaining tie goes to the concept whose preferred label is semantically closest to the mention.
   (French-only acronyms are kept: about half are English ones ESCO stores as French labels, such
   as GIT, CSS, XML and UML.)
2. Dense retrieval: every ESCO label is embedded once with multilingual-e5-base; a mention is
   embedded as a query and compared with all labels. A concept scores as its best label (each
   alternative label is its own point, spec 6.1). The 50 best concepts are kept.
3. "Not in ESCO" (NIL): below a similarity threshold, calibrated on held-out data, the mention keeps
   its own name with hors_taxonomie = True instead of being forced onto a wrong concept (spec 6.3).
Before all of this, resources/a1/esco_overrides.json is applied: a reviewed list of mentions ESCO does not
hold (LLMs, LSTM, Transformers…; left NIL) and of aliases ("autonomie" = "work independently").
4. Optional reranking (off by default: about 2 minutes per CV on a CPU): a cross-encoder
   (bge-reranker-v2-m3) reads the mention with each of the 20 best concepts' label (or, with
   rerank_text="desc", the label and the first sentence of its description); the final score is alpha * reranker + (1 - alpha) * similarity,
   and the NIL threshold applies to it. Measured in reports/stage4_rerank.md.

Embeddings are cached in data/models/esco_index_<model>/, keyed by a hash of the label list.
The encoder in use is the one named in data/models/esco_link.json: "e5_esco", multilingual-e5-base
fine-tuned on ESCO name pairs only (scripts/prepare_e5_esco.py, scripts/kaggle_train_e5_esco.py).
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np
from pydantic import BaseModel

from profileur.entities import _key

STAGE_VERSION = "stage4-0.4.0"
OVERRIDES = Path(__file__).resolve().parents[2] / "resources" / "a1" / "esco_overrides.json"
DEFAULT_MODEL = "intfloat/multilingual-e5-base"

# Kind of label, best first: preferred (English or French), English alternative, French alternative
PREFERRED, ALT_EN, ALT_FR = 0, 1, 2


class Candidate(BaseModel):
    uri: str
    label: str
    score: float


class LinkResult(BaseModel):
    mention: str
    esco_uri: str | None
    esco_label: str | None
    score: float | None
    method: str  # "exact", "dense", "rerank" or "nil"
    hors_taxonomie: bool
    candidates: list[Candidate] = []  # the best concepts, for review


def resolve_model(name: str, models_dir: str | Path) -> str:
    """A model name from esco_link.json: a folder of data/models (the fine-tuned "e5_esco") or a
    Hugging Face name."""
    local = Path(models_dir) / name
    return local.as_posix() if local.exists() else name


class EscoLinker:
    def __init__(self, esco_path: str | Path, cache_root: str | Path, model_name: str = DEFAULT_MODEL,
                 threshold: float | None = None, device: str | None = None, reranker: str | None = None,
                 rerank_alpha: float = 0.3, rerank_k: int = 20, rerank_text: str = "label",
                 overrides: str | Path | None = OVERRIDES):
        rows = [json.loads(l) for l in Path(esco_path).read_text(encoding="utf-8").splitlines() if l.strip()]
        self.concepts = [(r["uri"], r["label_en"]) for r in rows]
        # What the reranker reads for a concept: its label and the first sentence of its description
        self.rerank_texts = [r["label_en"] for r in rows] if rerank_text == "label" else [f"{r['label_en']}: {re.split(r'(?<=[.])\s', r['desc_en'], maxsplit=1)[0][:200]}"
                             if r.get("desc_en") else r["label_en"] for r in rows]
        self.reranker_name, self.rerank_alpha, self.rerank_k = reranker, rerank_alpha, rerank_k
        self._reranker = None
        forms, owner = [], []
        self.preferred_form: list[int] = []  # index of each concept's English preferred label
        owners: dict[str, dict[int, int]] = {}  # label key -> {concept: best kind of label}
        for i, r in enumerate(rows):
            labels = ([(r["label_en"], PREFERRED), (r.get("label_fr"), PREFERRED)]
                      + [(l, ALT_EN) for l in r.get("alt_en", [])] + [(l, ALT_FR) for l in r.get("alt_fr", [])])
            seen = set()
            self.preferred_form.append(len(forms))
            for label, kind in labels:
                if not label:
                    continue
                for variant in (label, re.sub(r"\s*\(.*?\)\s*", " ", label).strip()):
                    if not variant or variant in seen:  # each label once per concept, with its best kind
                        continue
                    seen.add(variant)
                    forms.append(variant)
                    owner.append(i)
                    by_concept = owners.setdefault(_key(variant), {})
                    by_concept[i] = min(kind, by_concept.get(i, kind))
        self.forms, self.owner = forms, np.array(owner)
        self.owners = {key: sorted(c.items(), key=lambda x: (x[1], x[0])) for key, c in owners.items()}
        # Label key -> one concept, best kind first (for looking up gold names, which are preferred labels)
        self.exact = {key: c[0][0] for key, c in self.owners.items()}
        self.nil, self.alias = set(), {}
        if overrides and Path(overrides).exists():
            ov = json.loads(Path(overrides).read_text(encoding="utf-8"))
            index = {r["uri"]: i for i, r in enumerate(rows)}
            self.nil = {_key(t) for t in ov.get("nil", [])}
            self.alias = {_key(m): index[u] for m, u in ov.get("alias", {}).items() if u in index}
        self.model_name, self.threshold, self.device = model_name, threshold, device
        self._model = None
        digest = hashlib.sha1("\n".join(forms).encode("utf-8")).hexdigest()[:12]
        self.cache = Path(cache_root) / f"esco_index_{Path(model_name).name}" / f"{digest}.npy"
        self.embeddings = np.load(self.cache) if self.cache.exists() else None

    # ------------------------------------------------------------------ embeddings

    def _encoder(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self.model_name, device=self.device)
        return self._model

    def _encode(self, texts: list[str], query: bool, batch: int = 128, progress: bool = False) -> np.ndarray:
        prefix = "query: " if query else "passage: "  # e5 is trained with these prefixes
        return np.asarray(self._encoder().encode([prefix + t for t in texts], batch_size=batch,
                                                 normalize_embeddings=True, show_progress_bar=progress),
                          dtype=np.float32)

    def build_index(self) -> None:
        """Embed every ESCO label once (slow on a CPU: tens of minutes) and cache the result."""
        if self.embeddings is None:
            self.embeddings = self._encode(self.forms, query=False, progress=True)
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            np.save(self.cache, self.embeddings)

    def rerank(self, mentions: list[str], cands: list[list[tuple[int, float]]]) -> list[list[tuple[int, float]]]:
        """The k best concepts of each mention, rescored: alpha * cross-encoder + (1 - alpha) * similarity."""
        if self._reranker is None:
            from sentence_transformers import CrossEncoder
            self._reranker = CrossEncoder(self.reranker_name, max_length=128, device=self.device)
        pairs = [(m, self.rerank_texts[j]) for m, c in zip(mentions, cands) for j, _ in c[:self.rerank_k]]
        scores = iter(self._reranker.predict(pairs, batch_size=32)) if pairs else iter(())
        a = self.rerank_alpha
        out = []
        for c in cands:
            top = sorted(((j, a * float(next(scores)) + (1 - a) * s) for j, s in c[:self.rerank_k]), key=lambda x: -x[1])
            out.append(top)
        return out

    # ------------------------------------------------------------------ linking

    def exact_match(self, mention: str) -> int | None:
        """The concept a mention names exactly, or None (see the module docstring for shared labels)."""
        found = self.owners.get(_key(mention), [])
        if not found:
            return None
        best = [c for c, kind in found if kind == found[0][1]]
        if len(best) == 1 or self.embeddings is None:
            return best[0]
        q = self._encode([mention], query=True)[0]
        return max(best, key=lambda c: float(q @ self.embeddings[self.preferred_form[c]]))

    def candidates(self, mentions: list[str], k: int = 50) -> list[list[tuple[int, float]]]:
        """The k best concepts per mention, as (concept index, cosine similarity of its best label)."""
        if self.embeddings is None:
            raise RuntimeError("ESCO index not built: run scripts/build_esco_index.py")
        out = []
        n = len(self.concepts)
        k = min(k, n)
        q = self._encode(mentions, query=True)
        for start in range(0, len(mentions), 256):
            sims = q[start:start + 256] @ self.embeddings.T
            for row in sims:
                best = np.full(n, -1.0, dtype=np.float32)
                np.maximum.at(best, self.owner, row)
                top = np.argpartition(-best, k - 1)[:k] if k < n else np.arange(n)
                top = top[np.argsort(-best[top])]
                out.append([(int(i), float(best[i])) for i in top])
        return out

    def link(self, mentions: list[str], k: int = 50) -> list[LinkResult]:
        results: list[LinkResult | None] = [None] * len(mentions)
        dense = []
        for i, m in enumerate(mentions):
            if _key(m) in self.nil:
                results[i] = LinkResult(mention=m, esco_uri=None, esco_label=None, score=None, method="nil",
                                        hors_taxonomie=True)
                continue
            j = self.alias.get(_key(m))
            if j is None:
                j = self.exact_match(m)
            if j is not None:
                uri, label = self.concepts[j]
                results[i] = LinkResult(mention=m, esco_uri=uri, esco_label=label, score=1.0, method="exact",
                                        hors_taxonomie=False)
            else:
                dense.append(i)
        if dense:
            found = self.candidates([mentions[i] for i in dense], k)
            if self.reranker_name:
                found = self.rerank([mentions[i] for i in dense], found)
            for i, cands in zip(dense, found):
                top = [Candidate(uri=self.concepts[j][0], label=self.concepts[j][1], score=round(s, 4)) for j, s in cands[:5]]
                best_j, best_s = cands[0]
                if self.threshold is not None and best_s < self.threshold:
                    results[i] = LinkResult(mention=mentions[i], esco_uri=None, esco_label=None, score=round(best_s, 4),
                                            method="nil", hors_taxonomie=True, candidates=top)
                else:
                    results[i] = LinkResult(mention=mentions[i], esco_uri=self.concepts[best_j][0],
                                            esco_label=self.concepts[best_j][1], score=round(best_s, 4),
                                            method="rerank" if self.reranker_name else "dense",
                                            hors_taxonomie=False, candidates=top)
        return results
