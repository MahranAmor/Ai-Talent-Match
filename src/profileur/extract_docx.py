"""Stage 1 for DOCX CVs: python-docx, its own code path (spec 3.4).

A DOCX is not converted to PDF: its paragraph styles and run formatting are read directly and
turned into the same line attributes as the PDF path, so stages 2-5 run unchanged:
- size, bold, italic, small caps: from each run, else its paragraph style chain, else the
  document defaults; a named heading style ("Heading 1", "Titre 1") counts as bold and large;
- bullet: list numbering or a list style; rule below: a bottom paragraph border;
- x0 from the page margin and the paragraph indent; centred paragraphs are centred;
- gap above: the paragraph's space before, the previous one's space after, and empty paragraphs;
- tabs (and the cells of a one-line table row) become segments, the later ones at the right,
  as a date at the right of a job title is in a PDF.
Long paragraphs are cut into lines of about the page width, as the PDF path sees them.
Positions are estimates (a DOCX has no layout until it is rendered). Text boxes, shapes, headers
and footers are not read.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from pathlib import Path

from profileur.extract import (ExtractedDocument, Line, Segment, Status, _font_name, _split_bullet,
                               normalize_text)

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MARGIN = 56.7  # 2 cm, Word's usual margin, when the document gives none
LINE_HEIGHT = 1.2  # as a share of the font size
CHAR_WIDTH = 0.5  # average character width as a share of the font size


def _pt(length, default: float = 0.0) -> float:
    return length.pt if length is not None else default


def _style(paragraph, defaults: dict) -> dict:
    """Shares of bold / italic / small caps characters, dominant size and font of a paragraph."""
    def value(run, attr):
        v = getattr(run.font, attr)
        style = paragraph.style
        while v is None and style is not None:
            v = getattr(style.font, attr)
            style = style.base_style
        return v if v is not None else defaults.get(attr)

    chars, sizes, fonts = Counter(), Counter(), Counter()
    for run in paragraph.runs:
        n = len(run.text.strip())
        if not n:
            continue
        chars["all"] += n
        chars["bold"] += n * bool(value(run, "bold"))
        chars["italic"] += n * bool(value(run, "italic"))
        chars["caps"] += n * bool(value(run, "small_caps"))
        size = value(run, "size")
        sizes[size.pt if hasattr(size, "pt") else defaults["size_pt"]] += n
        fonts[value(run, "name") or "default"] += n
    total = chars["all"] or 1
    out = {"bold": chars["bold"] / total, "italic": chars["italic"] / total, "small_caps": chars["caps"] > total / 2,
           "size": sizes.most_common(1)[0][0] if sizes else defaults["size_pt"],
           "font": fonts.most_common(1)[0][0] if fonts else "default"}
    name = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
    if name.startswith(("heading", "titre", "title")):
        out["bold"] = 1.0
        out["size"] = max(out["size"], defaults["size_pt"] * 1.2)
    return out


def _blocks(document):
    """Lists of paragraphs in reading order; each list becomes one line (or several, if long).

    A table row whose cells hold at most one paragraph each is one line, its cells as segments
    ("Data Engineer | Jun 2025"); otherwise each cell is read on its own, which reads a two-column
    layout made with a table column by column.
    """
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    for child in document.element.body.iterchildren():
        if child.tag == W + "p":
            yield [Paragraph(child, document)]
        elif child.tag == W + "tbl":
            for row in Table(child, document).rows:
                cells = list(dict.fromkeys(row.cells))  # a merged cell is repeated
                full = [[q for q in c.paragraphs if q.text.strip()] for c in cells]
                if all(len(f) <= 1 for f in full):
                    yield [f[0] for f in full if f]
                else:
                    for f in full:
                        for q in f:
                            yield [q]


def _bullet(paragraph) -> bool:
    ppr = paragraph._p.pPr
    style = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
    return (ppr is not None and ppr.numPr is not None) or "list" in style or "liste" in style


def _rule_below(paragraph) -> bool:
    ppr = paragraph._p.pPr
    borders = ppr.find(W + "pBdr") if ppr is not None else None
    return borders is not None and borders.find(W + "bottom") is not None


def _page_breaks(paragraph) -> int:
    return sum(br.get(W + "type") == "page" for br in paragraph._p.iter(W + "br"))


def extract_docx(path: str | Path) -> ExtractedDocument:
    import docx
    path = Path(path)
    data = path.read_bytes()
    document = docx.Document(str(path))
    section = document.sections[0] if len(document.sections) else None
    width = _pt(section.page_width, 595.0) if section is not None else 595.0
    left = _pt(section.left_margin, MARGIN) if section is not None else MARGIN
    right = width - (_pt(section.right_margin, MARGIN) if section is not None else MARGIN)
    try:
        normal = document.styles["Normal"].font
    except KeyError:
        normal = None
    defaults = {"size_pt": normal.size.pt if normal is not None and normal.size is not None else 11.0,
                "name": normal.name if normal is not None else None, "bold": None, "italic": None, "small_caps": None}

    paragraphs, page, pending = [], 0, 0.0  # (cell texts, style, x0, gap, bullet, rule, page, centred)
    for block in _blocks(document):
        page += sum(_page_breaks(q) for q in block)
        texts = [q.text for q in block if q.text.strip()]
        if not texts:
            pending += defaults["size_pt"] * LINE_HEIGHT  # an empty paragraph is vertical space
            continue
        first = block[0]
        fmt = first.paragraph_format
        gap = _pt(fmt.space_before) + pending
        pending = _pt(fmt.space_after)
        cells = [c for t in texts for c in t.split("\t")]  # a tab is a column break, like a table cell
        bullet, head = _split_bullet(cells[0])
        cells[0] = head
        centred = fmt.alignment is not None and int(fmt.alignment) == 1
        paragraphs.append(([normalize_text(c) for c in cells if normalize_text(c)], _style(first, defaults),
                           left + max(0.0, _pt(fmt.left_indent)), gap, bullet or _bullet(first), _rule_below(first),
                           page, centred))

    sizes = Counter()
    for cells, style, *_ in paragraphs:
        sizes[style["size"]] += sum(map(len, cells))
    body_size = sizes.most_common(1)[0][0] if sizes else defaults["size_pt"]
    lines, parts, offset, y = [], [], 0, MARGIN
    for cells, style, x0, gap, bullet, rule, pno, centred in paragraphs:
        if not cells:
            continue
        size = style["size"]
        per_line = max(20, int((right - x0) / (CHAR_WIDTH * size)))
        # The first cell is the running text (cut into lines if long); later cells sit at the right
        words, chunks, current = cells[0].split(" "), [], ""
        for word in words:
            if current and len(current) + 1 + len(word) > per_line:
                chunks.append(current)
                current = word
            else:
                current = f"{current} {word}" if current else word
        chunks.append(current)
        tail = cells[1:]
        for k, chunk in enumerate(chunks):
            last = k == len(chunks) - 1
            pieces = [chunk] + (tail if last else [])
            text = "\t".join(pieces)
            est = min(right - x0, len(text) * CHAR_WIDTH * size)
            lx0 = (left + right - est) / 2 if centred else x0
            segments, pos = [], 0
            if len(pieces) > 1:
                for j, piece in enumerate(pieces):
                    w = len(piece) * CHAR_WIDTH * size
                    sx0 = lx0 if j == 0 else right - w * (len(pieces) - j)
                    segments.append(Segment(start=offset + pos, end=offset + pos + len(piece), x0=sx0, x1=sx0 + w))
                    pos += len(piece) + 1
            gap_above = (gap if k == 0 else 0.0) + 0.2 * size
            y += gap_above
            lines.append(Line(start=offset, end=offset + len(text), text=text, page=pno, x0=lx0, y0=y,
                              x1=max(lx0 + est, segments[-1].x1 if segments else 0.0), y1=y + size, size=size,
                              size_ratio=round(size / body_size, 3) if body_size else 1.0, bold=round(style["bold"], 3),
                              italic=round(style["italic"], 3), small_caps=style["small_caps"], font=_font_name(style["font"]),
                              bullet=bullet and k == 0, rule_below=rule and last,
                              gap_above=round(gap_above, 2) if lines else None, segments=segments))
            y += size * LINE_HEIGHT
            parts.append(text)
            offset += len(text) + 1
    text = "\n".join(parts)
    return ExtractedDocument(source_name=path.name, source_sha256=hashlib.sha256(data).hexdigest(),
                             status=Status.OK if text.strip() else Status.EMPTY, pages=page + 1, page_width=width,
                             body_size=body_size, text=text, lines=lines, removed_lines=[], source_format="docx")
