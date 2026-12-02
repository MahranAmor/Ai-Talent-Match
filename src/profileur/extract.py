"""Stage 1: text and layout extraction from single-column PDF CVs.

The output is one normalized text, which every later span points into, plus one record per visual
line carrying the layout signals stage 2 uses: font size relative to the body text, bold, italic,
small caps, bullet, position, vertical gap and a horizontal rule drawn under the line.

Pieces of text on the same visual row (a job title on the left, its date on the right) are merged
into one line, with a tab between pieces that are far apart, so a date stays with its title.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import pymupdf
from pydantic import BaseModel

STAGE_VERSION = "stage1-0.4.0"

# Expand ligatures and skip images: only text is read here
_TEXT_FLAGS = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_LIGATURES & ~pymupdf.TEXT_PRESERVE_IMAGES
_MIN_CHARS_PER_PAGE = 100  # below this, the PDF is treated as scanned
_FAR_GAP = 0.8  # a horizontal gap wider than 0.8 x font size separates two pieces


class Status(str, Enum):
    OK = "ok"
    TWO_COLUMNS = "unsupported_two_columns"
    SCANNED = "unsupported_scanned"
    EMPTY = "empty"


class Segment(BaseModel):
    """A visually separate part of a line, such as the date at the right of a job title."""

    start: int
    end: int
    x0: float
    x1: float


class Link(BaseModel):
    """A clickable link of the PDF: its URL and the visible text it sits on ("GitHub")."""

    start: int  # offsets of the anchor text in ExtractedDocument.text
    end: int
    uri: str


class Line(BaseModel):
    start: int  # offsets in ExtractedDocument.text
    end: int
    text: str
    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    size: float  # dominant font size
    size_ratio: float  # size / body text size
    bold: float  # share of characters in bold
    italic: float
    small_caps: bool
    font: str
    bullet: bool  # the line started with a bullet glyph, which is removed from the text
    rule_below: bool  # a horizontal rule is drawn right under the line
    gap_above: float | None  # space from the previous line on the same page
    segments: list[Segment]


class ExtractedDocument(BaseModel):
    source_name: str
    source_sha256: str
    stage_version: str = STAGE_VERSION
    status: Status
    pages: int
    page_width: float | None
    body_size: float | None
    text: str
    lines: list[Line]
    removed_lines: list[str]  # repeated page headers and footers
    accents_repaired: bool = False  # loose LaTeX accents were put back on their letters
    joined_words: int = 0  # words cut by a hyphen at a line end, rejoined
    source_format: str = "pdf"  # "pdf", or "docx" read with python-docx (extract_docx.py, spec 3.4)
    links: list[Link] = []  # clickable links whose anchor text is found in a line


# ---------------------------------------------------------------- text normalization

_QUOTES = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
    "“": '"', "”": '"', "„": '"', "″": '"',
})
_JUNK = {"Co", "Cc", "Cf", "Cs", "Cn"}  # private use (icon fonts), controls, invisible formatting
_SPACES = re.compile(r" {2,}")

# Old LaTeX setups (OT1 encoding) draw an accent as its own character before the letter: "pr´esent"
_COMBINING = {"´": "́", "`": "̀", "ˆ": "̂", "¨": "̈",
              "˜": "̃", "˚": "̊"}
_LOOSE_ACCENT = re.compile(r"([´ˆ¨˜˚]|`(?=\s?[aeiouAEIOU]))\s?([A-Za-zı])")
_LOOSE_CEDILLA = re.compile(r"¸\s?([cC])|([cC])\s?¸")  # the cedilla can come before or after
# Letters carrying an accent mark. Not œ, æ or ø: old LaTeX encodings have them as whole glyphs
_ACCENTED = re.compile(r"[ÀÁÂÃÄÅÇÈÉÊËÌÍÎÏÑÒÓÔÕÖÙÚÛÜÝàáâãäåçèéêëìíîïñòóôõöùúûüýÿ]")


def _compose(m: re.Match) -> str:
    letter = "i" if m.group(2) == "ı" else m.group(2)  # LaTeX puts accents on a dotless i
    composed = unicodedata.normalize("NFC", letter + _COMBINING[m.group(1)])
    return composed if len(composed) == 1 else m.group(0)


def repair_accents(s: str) -> str:
    s = _LOOSE_ACCENT.sub(_compose, s)
    s = _LOOSE_CEDILLA.sub(lambda m: "ç" if (m.group(1) or m.group(2)) == "c" else "Ç", s)
    return s.replace("ı", "i")  # a dotless i left over once its accent is gone


def needs_accent_repair(raw_text: str) -> bool:
    """True when a document writes its accents as loose characters: at least 3 of them, and at
    least 5 times more than ready-made accented letters (é, è, à...). A CV that uses "´" as an
    apostrophe next to normal accents is left alone."""
    loose = len(_LOOSE_ACCENT.findall(raw_text))
    return loose >= 3 and loose >= 5 * len(_ACCENTED.findall(raw_text))


def normalize_text(s: str, repair: bool = False) -> str:
    """NFKC (expands ligatures), straight quotes, no icon or invisible characters, single spaces.

    `repair` puts loose LaTeX accents back on their letter; decide it per document with
    needs_accent_repair(). Apply this function to anything compared with the CV text.
    """
    if repair:
        s = repair_accents(s)
    out = []
    for c in unicodedata.normalize("NFKC", s).translate(_QUOTES):
        if c.isspace():
            out.append(" ")
        elif unicodedata.category(c) not in _JUNK and c != "�":
            out.append(c)
    return _SPACES.sub(" ", "".join(out)).strip()


_BULLETS = set("•●▪■◦‣∙○□➢►✓✔❖➤")
_DASH_BULLETS = set("-–—*·")


def _is_bullet_symbol(c: str) -> bool:
    """Arrows, geometric shapes and dingbats (▷, ∘, ➤, ■...) are only ever used as bullets in a CV."""
    o = ord(c)
    return (c in _BULLETS or unicodedata.category(c) == "Co"  # icon-font bullets are private-use
            or 0x2190 <= o <= 0x21FF or 0x25A0 <= o <= 0x25FF or 0x2700 <= o <= 0x27BF
            or c in "∘∙⊳⋄⋆")  # ∘ ∙ ⊳ ⋄ ⋆ from LaTeX math bullets


def _split_bullet(raw: str) -> tuple[bool, str]:
    s = raw.lstrip()
    if not s:
        return False, raw
    if _is_bullet_symbol(s[0]):
        return True, s[1:]
    if s[0] in _DASH_BULLETS and len(s) > 1 and s[1].isspace():
        return True, s[1:]
    return False, raw


# ---------------------------------------------------------------- font style

_ICON_FONT = re.compile(r"awesome|academicons|icomoon|material.?icons|ionicons|devicon|simple.?icons", re.I)
_BOLD_FONT = re.compile(r"bold|black|heavy|semibold|demi|cmbx", re.I)
_ITALIC_FONT = re.compile(r"italic|oblique|cmti|slant", re.I)
_CAPS_FONT = re.compile(r"caps|smallcap|cmcsc", re.I)


def _font_name(font: str) -> str:
    return font.split("+", 1)[-1]  # drop the subset prefix, e.g. "ABCDEF+Arial-Bold"


def _n_chars(text: str) -> int:
    return sum(1 for c in text if not c.isspace())


def _style(spans: list[dict]) -> dict:
    n = bold = italic = caps = 0
    sizes, fonts = Counter(), Counter()
    for s in spans:
        k = _n_chars(s["text"])
        if not k:
            continue
        font = _font_name(s["font"])
        n += k
        sizes[round(s["size"], 1)] += k
        fonts[font] += k
        bold += k if s["flags"] & 16 or _BOLD_FONT.search(font) else 0
        italic += k if s["flags"] & 2 or _ITALIC_FONT.search(font) else 0
        caps += k if _CAPS_FONT.search(font) else 0
    return {
        "size": sizes.most_common(1)[0][0], "font": fonts.most_common(1)[0][0],
        "bold": round(bold / n, 3), "italic": round(italic / n, 3), "small_caps": caps / n >= 0.5,
    }


# ---------------------------------------------------------------- page reading

@dataclass
class _Piece:
    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    spans: list[dict]

    @property
    def text(self) -> str:
        return "".join(s["text"] for s in self.spans)

    @property
    def n_chars(self) -> int:
        return _n_chars(self.text)


@dataclass
class _Page:
    pieces: list[_Piece]
    rules: list[tuple[float, float, float]]  # x0, x1, y
    icons: list[tuple[float, float, float, float]]  # small drawings or images (link, phone, mail icons)
    width: float
    height: float
    has_images: bool


_ICON_MAX = 16.0  # points: an inline icon is no larger than a capital letter or two


def _read_page(page: pymupdf.Page, pno: int) -> _Page:
    pieces, icons = [], []
    for block in page.get_text("dict", flags=_TEXT_FLAGS)["blocks"]:
        for line in block.get("lines", []):
            current: list[dict] = []
            for span in line["spans"]:
                if _ICON_FONT.search(span["font"]):  # icon glyphs (FontAwesome...) look like letters
                    icons.append(tuple(span["bbox"]))
                    continue
                # A PDF "line" can hold a title and a far-away date: split it where the gap is wide
                if current and span["bbox"][0] - current[-1]["bbox"][2] > _FAR_GAP * span["size"]:
                    pieces.append(_piece(pno, current))
                    current = []
                current.append(span)
            if current:
                pieces.append(_piece(pno, current))
    pieces = [p for p in pieces if p.n_chars]

    width = page.rect.width
    rules = []
    for drawing in page.get_drawings():
        r = drawing["rect"]
        if 1 <= r.width <= _ICON_MAX and 1 <= r.height <= _ICON_MAX:
            icons.append((r.x0, r.y0, r.x1, r.y1))
        for item in drawing["items"]:
            if item[0] == "l":
                a, b = item[1], item[2]
                if abs(a.y - b.y) < 1 and abs(b.x - a.x) > 0.3 * width:
                    rules.append((min(a.x, b.x), max(a.x, b.x), (a.y + b.y) / 2))
            elif item[0] == "re":
                r = item[1]
                if r.height < 2 and r.width > 0.3 * width:
                    rules.append((r.x0, r.x1, (r.y0 + r.y1) / 2))
    for info in page.get_image_info():
        x0, y0, x1, y1 = info["bbox"]
        if x1 - x0 <= _ICON_MAX and y1 - y0 <= _ICON_MAX:
            icons.append((x0, y0, x1, y1))
    return _Page(pieces, rules, icons, width, page.rect.height, bool(page.get_images()))


def _piece(pno: int, spans: list[dict]) -> _Piece:
    return _Piece(pno, min(s["bbox"][0] for s in spans), min(s["bbox"][1] for s in spans),
                  max(s["bbox"][2] for s in spans), max(s["bbox"][3] for s in spans), spans)


def _same_row(a: _Piece, b: _Piece) -> bool:
    return min(a.y1, b.y1) - max(a.y0, b.y0) >= 0.5 * min(a.y1 - a.y0, b.y1 - b.y0)


_MIN_BAND = 6.0  # points: real column gaps measured at 9-15 pt, far below the spec's 5% of the page


def _is_two_columns(page: _Page, first_page: bool) -> bool:
    """Look for an empty vertical band running down the page, then test what lies on each side.

    Two-column when, besides the band, either:
    - both sides hold at least 20% of the text and the smaller side holds sentences, not dates
      (median piece of 25 characters or more): spec 3.2, for columns of similar size; or
    - the smaller side holds at least 5% of the text and at least 3 of its pieces (10% of them)
      share no row with the other side. A sidebar runs independently of the main column, while
      right-aligned dates always sit on the row of their title. Real sidebars measured at 9-13%
      of the text, so the spec's 20% rule alone misses them.

    The band is searched below the header zone of the first page, because a full-width name
    would hide it. Both sides are then counted over the whole page, leaving out only pieces that
    cross the band, since a sidebar often starts at the very top.
    """
    body = [p for p in page.pieces if not (first_page and p.y1 < 0.2 * page.height)]
    if len(body) < 8:
        return False
    covered = [False] * (int(page.width) + 2)
    for p in body:
        for x in range(max(0, int(p.x0)), min(int(page.width), int(p.x1)) + 1):
            covered[x] = True
    lo, hi = int(min(p.x0 for p in body)), int(max(p.x1 for p in body))
    best = run = best_end = 0
    for x in range(lo, hi + 1):
        run = 0 if covered[x] else run + 1
        if run > best:
            best, best_end = run, x
    if best < _MIN_BAND:
        return False
    band_x0, band_x1 = best_end - best + 1, best_end
    left = [p for p in page.pieces if p.x1 <= band_x0 + 1]
    right = [p for p in page.pieces if p.x0 >= band_x1 - 1]
    small, other = sorted([left, right], key=lambda side: sum(p.n_chars for p in side))
    total = sum(p.n_chars for p in left + right)
    share = sum(p.n_chars for p in small) / total if total else 0
    if share >= 0.2 and sorted(len(p.text.strip()) for p in small)[len(small) // 2] >= 25:
        return True
    if share < 0.05:
        return False
    alone = sum(1 for p in small if not any(_same_row(p, q) for q in other))
    return alone >= 3 and alone >= 0.1 * len(small)


# ---------------------------------------------------------------- rows and lines

def _rows(pieces: list[_Piece]) -> list[list[_Piece]]:
    """Group pieces that overlap vertically by at least half their height."""
    rows: list[list[_Piece]] = []
    for p in sorted(pieces, key=lambda p: (p.y0 + p.y1) / 2):
        if rows:
            row = rows[-1]
            top, bottom = max(min(q.y0 for q in row), p.y0), min(max(q.y1 for q in row), p.y1)
            if bottom - top >= 0.5 * min(min(q.y1 - q.y0 for q in row), p.y1 - p.y0):
                row.append(p)
                continue
        rows.append([p])
    return [sorted(r, key=lambda p: p.x0) for r in rows]


def _row_key(row: list[_Piece]) -> str:
    return re.sub(r"\d+", "#", normalize_text(" ".join(p.text for p in row)))


def _drop_repeated_edges(rows: list[list[_Piece]], pages: list[_Page]) -> tuple[list, list[str]]:
    """Remove rows in the top or bottom 5% of the page that repeat on several pages."""
    if len(pages) < 2:
        return rows, []

    def at_edge(row):
        h = pages[row[0].page].height
        return min(p.y0 for p in row) < 0.05 * h or max(p.y1 for p in row) > 0.95 * h

    seen = defaultdict(set)
    for row in rows:
        if at_edge(row):
            seen[_row_key(row)].add(row[0].page)
    kept, removed = [], []
    for row in rows:
        if at_edge(row) and len(seen[_row_key(row)]) >= 2:
            removed.append(normalize_text(" ".join(p.text for p in row)))
        else:
            kept.append(row)
    return kept, removed


def _icon_width(x0: float, x1: float, y0: float, y1: float, icons) -> float:
    """Total width of the icons drawn between x0 and x1 on this row."""
    return sum(ix1 - ix0 for ix0, iy0, ix1, iy1 in icons
               if ix0 >= x0 - 1 and ix1 <= x1 + 1 and min(y1, iy1) - max(y0, iy0) > 0)


def _row_text(row: list[_Piece], icons=(), repair: bool = False) -> tuple[str, list[tuple[int, int, float, float]], bool, list[dict]]:
    """Join the pieces of a row; pieces far apart are separated by a tab and kept as segments.

    Icons inside a gap (a link or phone glyph drawn as a shape) do not count as distance, so a
    sentence interrupted by an icon stays one segment.
    """
    text, segments, bullet, spans, prev = "", [], False, [], None
    y0, y1 = min(p.y0 for p in row), max(p.y1 for p in row)
    for i, piece in enumerate(row):
        raw = piece.text
        if i == 0:
            bullet, raw = _split_bullet(raw)
        t = normalize_text(raw, repair)
        if not t:
            continue
        if text:
            gap = piece.x0 - prev.x1 - _icon_width(prev.x1, piece.x0, y0, y1, icons)
            if gap > _FAR_GAP * piece.spans[0]["size"]:
                text += "\t"
                segments.append((len(text), len(text) + len(t), piece.x0, piece.x1))
            else:
                text += " "
                s, _, x0, _ = segments[-1]
                segments[-1] = (s, len(text) + len(t), x0, piece.x1)
        else:
            segments.append((0, len(t), piece.x0, piece.x1))
        text += t
        prev = piece
        spans += piece.spans
    return text, segments, bullet, spans


def _rule_below(x0: float, x1: float, y1: float, size: float, rules) -> bool:
    return any(y1 - 2 <= y <= y1 + 1.5 * size and min(x1, rx1) > max(x0, rx0) for rx0, rx1, y in rules)


# ---------------------------------------------------------------- entry points

def extract(path: str | Path) -> ExtractedDocument:
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        return extract_pdf(path)
    if path.suffix.lower() == ".docx":
        from profileur.extract_docx import extract_docx  # its own path: styles, not a PDF conversion
        return extract_docx(path)
    raise ValueError(f"unsupported file type: {path.suffix}")


def extract_pdf(path: str | Path) -> ExtractedDocument:
    path = Path(path)
    data = path.read_bytes()
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        pages = [_read_page(page, pno) for pno, page in enumerate(doc)]
        annotations = [(pno, tuple(l["from"]), l["uri"], normalize_text(page.get_textbox(l["from"])))
                       for pno, page in enumerate(doc) for l in page.get_links()
                       if str(l.get("uri", "")).lower().startswith(("http://", "https://"))]

    total_chars = sum(p.n_chars for page in pages for p in page.pieces)
    if total_chars == 0:
        status = Status.SCANNED if any(p.has_images for p in pages) else Status.EMPTY
    elif total_chars / len(pages) < _MIN_CHARS_PER_PAGE:
        status = Status.SCANNED
    elif any(_is_two_columns(page, first_page=i == 0) for i, page in enumerate(pages)):
        status = Status.TWO_COLUMNS
    else:
        status = Status.OK

    rows = [row for page in pages for row in _rows(page.pieces)]
    rows, removed = _drop_repeated_edges(rows, pages)
    repair = needs_accent_repair("".join(p.text for page in pages for p in page.pieces))

    sizes = Counter()
    for row in rows:
        for p in row:
            for s in p.spans:
                sizes[round(s["size"] * 2) / 2] += _n_chars(s["text"])
    body_size = sizes.most_common(1)[0][0] if sizes else None

    built = []
    for row in rows:
        text, segments, bullet, spans = _row_text(row, pages[row[0].page].icons, repair)
        if text:
            built.append([row, text, segments, bullet, spans])
    joined = _join_hyphenated(built)

    lines, texts, pos, prev = [], [], 0, None
    for row, text, segments, bullet, spans in built:
        if not text:
            continue
        style = _style(spans)
        page = row[0].page
        x0, y0 = min(p.x0 for p in row), min(p.y0 for p in row)
        x1, y1 = max(p.x1 for p in row), max(p.y1 for p in row)
        lines.append(Line(
            start=pos, end=pos + len(text), text=text, page=page,
            x0=round(x0, 2), y0=round(y0, 2), x1=round(x1, 2), y1=round(y1, 2),
            size=style["size"], size_ratio=round(style["size"] / body_size, 3),
            bold=style["bold"], italic=style["italic"], small_caps=style["small_caps"], font=style["font"],
            bullet=bullet, rule_below=_rule_below(x0, x1, y1, style["size"], pages[page].rules),
            gap_above=round(y0 - prev.y1, 2) if prev and prev.page == page else None,
            segments=[Segment(start=pos + s, end=pos + e, x0=round(a, 2), x1=round(b, 2)) for s, e, a, b in segments],
        ))
        texts.append(text)
        pos += len(text) + 1  # lines are joined by "\n"
        prev = lines[-1]

    return ExtractedDocument(
        source_name=path.name, source_sha256=hashlib.sha256(data).hexdigest(), status=status,
        pages=len(pages), page_width=round(pages[0].width, 2) if pages else None, body_size=body_size,
        text="\n".join(texts), lines=lines, removed_lines=removed, accents_repaired=repair, joined_words=joined,
        links=_anchor_links(annotations, lines),
    )


def _anchor_links(annotations, lines: list[Line]) -> list[Link]:
    """Place each link on the line it covers, at its anchor text: a URL hidden behind "GitHub"
    keeps a span in the text (spec 1, traceability). A link whose anchor is not found is dropped."""
    out, taken = [], set()
    for pno, (x0, y0, x1, y1), uri, anchor in annotations:
        if not anchor or "\n" in anchor:
            continue
        candidates = [l for l in lines if l.page == pno and min(l.y1, y1) - max(l.y0, y0) > 0.5 * (y1 - y0)
                      and min(l.x1, x1) > max(l.x0, x0)]
        for line in candidates:
            i = line.text.find(anchor)
            while i >= 0 and (line.start + i) in taken:
                i = line.text.find(anchor, i + 1)
            if i >= 0:
                taken.add(line.start + i)
                out.append(Link(start=line.start + i, end=line.start + i + len(anchor), uri=uri))
                break
    return sorted(out, key=lambda l: l.start)


_BROKEN_END = re.compile(r"(\S*[A-Za-zÀ-ÿ])-$")
_NEXT_WORD = re.compile(r"[^\s(|]+")  # the rest of the word, with its punctuation: "goDB," or "tives."


def _join_hyphenated(built: list[list]) -> int:
    """Rejoin words cut by a hyphen at the end of a line ("prédic-" + "tives." -> "prédictives.").

    The second part moves up to the first line. Whether the hyphen stays is decided from the CV
    itself first: if the joined word ("XGBoost") appears elsewhere, the hyphen goes; if the
    hyphenated word ("fine-tuned") appears elsewhere, it stays; otherwise it goes when the second
    part starts in lower case ("Photo-" + "shop") and stays when it starts with a capital.
    Bullet lines are never pulled up: a bullet starts a new item, not the end of a word.
    Each entry of `built` is [row, text, segments, bullet, spans]; returns how many words were joined.
    """
    corpus = "\n".join(b[1] for b in built).lower()
    joined = 0
    for a, b in zip(built, built[1:]):
        end = _BROKEN_END.search(a[1])
        nxt = _NEXT_WORD.match(b[1])
        if not end or not nxt or b[3] or not b[1][:1].isalpha() or a[1].endswith("--"):
            continue
        prefix, suffix = end.group(1).split()[-1], nxt.group()
        core = re.sub(r"\W+$", "", suffix)
        if not core:
            continue
        whole, with_hyphen = (prefix + core).lower(), f"{prefix}-{core}".lower()
        if "-" in core:  # "end-" + "of-studies": the second part is itself a compound, keep the hyphen
            keep = True
        elif whole in corpus:
            keep = False
        elif with_hyphen in corpus:
            keep = True
        else:
            keep = core[0].isupper()
        new_text = a[1][:-1] + ("-" if keep else "") + suffix
        delta = len(new_text) - len(a[1])
        s, e, x0, x1 = a[2][-1]
        a[2][-1] = (s, e + delta, x0, x1)
        a[1] = new_text
        rest = b[1][len(suffix):]
        cut = len(b[1]) - len(rest.lstrip())
        b[1] = rest.lstrip()
        b[2] = [(max(0, s - cut), e - cut, x0, x1) for s, e, x0, x1 in b[2] if e - cut > 0]
        joined += 1
    return joined


def save_stage(result: BaseModel, sha256: str, stage: int, root: str | Path) -> Path:
    """Write a stage's output to <root>/<sha256>/stage<N>.json, so later stages can be replayed alone."""
    out = Path(root) / sha256 / f"stage{stage}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(result.model_dump_json(indent=1), encoding="utf-8")
    return out
