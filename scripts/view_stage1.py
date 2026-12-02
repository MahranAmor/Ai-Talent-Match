"""See what stage 1 extracted: the page with coloured boxes, next to the line-by-line output.

Usage:
    python scripts/view_stage1.py                 # a few train CVs
    python scripts/view_stage1.py P001 P042       # profiles, French and English
    python scripts/view_stage1.py path/to/cv.pdf  # any PDF

Writes one HTML file per CV to data/runs/view/ (ignored by git), plus an index.html.
"""
import base64
import csv
import html
import json
import sys
from pathlib import Path

import pymupdf

from profileur.extract import Status, extract
from profileur.segment import CrfSegmenter

MODEL_PATH = Path(__file__).resolve().parents[1] / "data" / "models" / "stage2_crf.pkl"
SECTION_CSS = {"CONTACT": "#6b7280", "SUMMARY": "#7c3aed", "EXPERIENCE": "#2563eb", "EDUCATION": "#059669",
               "SKILLS": "#d97706", "PROJECT": "#0891b2", "LANGUAGE": "#db2777", "OTHER": "#78716c",
               "SECTION_HEADER": "#dc2626"}
_CRF = None


def stage2(doc):
    """Stage 2 labels and confidences, if a trained model exists."""
    global _CRF
    if doc.status is not Status.OK or not MODEL_PATH.exists():
        return None
    _CRF = _CRF or CrfSegmenter.load(MODEL_PATH)
    return _CRF.predict_with_confidence(doc)

ROOT = Path(__file__).resolve().parents[1]
GEN = ROOT / "data"
OUT = GEN / "runs" / "view"

# Colours as PDF RGB (0-1) for the boxes, and as CSS for the table
TITLE, BULLET, SEGMENT, LINE, RULE = (0.85, 0.15, 0.15), (0.15, 0.35, 0.85), (0.1, 0.6, 0.25), (0.6, 0.6, 0.6), (0.95, 0.55, 0)


def css(rgb):
    return "rgb({},{},{})".format(*(int(255 * c) for c in rgb))


def is_title(line, index):
    """A simple guess for the viewer only; stage 2 will learn the real decision from all clues."""
    words = line.text.split()
    if index == 0 or line.bullet or not words or len(words) > 6 or "\t" in line.text or any(c.isdigit() for c in line.text):
        return False
    shouty = line.text.isupper() or line.small_caps
    return line.rule_below or line.size_ratio >= 1.1 or (line.bold >= 0.9 and shouty)


def page_images(pdf: Path, doc) -> list[str]:
    images = []
    with pymupdf.open(pdf) as src:
        for pno, page in enumerate(src):
            for i, l in enumerate(doc.lines):
                if l.page != pno:
                    continue
                color = TITLE if is_title(l, i) else BULLET if l.bullet else LINE
                page.draw_rect(pymupdf.Rect(l.x0 - 1, l.y0 - 0.5, l.x1 + 1, l.y1 + 0.5), color=color, width=0.8)
                for s in l.segments[1:]:
                    page.draw_rect(pymupdf.Rect(s.x0 - 1.5, l.y0 - 1, s.x1 + 1.5, l.y1 + 1), color=SEGMENT, width=1.2)
                if l.rule_below:
                    page.draw_line((l.x0, l.y1 + 1.5), (l.x1, l.y1 + 1.5), color=RULE, width=1.5)
            images.append(base64.b64encode(page.get_pixmap(dpi=110).tobytes("png")).decode())
    return images


