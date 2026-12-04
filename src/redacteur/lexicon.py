"""Gender-coded wording in job offers (spec 7.5).

The lexicon (resources/a6/lexique_inclusif.csv) lists FR and EN terms of the agentic and communal
registers. A term ending in "*" matches any word that starts with it; otherwise the whole word or
phrase must match. Matching ignores case and accents. Exceptions are fixed phrases in which a lexicon
word is technical vocabulary, not a register ("data analysis", "tech lead"); they are masked before
matching and set on dev only (docs/annotation-a6.md).
"""
from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEXICON = ROOT / "resources" / "a6" / "lexique_inclusif.csv"
EXCEPTIONS = ROOT / "resources" / "a6" / "exceptions.txt"


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower().replace("’", "'"))
    return "".join(c for c in s if not unicodedata.combining(c))


@dataclass(frozen=True)
class Term:
    lang: str
    term: str
    register: str        # "agentique" | "communal"
    source: str
    replacement: str

    def pattern(self) -> str:
        t = fold(self.term)
        stem = t.endswith("*")
        body = re.escape(t.rstrip("*")).replace(r"\ ", r"\s+")
        return rf"(?<![\w-]){body}" + (r"[\w-]*" if stem else r"(?![\w-])")


@dataclass
class Hit:
    term: Term
    start: int
    end: int
    text: str


class Lexicon:
    def __init__(self, path: Path = LEXICON, exceptions: Path | None = EXCEPTIONS):
        with path.open(encoding="utf-8") as f:
            self.terms = [Term(r["langue"], r["terme"], r["registre"], r["source"], r["remplacement"])
                          for r in csv.DictReader(f)]
        self.exc = []
        if exceptions and exceptions.exists():
            for line in exceptions.read_text(encoding="utf-8").splitlines():
                line = line.split("#")[0].strip()
                if line:
                    self.exc.append(re.compile(rf"(?<![\w-]){re.escape(fold(line)).replace(r'\ ', r'\s+')}(?![\w-])"))
        self._re = [(t, re.compile(t.pattern())) for t in self.terms]

    def hits(self, text: str, lang: str | None = None) -> list[Hit]:
        """Matches in `text` (both languages unless `lang` is given). Folding keeps the string length
        for the Latin scripts of the corpus, so offsets map back to the original text."""
        f = fold(text)
        if len(f) != len(text):          # rare characters that expand when folded: match on the folded text only
            text = f
        for rx in self.exc:
            f = rx.sub(lambda m: "#" * len(m.group()), f)
        out, taken = [], set()
        for t, rx in sorted(self._re, key=lambda x: -len(x[0].term)):   # longest phrase first
            if lang and t.lang != lang:
                continue
            for m in rx.finditer(f):
                span = set(range(m.start(), m.end()))
                if span & taken:
                    continue
                taken |= span
                out.append(Hit(t, m.start(), m.end(), text[m.start():m.end()]))
        return sorted(out, key=lambda h: h.start)


def scores(hits: list[Hit], n_words: int) -> dict:
    ag = sum(h.term.register == "agentique" for h in hits)
    co = sum(h.term.register == "communal" for h in hits)
    return {"agentic": ag, "communal": co,
            "score": ag / (ag + co) if ag + co else None,
            "density": 1000 * ag / n_words if n_words else 0.0}


def words(text: str) -> int:
    return len(re.findall(r"\w+", text))
