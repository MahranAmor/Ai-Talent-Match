"""A6 rewrite (spec 7.5): propose a reformulation for each offer sentence with an agentic term.

Two phases, because the 6 GB GPU holds either the LLM or the NLI model, not both:
  propose(): the LLM rewrites every flagged sentence once;
  check():   each proposal is accepted only if it removes agentic terms without adding any, keeps every
             ESCO skill of the sentence, and the original entails the proposal (NLI): nothing is added.
             The reverse direction is recorded only: dropping an agentic claim weakens a sentence by design.
             A proposal in the other language than the original is rejected (NLI is multilingual).
A rejected proposal leaves the original sentence in place, marked for the recruiter (spec 1.3: the
recruiter decides; A6 never publishes).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from candidature.generate import LANG, chat
from candidature.passages import split_sentences

from .lexicon import Hit, Lexicon, scores, words

PROMPT = Path(__file__).resolve().parents[2] / "prompts" / "a6" / "rewrite.txt"
BULLET = re.compile(r"^\s*(?:[-•*–·▪]|\d+[.)])\s+")
SCHEMA = {"type": "object", "properties": {"texte": {"type": "string"}}, "required": ["texte"]}


def segments(text: str) -> list[list[str]]:
    """The offer as lines of sentences; empty lines kept so the layout can be rebuilt."""
    return [split_sentences(line) for line in text.splitlines()]


def join(segs: list[list[str]]) -> str:
    return "\n".join(" ".join(s) for s in segs)


def agentic(lx: Lexicon, s: str, lang: str) -> list[Hit]:
    return [h for h in lx.hits(s, lang) if h.term.register == "agentique"]


def terms_block(hits: list[Hit]) -> str:
    out = []
    for h in hits:
        r = f" (piste : {h.term.replacement})" if h.term.replacement else ""
        out.append(f"- « {h.text} »{r}")
    return "\n".join(dict.fromkeys(out))


def same_language(a: str, b: str) -> bool:
    """False when the proposal is in the other language (the model sometimes translates). Sentences
    with fewer than 2 function words, such as headings and skill lists, are not judged."""
    from profileur.language import _EN, _FR, _WORD

    def counts(s):
        ws = _WORD.findall(s.lower())
        return sum(w in _FR for w in ws), sum(w in _EN for w in ws)
    (fa, ea), (fb, eb) = counts(a), counts(b)
    if fa + ea < 2 or fb + eb < 2:
        return True
    return (fa > ea) == (fb > eb)


RETRY = ("\n\n<essai_refuse>\n{proposal}\n</essai_refuse>\n"
         "Cet essai garde des termes du même registre : {kept}. Réécris la phrase d'origine sans aucun de ces "
         "termes ni de leurs synonymes ; suis la piste donnée dans <termes> quand il y en a une.")


def _ask(q: str, seed: int) -> str:
    try:
        return " ".join(json.loads(chat(q, schema=SCHEMA, seed=seed))["texte"].split())
    except Exception:
        return ""


def propose(text: str, lang: str, lx: Lexicon, seed: int = 42) -> dict:
    """One proposal per flagged sentence. A proposal that still holds an agentic term (often a synonym of
    the same register, « autonome » → « indépendante ») gets one retry that names those terms; the
    lexicon check needs no GPU, so this stays in the LLM phase (Adam's review, point 3, 2026-12-08)."""
    segs = segments(text)
    items = []
    tmpl = PROMPT.read_text(encoding="utf-8")
    for i, line in enumerate(segs):
        for j, s in enumerate(line):
            hs = agentic(lx, s, lang)
            if not hs:
                continue
            q = tmpl.format(sentence=s, terms=terms_block(hs), lang_name=LANG.get(lang, "français"))
            new = _ask(q, seed)
            first = None
            kept = agentic(lx, new, lang) if new else []
            if kept:
                retry = _ask(q + RETRY.format(proposal=new, kept=", ".join(f"« {h.text} »" for h in kept)), seed + 1)
                if retry and len(agentic(lx, retry, lang)) < len(kept):
                    first, new = new, retry
            items.append({"line": i, "pos": j, "original": s, "proposal": new, "first_proposal": first,
                          "terms": [h.text for h in hs]})
    return {"segments": segs, "items": items}


def coded_skill_keys(skills, lx: Lexicon, s: str, lang: str) -> set[str]:
    """Keys of the ESCO skills whose words overlap an agentic term of the sentence (« travailler de manière
    autonome »): replacing the term necessarily drops them, so they do not count as a lost skill."""
    from types import SimpleNamespace

    from profileur.entities import _key
    hs = agentic(lx, s, lang)
    out = set()
    for e in skills.find(SimpleNamespace(text=s, lines=[SimpleNamespace(start=0)])):
        if any(e.start < h.end and h.start < e.end for h in hs):
            out |= {_key(e.value["label"]), _key(e.text)}
    return out


def check(rec: dict, lang: str, lx: Lexicon, skills, nli, threshold: float = 0.5) -> dict:
    """Fill accept/reasons on each item and build the rewritten text from the accepted ones."""
    from offres.features import offer_skill_keys
    pairs = []
    for it in rec["items"]:
        m = BULLET.match(it["original"])
        if it["proposal"] and m and not BULLET.match(it["proposal"]):
            it["proposal"] = m.group() + it["proposal"]          # the model drops list markers
        if it["proposal"]:
            pairs += [(it["original"], it["proposal"]), (it["proposal"], it["original"])]
    probs = nli.probs(pairs) if pairs else []
    k = 0
    segs = [list(line) for line in rec["segments"]]
    for it in rec["items"]:
        reasons = []
        if not it["proposal"]:
            reasons.append("empty")
            it["p_fwd"] = it["p_back"] = None
        else:
            it["p_fwd"], it["p_back"] = round(probs[k][0], 4), round(probs[k + 1][0], 4)
            k += 2
            before = len(agentic(lx, it["original"], lang))
            after = agentic(lx, it["proposal"], lang)
            it["terms_after"] = [h.text for h in after]
            if len(after) >= before:
                reasons.append("agentic term kept")
            missing = (offer_skill_keys(skills, it["original"]) - offer_skill_keys(skills, it["proposal"])
                       - coded_skill_keys(skills, lx, it["original"], lang))
            if missing:
                reasons.append("skill lost: " + ", ".join(sorted(missing)))
            if it["p_fwd"] < threshold:
                reasons.append("meaning changed")
            if not same_language(it["original"], it["proposal"]):
                reasons.append("language changed")
        it["accepted"] = not reasons
        it["reasons"] = reasons
        if it["accepted"]:
            segs[it["line"]][it["pos"]] = it["proposal"]
    rec["rewritten"] = join(segs)
    return rec


def summary(original: str, rewritten: str, lang: str, lx: Lexicon) -> dict:
    a = scores(lx.hits(original, lang), words(original))
    b = scores(lx.hits(rewritten, lang), words(rewritten))
    return {"before": a, "after": b, "words_before": words(original), "words_after": words(rewritten)}