def render(pdf: Path) -> Path:
    doc = extract(pdf)
    labels = stage2(doc)
    rows = []
    for i, l in enumerate(doc.lines):
        if labels:
            lab, conf = labels[i]
            warn = " ⚠" if conf < 0.9 else ""
            section = (f'<td><span class="lab" style="background:{SECTION_CSS[lab]}">{lab}</span></td>'
                       f'<td>{conf:.2f}{warn}</td>')
        else:
            section = "<td></td><td></td>"
        kind = "title" if is_title(l, i) else "bullet" if l.bullet else ""
        color = css(TITLE) if kind == "title" else css(BULLET) if kind == "bullet" else "inherit"
        parts = [html.escape(doc.text[s.start:s.end]) for s in l.segments]
        text = f'<span class="seg">{parts[0]}</span>' + "".join(
            f'<span class="tab">⇥</span><span class="seg right">{p}</span>' for p in parts[1:])
        rows.append(
            f'<tr><td>{i}</td>{section}<td style="color:{color}">{text}</td><td>{l.size_ratio:.2f}</td>'
            f'<td>{l.bold:.0%}</td><td>{l.italic:.0%}</td><td>{"yes" if l.small_caps else ""}</td>'
            f'<td>{"yes" if l.bullet else ""}</td><td>{"yes" if l.rule_below else ""}</td>'
            f'<td>{"" if l.gap_above is None else f"{l.gap_above:.1f}"}</td><td>[{l.start}:{l.end}]</td></tr>')
    images = "".join(f'<img src="data:image/png;base64,{b}" alt="page {n + 1}">' for n, b in enumerate(page_images(pdf, doc)))
    legend = (f'<span style="color:{css(TITLE)}">■ probable section title (simple guess; stage 2 will decide)</span> '
              f'<span style="color:{css(BULLET)}">■ bullet line</span> '
              f'<span style="color:{css(SEGMENT)}">■ right-hand segment (date, place)</span> '
              f'<span style="color:{css(RULE)}">■ rule detected</span> '
              f'<span style="color:{css(LINE)}">■ other line</span>')
    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(pdf.name)} - stage 1</title>
<style>
body {{ font: 13px system-ui, sans-serif; margin: 16px; background: #fafafa; color: #222; }}
.wrap {{ display: flex; gap: 16px; align-items: flex-start; }}
.pages {{ flex: 0 0 auto; position: sticky; top: 8px; max-height: 96vh; overflow: auto; }}
.pages img {{ display: block; width: 620px; margin-bottom: 8px; border: 1px solid #ccc; background: #fff; }}
table {{ border-collapse: collapse; background: #fff; }}
td, th {{ border-bottom: 1px solid #eee; padding: 3px 6px; text-align: left; vertical-align: top; }}
th {{ position: sticky; top: 0; background: #f0f0f0; }}
td:nth-child(2) {{ max-width: 560px; }}
.tab {{ color: {css(SEGMENT)}; padding: 0 4px; }} .right {{ color: {css(SEGMENT)}; font-weight: 600; }}
.meta {{ margin-bottom: 10px; }} .legend span {{ margin-right: 14px; }}
.lab {{ color: #fff; border-radius: 3px; padding: 1px 5px; font-size: 11px; white-space: nowrap; }}
</style></head><body>
<h2>{html.escape(pdf.name)}</h2>
<div class="meta">Status <b>{doc.status.value}</b> · {doc.pages} page(s) · body text {doc.body_size} pt ·
{len(doc.lines)} lines · {sum(l.bullet for l in doc.lines)} bullets · sha256 {doc.source_sha256[:12]}…
{f" · removed header/footer lines: {len(doc.removed_lines)}" if doc.removed_lines else ""}</div>
<div class="legend">{legend}</div><br>
<div class="wrap"><div class="pages">{images}</div>
<table><tr><th>#</th><th>Stage 2 section</th><th>Confidence (⚠ &lt; 0.9)</th><th>Text (⇥ = tab between segments)</th><th>Size ratio</th><th>Bold</th><th>Italic</th>
<th>Small caps</th><th>Bullet</th><th>Rule below</th><th>Gap above</th><th>Offsets</th></tr>
{"".join(rows)}</table></div></body></html>"""
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{pdf.stem}.html"
    out.write_text(page, encoding="utf-8")
    return out


def targets(args: list[str]) -> list[Path]:
    manifest = {r["id"]: r for r in csv.DictReader((GEN / "output" / "manifest.csv").open(encoding="utf-8"))}
    if not args:
        split = json.loads((ROOT / "splits" / "synthetic.json").read_text(encoding="utf-8"))
        seniors = [i for i in split["train"] if manifest[i]["seniority"] == "senior"]
        args = split["train"][:2] + seniors[:1]
    paths = []
    for a in args:
        if a in manifest:
            paths += [GEN / manifest[a]["fr_path"], GEN / manifest[a]["en_path"]]
        else:
            paths.append(Path(a))
    return paths


def main() -> None:
    written = [render(p) for p in targets(sys.argv[1:])]
    links = "".join(f'<li><a href="{p.name}">{html.escape(p.stem)}</a></li>' for p in written)
    (OUT / "index.html").write_text(
        f'<!doctype html><meta charset="utf-8"><title>Stage 1 views</title>'
        f'<body style="font:14px system-ui;margin:24px"><h2>Stage 1 views</h2><ul>{links}</ul></body>',
        encoding="utf-8")
    for p in written:
        print(p.relative_to(ROOT))
    print("open:", (OUT / "index.html").relative_to(ROOT))


if __name__ == "__main__":
    main()
