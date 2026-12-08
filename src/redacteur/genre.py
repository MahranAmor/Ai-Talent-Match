"""Masculine-only forms addressed to the reader in French drafts (« Vous êtes motivé »).

The draft prompt asks for text that addresses every gender, but the model often writes the
masculine form after « vous êtes / vous serez ». This rule adds the inclusive ending (« motivé·e »,
« curieux·se ») to the adjectives that directly follow the verb, and leaves a word alone when the text
already gives the feminine form (« prêt(e) », « prêt·e », « rigoureux et rigoureuse »). Only the
words chained to the verb by « , / et / ou » are touched, so a noun later in the sentence
(« une qualité ») is never changed.
"""
from __future__ import annotations

import re

VERB = re.compile(r"\b(?:vous\s+(?:êtes|serez|seriez|devenez|deviendrez)|êtes-vous)\s+", re.I)
ADVERBS = {"très", "déjà", "particulièrement", "aussi", "également", "vraiment", "naturellement", "pleinement"}
CONNECT = re.compile(r"\s*(?:,(?:\s*(?:et|ou)\b)?|\bet\b|\bou\b)\s*", re.I)
WORD = re.compile(r"[\wÀ-ÿ'-]+")
DONE = re.compile(r"^(?:\((?:e|se|ve|ne|le|ère)\)|·\w+(?:·s)?)", re.I)

# masculine ending -> feminine suffix added after the middle dot
ENDINGS = [("eux", "se"), ("if", "ve"), ("ien", "ne"), ("el", "le"), ("é", "e")]
# other masculine adjectives and participles seen after « vous êtes »
EXTRA = {"prêt": "e", "ouvert": "e", "investi": "e", "convaincu": "e", "reconnu": "e", "doté": "e",
         "intéressé": "e", "attentif": "ve", "persévérant": "e", "bienveillant": "e", "exigeant": "e",
         "méthodique": "", "polyvalent": "e", "patient": "e", "familier": "ère", "fort": "e", "issu": "e"}
NOT_ADJ = {"titulaire", "capable", "responsable", "autonome", "habile", "à", "en", "un", "une", "le", "la",
           "les", "de", "du", "des", "au", "aux", "sur", "dans", "chargé", "chargée"}


def feminine(w: str) -> str | None:
    """The suffix to add after « · », or None when the word is not a masculine adjective we know."""
    lw = w.lower()
    if lw in NOT_ADJ:
        return None
    if lw in EXTRA:
        return EXTRA[lw] or None
    for end, suf in ENDINGS:
        if lw.endswith(end) and len(lw) > len(end) + 2:
            return suf
    return None


def fem_form(w: str, suf: str) -> str:
    lw = w.lower()
    if suf == "ère" and lw.endswith("ier"):
        return lw[:-2] + "ère"
    if suf == "se" and lw.endswith("eux"):
        return lw[:-1] + "se"
    if suf == "ve" and lw.endswith("if"):
        return lw[:-1] + "ve"
    return lw + suf


def inclusive(text: str) -> tuple[str, int]:
    """Text with the inclusive endings added, and how many words changed."""
    out, last, n = [], 0, 0
    for m in VERB.finditer(text):
        i = m.end()
        if i < last:
            continue
        while True:
            w = WORD.match(text, i)
            if not w:
                break
            word = w.group(0)
            if word.lower() in ADVERBS:
                i = w.end()
                sp = re.match(r"\s+", text[i:])
                i += sp.end() if sp else 0
                continue
            suf = feminine(word)
            if suf is None:
                break
            after = text[w.end():]
            done = DONE.match(after)
            pair = re.match(r"\s*(?:et|ou|/)\s*([\wÀ-ÿ-]+)", after, re.I)
            if done:
                pos = w.end() + done.end()
            elif pair and pair.group(1).lower() == fem_form(word, suf):
                pos = w.end() + pair.end()        # « rigoureux et rigoureuse »
            else:
                out.append(text[last:w.end()] + "·" + suf)
                last, n, pos = w.end(), n + 1, w.end()
            c = CONNECT.match(text, pos)
            if not c:
                break
            i = c.end()
    out.append(text[last:])
    return "".join(out), n
