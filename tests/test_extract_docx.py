"""Stage 1 DOCX path (python-docx, spec 3.4): line attributes from styles, on a DOCX built here."""
import pytest

docx = pytest.importorskip("docx")
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.shared import Pt  # noqa: E402

from profileur.extract import Status, extract  # noqa: E402


def make_cv(path):
    d = docx.Document()
    d.styles["Normal"].font.size = Pt(10)
    name = d.add_paragraph()
    name.alignment = WD_ALIGN_PARAGRAPH.CENTER
    name.add_run("Sarra Ben Salem").bold = True
    d.add_paragraph("sarra@example.com | +216 22 000 107")
    d.add_heading("Experience", level=1)
    entry = d.add_paragraph()
    entry.add_run("Data Engineer | Brightwave").bold = True
    entry.add_run("\tSep 2023 – Present")
    d.add_paragraph("Built Airflow pipelines in Python, cutting load time by 40% across the nightly batch jobs "
                    "that feed the reporting warehouse used by every regional team", style="List Bullet")
    table = d.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Data Intern | Fernlab"
    table.rows[0].cells[1].text = "Jul 2022 – Dec 2022"
    d.add_heading("Skills", level=1)
    d.add_paragraph("Python, SQL, Docker")
    d.save(path)


def test_docx_lines_carry_the_layout_the_later_stages_use(tmp_path):
    path = tmp_path / "cv.docx"
    make_cv(path)
    doc = extract(path)
    assert doc.status is Status.OK and doc.source_format == "docx"
    by_text = {l.text.split("\t")[0]: l for l in doc.lines}
    assert doc.text == "\n".join(l.text for l in doc.lines)
    assert all(doc.text[l.start:l.end] == l.text for l in doc.lines)  # offsets point into the text
    assert by_text["Sarra Ben Salem"].bold == 1.0
    assert by_text["Experience"].bold == 1.0 and by_text["Experience"].size_ratio > 1.1  # a heading style
    entry = by_text["Data Engineer | Brightwave"]
    assert entry.text.endswith("Sep 2023 – Present") and len(entry.segments) == 2  # the tabbed date
    assert entry.segments[1].x0 > entry.segments[0].x1
    bullet = next(l for l in doc.lines if l.text.startswith("Built Airflow"))
    assert bullet.bullet and not doc.lines[doc.lines.index(bullet) + 1].bullet  # a long bullet wraps
    assert "Data Intern | Fernlab\tJul 2022 – Dec 2022" in doc.text  # a one-line table row
    assert doc.lines[0].gap_above is None and all(l.gap_above is not None for l in doc.lines[1:])
