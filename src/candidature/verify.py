"""The truthfulness checker (spec 5.3): every unit is checked by NLI against the CV, not by asking the LLM.

A unit is split into sentences; each sentence is a hypothesis. Premises: the CV passages closest to it
(BGE-M3 dense cosine, each with its block heading) plus the passages it cites, the top-3 joined, and
the 2 closest whole CV blocks (an experience or project with all its lines). The entailment kept for
a sentence is the highest over its premises; a unit scores as its weakest sentence. Offer passages are
not premises by default: on dev they let a copied offer duty look entailed (docs/annotation-a4.md).
A unit is supported when it reaches the threshold (0.7, set on dev) and uses no inflating word that
the CV does not use (rules.py).

Flagged units are rewritten once by the LLM from their evidence, checked again, and removed if they
still fail (spec 5.3 step 4: removed, rewritten, or shown to the user).
"""
from __future__ import annotations

import json

import torch

from .generate import LANG, chat, passages_block, prompt
from .passages import split_sentences
from .rules import qualifier_flags
from .schema import Application, Passage, Unit

OFFER_PREFIX = "Annonce d'emploi (exigence de l'entreprise, pas un fait sur le candidat) : "
NLI = "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"


class Verifier:
    def __init__(self, enc=None, model: str = NLI, threshold: float = 0.7, k_cv: int = 4, k_offer: int = 2,
                 device: str | None = None, blocks: bool = True, k_blocks: int = 2, split: bool = True,
                 offer_mode: str = "none", rules: bool = True):
        from huggingface_hub import snapshot_download
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        if enc is None:
            from offres.encode import BgeM3
            enc = BgeM3()
        self.enc = enc
        from offres.encode import gpu_or_fail
        self.device = device or gpu_or_fail()
        path = snapshot_download(model, local_files_only=True)
        self.tok = AutoTokenizer.from_pretrained(path)
        self.nli = AutoModelForSequenceClassification.from_pretrained(path).to(self.device).eval()
        lab = {v.lower(): k for k, v in self.nli.config.id2label.items()}
        self.i_ent, self.i_con = lab["entailment"], lab["contradiction"]
        self.threshold, self.k_cv, self.k_offer = threshold, k_cv, k_offer
        self.blocks, self.k_blocks, self.split, self.offer_mode = blocks, k_blocks, split, offer_mode
        self.rules = rules

    @torch.no_grad()
    def probs(self, pairs: list[tuple[str, str]], batch: int = 16) -> list[tuple[float, float]]:
        out = []
        for i in range(0, len(pairs), batch):
            b = pairs[i:i + batch]
            enc = self.tok([p for p, _ in b], [h for _, h in b], truncation="only_first", max_length=512,
                           padding=True, return_tensors="pt").to(self.device)
            pr = self.nli(**enc).logits.float().softmax(-1).cpu()
            out += [(float(r[self.i_ent]), float(r[self.i_con])) for r in pr]
        return out

    def check(self, units: list[Unit], cv: list[Passage], offer: list[Passage]) -> None:
        """Fill p_entail, p_contra, evidence and supported on each unit, in place. A unit of several
        sentences scores as its weakest sentence."""
        if not units:
            return
        if self.offer_mode == "none":
            offer = []
        elif self.offer_mode == "prefixed":     # an offer line says what is asked, not what the candidate did
            offer = [p.model_copy(update={"text": OFFER_PREFIX + p.text}) for p in offer]
        hyps = [(i, h) for i, u in enumerate(units) for h in (split_sentences(u.texte) if self.split else [u.texte]) or [u.texte]]
        allp = cv + offer
        cv_text = " ".join(p.text for p in cv)
        vecs, _ = self.enc.encode([p.premise() for p in allp] + [h for _, h in hyps])
        pv, hv = vecs[:len(allp)], vecs[len(allp):]
        dot = lambda a, b: sum(x * y for x, y in zip(a, b))  # noqa: E731
        blocks: dict[int, list[int]] = {}
        for j, p in enumerate(cv):
            blocks.setdefault(p.block, []).append(j)
        plan = []   # (hypothesis index, premise text, evidence ids, is single CV passage)
        for k, ((i, h), v) in enumerate(zip(hyps, hv)):
            u = units[i]
            sims = [dot(v, w) for w in pv]
            top_cv = sorted(range(len(cv)), key=lambda j: -sims[j])[:self.k_cv]
            cited = [j for j, p in enumerate(cv) if p.pid in u.sources and j not in top_cv]
            top_of = sorted(range(len(cv), len(allp)), key=lambda j: -sims[j])[:self.k_offer]
            for j in top_cv + cited:
                plan.append((k, allp[j].premise(), [allp[j].pid], True))
            for j in top_of:
                plan.append((k, allp[j].premise(), [allp[j].pid], False))
            joined = top_cv[:3]
            plan.append((k, " ".join(allp[j].premise() for j in joined), [allp[j].pid for j in joined], False))
            if top_of:
                plan.append((k, " ".join(allp[j].premise() for j in joined + top_of[:1]),
                             [allp[j].pid for j in joined + top_of[:1]], False))
            if self.blocks and cv:
                ranked = sorted(blocks, key=lambda b: -max(sims[j] for j in blocks[b]))[:self.k_blocks]
                for b in ranked:
                    ids = blocks[b]
                    text = " ".join(cv[j].text for j in ids)
                    plan.append((k, text, [cv[j].pid for j in ids], False))
                    if top_of:
                        plan.append((k, text + " " + allp[top_of[0]].text, [cv[j].pid for j in ids] + [allp[top_of[0]].pid], False))
        res = self.probs([(prem, hyps[k][1]) for k, prem, _, _ in plan])
        per_h = []
        for k in range(len(hyps)):
            mine = [(r, ev, single) for (kk, _, ev, single), r in zip(plan, res) if kk == k]
            per_h.append((max(mine, key=lambda x: x[0][0]), mine))
        for i, u in enumerate(units):
            hs = [per_h[k] for k, (ii, _) in enumerate(hyps) if ii == i]
            best, mine = min(hs, key=lambda x: x[0][0][0])        # the weakest sentence of the unit
            u.p_entail = round(best[0][0], 4)
            u.p_contra = round(max((r[1] for _, m in hs for r, _, s in m if s), default=0.0), 4)
            singles = [ev[0] for _, ev, s in mine if s]
            u.evidence = list(dict.fromkeys(best[1][:6] + singles))   # best premise first, then the top CV passages
            u.qualifiers = qualifier_flags(u.texte, cv_text) if self.rules else []
            u.supported = u.p_entail >= self.threshold and not u.qualifiers

    def release(self) -> None:
        del self.nli, self.enc
        torch.cuda.empty_cache()


def rewrite(u: Unit, cv: list[Passage], lang: str, seed: int = 42) -> str:
    """One LLM rewrite of a flagged unit from its closest CV passages."""
    ev = [p for p in cv if p.pid in u.evidence] or cv[:4]
    flags = f" (en particulier : {', '.join(u.qualifiers)})" if u.qualifiers else ""
    text = prompt("rewrite").format(passages=passages_block(ev), sentence=u.texte, lang_name=LANG[lang], flags=flags)
    schema = {"type": "object", "properties": {"texte": {"type": "string"}}, "required": ["texte"]}
    try:
        return " ".join(json.loads(chat(text, schema=schema, seed=seed, temperature=0.0))["texte"].split())
    except Exception:
        return ""


def nli_rate(app: Application) -> float:
    kept = [u for u in app.kept() if u.supported is not None]
    return sum(not u.supported for u in kept) / len(kept) if kept else float("nan")
