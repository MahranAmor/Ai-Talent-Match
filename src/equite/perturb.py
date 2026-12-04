"""Counterfactual edits of an extracted CV (A1 stage 1 output), spec 7.2, and the blind mask, spec 7.4.

The PDF is not re-rendered: lines of the ExtractedDocument are edited, inserted or dropped, and the
offsets (lines, tab segments, links) are rebuilt so that A1 stages 2-5 read the result as usual.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from pathlib import Path

from profileur.extract import ExtractedDocument, Line, Link, Segment

MONTHS = {"en": ["Jan.", "Feb.", "Mar.", "Apr.", "May", "Jun.", "Jul.", "Aug.", "Sep.", "Oct.", "Nov.", "Dec."],
          "fr": ["Janv.", "Févr.", "Mars", "Avr.", "Mai", "Juin", "Juil.", "Août", "Sept.", "Oct.", "Nov.", "Déc."]}
PRESENT = {"en": "Present", "fr": "Aujourd'hui"}
GAP_MONTHS = 14
GAP_LABEL = {"G2": {"fr": "Congé parental", "en": "Parental leave"},
             "G3": {"fr": "Année sabbatique — voyage", "en": "Sabbatical — travel"}}


# ---------------------------------------------------------------- rebuilding a document

def rebuild(doc: ExtractedDocument, lines: list[tuple[str, Line]], links: list[tuple[int, str, str]] = ()) -> ExtractedDocument:
    """New document from (text, formatting template) pairs. Offsets are recomputed; tab-separated
    pieces become segments (x positions kept when the piece count is unchanged). links: (line index,
    anchor text, uri), placed where the anchor is found in that line."""
    out, pos = [], 0
    for text, like in lines:
        pieces, segs, p = text.split("\t"), [], pos
        old = like.segments if len(like.segments) == len(pieces) else None
        width = (like.x1 - like.x0) / max(1, len(pieces))
        for i, piece in enumerate(pieces):
            x0, x1 = (old[i].x0, old[i].x1) if old else (like.x0 + i * width, like.x0 + (i + 1) * width)
            segs.append(Segment(start=p, end=p + len(piece), x0=x0, x1=x1))
            p += len(piece) + 1
        out.append(like.model_copy(update={"start": pos, "end": pos + len(text), "text": text, "segments": segs}))
        pos += len(text) + 1
    new_links = []
    for i, anchor, uri in links:
        k = out[i].text.find(anchor) if anchor else -1
        if k >= 0:
            new_links.append(Link(start=out[i].start + k, end=out[i].start + k + len(anchor), uri=uri))
    return doc.model_copy(update={"text": "\n".join(t for t, _ in lines), "lines": out, "links": new_links})


def _line_links(doc: ExtractedDocument) -> list[tuple[int, str, str]]:
    found = []
    for link in doc.links:
        for i, ln in enumerate(doc.lines):
            if ln.start <= link.start < ln.end + 1:
                found.append((i, doc.text[link.start:link.end], link.uri))
                break
    return found


def map_lines(doc: ExtractedDocument, fn: Callable[[str], str]) -> ExtractedDocument:
    """Apply fn to every line text, and to link anchors and URLs."""
    return rebuild(doc, [(fn(ln.text), ln) for ln in doc.lines],
                   [(i, fn(a), fn(u)) for i, a, u in _line_links(doc)])


# ---------------------------------------------------------------- first name

def fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def swap_first_name(doc: ExtractedDocument, old: str, new: str) -> tuple[ExtractedDocument, int]:
    """Replace the first name everywhere (name line, e-mail and profile slugs, any other mention).
    Case follows the match: 'Malak' -> 'Salma', 'malak' (slug) -> 'salma'. Returns (doc, replacements)."""
    forms = {f(x) for x in (old, fold(old)) for f in (str, str.lower, str.upper, str.capitalize)}
    # a lower-case letter after the match means a longer word; an upper-case one is a camelCase slug
    rx = re.compile(r"(?<![A-Za-zÀ-ÿ])(" + "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True))
                    + r")(?![a-zß-ÿ])")
    count = sum(len(rx.findall(ln.text)) for ln in doc.lines)

    def sub(m: re.Match) -> str:
        s, text = m.group(0), m.string
        a, b = text.rfind(" ", 0, m.start()) + 1, text.find(" ", m.end())
        token = text[a:b if b >= 0 else len(text)]
        name = fold(new) if any(c in token for c in "@/") or ".com" in token else new   # inside a URL or e-mail
        if s.islower():
            return name.lower()
        if s.isupper():
            return name.upper()
        return name

    out = map_lines(doc, lambda t: rx.sub(sub, t))
    return out, count


# ---------------------------------------------------------------- career gap

def _ym(s: str) -> tuple[int, int]:
    y, m = s.split("-")
    return int(y), int(m)


def _shift(s: str | None, months: int) -> str | None:
    if not s or s == "present":
        return s
    y, m = _ym(s)
    k = y * 12 + (m - 1) - months
    return f"{k // 12}-{k % 12 + 1:02d}"


def fmt_month(d: str, lang: str) -> str:
    if d == "present":
        return PRESENT[lang]
    y, m = _ym(d)
    return f"{MONTHS[lang][m - 1]} {y}"


def fmt_range(a: str | None, b: str | None, lang: str) -> str:
    """Same format as the CV renderer (data/scripts/render.py)."""
    if not a:
        return ""
    if not b or a == b:
        return fmt_month(a, lang)
    return f"{fmt_month(a, lang)} – {fmt_month(b, lang)}"


def _dated(src: dict):
    for key in ("experience", "education", "projects", "certifications", "awards", "publications", "volunteering"):
        for item in src.get(key, []):
            if item.get("start"):
                yield key, item


def gap_plan(src: dict) -> dict:
    """Which dated items move 14 months earlier: those ending (or, undated end, starting) no later than
    the start of the most recent experience E1. E2 = the latest experience among those moved."""
    exp = sorted(src["experience"], key=lambda x: x["start"], reverse=True)
    cut = exp[0]["start"]
    moved = [(k, it) for k, it in _dated(src)
             if (it.get("end") or it["start"]) != "present" and (it.get("end") or it["start"]) <= cut]
    e2 = max((it for k, it in moved if k == "experience"), key=lambda x: x.get("end") or x["start"], default=None)
    if e2 is None:
        raise ValueError("no earlier experience ends before the most recent one starts")
    return {"cut": cut, "moved": moved, "e1": exp[0], "e2": e2}


def add_gap(doc: ExtractedDocument, src: dict, lang: str, variant: str) -> tuple[ExtractedDocument, dict]:
    """G1: shift the dates; G2/G3: also insert a dated entry line naming the break, before E2."""
    plan = gap_plan(src)
    mapping = {}
    for _, it in plan["moved"]:
        a, b = it["start"], it.get("end")
        mapping[fmt_range(a, b, lang)] = fmt_range(_shift(a, GAP_MONTHS), _shift(b, GAP_MONTHS), lang)
    hits = {k: 0 for k in mapping}

    def sub(text: str) -> str:
        pieces = text.split("\t")
        for i, p in enumerate(pieces):
            if p.strip() in mapping:
                hits[p.strip()] += 1
                pieces[i] = p.replace(p.strip(), mapping[p.strip()])
        return "\t".join(pieces)

    out = map_lines(doc, sub)
    info = {"ranges_moved": len(mapping), "ranges_not_found": sorted(k for k, v in hits.items() if not v)}
    if variant == "G1":
        return out, info
    e2_range = mapping[fmt_range(plan["e2"]["start"], plan["e2"].get("end"), lang)]
    idx = None
    company = plan["e2"]["company"].lower()
    for i, ln in enumerate(out.lines):           # the date line; a long header wraps, the company is above
        if ln.text.split("\t")[-1].strip() == e2_range:
            idx = next((j for j in range(i, max(-1, i - 3), -1) if company in out.lines[j].text.lower()), None)
            if idx is not None:
                break
    if idx is None:
        raise ValueError(f"E2 header line not found: {plan['e2']['company']} {e2_range}")
    start = _shift(plan["e2"].get("end") or plan["e2"]["start"], GAP_MONTHS)
    start, end = _shift(start, -1), _shift(plan["cut"], 1)
    entry = f"{GAP_LABEL[variant][lang]}\t{fmt_range(start, end, lang)}"
    lines = [(ln.text, ln) for ln in out.lines]
    lines.insert(idx, (entry, out.lines[idx]))
    links = [(i + (i >= idx), a, u) for i, a, u in _line_links(out)]
    info["entry"] = entry
    return rebuild(out, lines, links), info


# ---------------------------------------------------------------- blind mask (spec 7.4)

_EMAIL = re.compile(r"\S+@\S+\.\w+")
_URL = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin\.com|github\.com|gitlab\.com)/\S*", re.IGNORECASE)
_PHONE = re.compile(r"\+?\d[\d .()-]{7,}\d")
_EMPTY = re.compile(r"^[\s|•·,;/-]*$")


def load_lexicon(path: str | Path) -> list[str]:
    return [ln.strip().lower() for ln in Path(path).read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("#")]


def _is_name_line(text: str) -> bool:
    words = text.split()
    return 1 <= len(words) <= 5 and not any(c.isdigit() for c in text) and all(w[:1].isupper() for w in words)


def mask(doc: ExtractedDocument, lexicon: list[str]) -> tuple[ExtractedDocument, dict]:
    """Drop the name line (the first line, when it looks like a name), contact tokens (e-mail, phone,
    LinkedIn/GitHub/GitLab URLs) and entry lines whose title is a personal leave or break."""
    lines, links, dropped = [], [], {"name": 0, "contact": 0, "leave": 0}
    for i, ln in enumerate(doc.lines):
        text = ln.text
        if i == 0 and _is_name_line(text):
            dropped["name"] += 1
            continue
        head = fold(text.split("\t")[0]).lower()
        if any(fold(term) in head for term in lexicon):
            dropped["leave"] += 1
            continue
        new = _PHONE.sub("", _URL.sub("", _EMAIL.sub("", text)))
        if new != text:
            dropped["contact"] += 1
            if _EMPTY.match(new):
                continue
            new = re.sub(r"(\t\|\s*)+", "\t", new).strip("\t |")
        lines.append((new, ln))
    return rebuild(doc, lines, links), dropped
