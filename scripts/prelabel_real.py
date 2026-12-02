"""Pre-label real CVs for stage 2, so a person only corrects the model instead of labelling from scratch.

Writes data/incoming/labels/<cv>.csv (ignored by git: it contains CV text). Open it in Excel or
LibreOffice and fix the `gold` column; lines marked `check` are the ones the model is unsure about.
Rules for labelling: docs/annotation-stage2.md. Existing files are never overwritten, so
corrections are not lost; delete a file to pre-label that CV again.
"""
import csv
import sys
from pathlib import Path

from autolabel import real_files
from profileur.extract import Status, extract
from profileur.segment import CrfSegmenter, Label, segment

ROOT = Path(__file__).resolve().parents[1]
INCOMING = ROOT / "data" / "incoming"
OUT = INCOMING / "labels"
MODEL = ROOT / "data" / "models" / "stage2_crf.pkl"
CHECK_BELOW = 0.9


def main(names: list[str]) -> None:
    crf = CrfSegmenter.load(MODEL)
    OUT.mkdir(exist_ok=True)
    dev = real_files("dev")
    pdfs = [INCOMING / n for n in names] if names else dev
    for pdf in pdfs:
        if pdf not in dev:
            print(f"refused {pdf.name}: not a real dev CV (test CVs stay closed until the final evaluation)")
            continue
        out = OUT / f"{pdf.stem}.csv"
        if out.exists():
            print(f"kept {out.relative_to(ROOT)} (already exists)")
            continue
        doc = extract(pdf)
        if doc.status is not Status.OK:
            print(f"skipped {pdf.name}: {doc.status.value}")
            continue
        seg = segment(doc, crf)
        with out.open("w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel shows accents correctly
            w = csv.writer(f)
            w.writerow(["line", "page", "predicted", "confidence", "check", "gold", "text"])
            for lab, line in zip(seg.labels, doc.lines):
                w.writerow([lab.line, line.page + 1, lab.label.value, lab.confidence,
                            "check" if lab.confidence < CHECK_BELOW else "", lab.label.value, line.text.replace("\t", "  ⇥  ")])
        unsure = sum(x.confidence < CHECK_BELOW for x in seg.labels)
        print(f"wrote {out.relative_to(ROOT)}: {len(doc.lines)} lines, {unsure} to check")
    print("allowed labels:", ", ".join(l.value for l in Label))


if __name__ == "__main__":
    main(sys.argv[1:])
