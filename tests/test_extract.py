"""Stage 1 tests on small PDFs built on the fly, so no CV file is needed."""
import hashlib

import pymupdf
import pytest

from profileur.extract import Status, extract, normalize_text

W, H = 595, 842
UNI = pymupdf.Font("cjk")  # bundled Unicode font: built-in Helvetica cannot write "–", "’" or "•"
BULLETS = [
    "Built sales dashboards with Python and SQL for the regional teams.",
    "Cut reporting time by 40% with the pipeline’s first automated version.",
    "Trained a churn model with LightGBM and explained it with SHAP plots.",
    "Presented results to the marketing team every second week.",
]


def save(tmp_path, build, pages=1, name="cv.pdf"):
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page(width=W, height=H)
        page.insert_font(fontname="uni", fontbuffer=UNI.buffer)
        build(page, i)
    path = tmp_path / name
    doc.save(path)
    return path


def right(page, y, text, size=10):
    page.insert_text((535 - UNI.text_length(text, fontsize=size), y), text, fontname="uni", fontsize=size)


def single_column(page, _):
    page.insert_text((60, 70), "Amina Benali", fontname="hebo", fontsize=20)
    page.insert_text((60, 92), "amina@example.com", fontname="uni", fontsize=10)
    page.insert_text((60, 130), "Experience", fontname="hebo", fontsize=13)
    page.draw_line((60, 134), (535, 134))
    page.insert_text((60, 152), "Acme - Data Analyst", fontname="hebo", fontsize=10)
    right(page, 152, "Mar. 2021 – 2023")
    for i, b in enumerate(BULLETS):
        page.insert_text((60, 170 + 15 * i), "• " + b, fontname="uni", fontsize=10)
    page.insert_text((60, 250), "Skills", fontname="hebo", fontsize=13)
    page.draw_line((60, 254), (535, 254))
    page.insert_text((60, 272), "Python, SQL, LightGBM, SHAP, Power BI, Docker, Git", fontname="uni", fontsize=10)


@pytest.fixture
def cv(tmp_path):
    return extract(save(tmp_path, single_column))


def line(doc, startswith):
    return next(l for l in doc.lines if l.text.startswith(startswith))


def test_single_column_cv_is_supported(cv):
    assert cv.status is Status.OK
    assert cv.body_size == 10


def test_every_line_and_segment_points_into_the_text(cv):
    for l in cv.lines:
        assert cv.text[l.start:l.end] == l.text
        for s in l.segments:
            assert cv.text[s.start:s.end] in l.text
    assert cv.text == "\n".join(l.text for l in cv.lines)


def test_name_comes_first_and_is_large(cv):
    first = cv.lines[0]
    assert first.text == "Amina Benali"
    assert first.size_ratio == 2.0 and first.bold == 1.0


def test_right_aligned_date_stays_on_its_title_line(cv):
    title = line(cv, "Acme")
    assert title.text == "Acme - Data Analyst\tMar. 2021 – 2023"
    assert [cv.text[s.start:s.end] for s in title.segments] == ["Acme - Data Analyst", "Mar. 2021 – 2023"]


def test_icon_inside_a_sentence_does_not_split_it(tmp_path):
    """Like FlowCV: a link icon drawn as a small shape in the middle of a paragraph line."""
    def build(page, i):
        single_column(page, i)
        page.insert_text((60, 300), "Engineering student at ENET'Com (Sfax)", fontname="uni", fontsize=10)
        x = 60 + UNI.text_length("Engineering student at ENET'Com (Sfax)", fontsize=10)
        page.draw_rect(pymupdf.Rect(x + 3, 293, x + 9, 299), color=(0, 0, 0), fill=(0, 0, 0))  # the icon
        page.insert_text((x + 12, 300), ", with hands-on experience in RAG systems.", fontname="uni", fontsize=10)
    doc = extract(save(tmp_path, build))
    l = line(doc, "Engineering student")
    assert l.text == "Engineering student at ENET'Com (Sfax) , with hands-on experience in RAG systems."
    assert len(l.segments) == 1


def test_section_title_has_rule_below_and_body_lines_do_not(cv):
    assert line(cv, "Experience").rule_below and line(cv, "Skills").rule_below
    assert not line(cv, "Acme").rule_below
    assert not line(cv, "Built").rule_below


def test_bullet_glyph_is_removed_and_flagged(cv):
    bullets = [l for l in cv.lines if l.bullet]
    assert [l.text for l in bullets] == [b.replace("’", "'") for b in BULLETS]
    assert not line(cv, "Python, SQL").bullet


def test_vertical_gap_is_measured_within_a_page(cv):
    assert cv.lines[0].gap_above is None
    assert line(cv, "Experience").gap_above > line(cv, "Built").gap_above


def test_two_column_cv_is_rejected(tmp_path):
    def build(page, _):
        page.insert_text((60, 60), "Amina Benali - Data Analyst - amina@example.com - Tunis", fontname="hebo", fontsize=14)
        for i in range(25):
            page.insert_text((50, 200 + 18 * i), f"Left column skill line {i}", fontname="helv", fontsize=10)
            page.insert_text((320, 200 + 18 * i), f"Right column experience text {i}", fontname="helv", fontsize=10)
    assert extract(save(tmp_path, build)).status is Status.TWO_COLUMNS


def test_narrow_sidebar_is_rejected(tmp_path):
    """Like the varied T09/T10 templates: a small sidebar, a 10 pt gap, rows not aligned with the main text."""
    def build(page, _):
        page.insert_text((40, 60), "Amina Benali", fontname="hebo", fontsize=20)
        for i in range(30):
            page.insert_text((40, 200 + 16 * i), f"Main column sentence about a project, number {i}.", fontname="uni", fontsize=10)
        for i, item in enumerate(["SKILLS", "Python and pandas", "SQL and PostgreSQL", "Docker, Git, Linux",
                                  "Power BI dashboards", "LANGUAGES", "Arabic (native)", "French (C1)",
                                  "English (C1)", "INTERESTS", "Chess club", "Volunteering"]):
            page.insert_text((330, 207 + 23 * i), item, fontname="uni", fontsize=8)
    assert extract(save(tmp_path, build)).status is Status.TWO_COLUMNS


def test_right_aligned_dates_alone_do_not_make_two_columns(tmp_path):
    """Worst case: short lines only, so nothing crosses the band left of the dates; one date sits alone."""
    def build(page, _):
        page.insert_text((60, 70), "Amina Benali", fontname="hebo", fontsize=20)
        y = 200
        for i in range(8):
            page.insert_text((60, y), f"Analyst at company {i}", fontname="hebo", fontsize=10)
            right(page, y, f"Mar. 20{10 + i} – 20{11 + i}")
            page.insert_text((60, y + 14), "Reporting and dashboards.", fontname="uni", fontsize=10)
            y += 34
        right(page, y, "Sep. 2024 – 2025")  # a date pushed alone onto its own line
    assert extract(save(tmp_path, build)).status is Status.OK


def test_image_only_pdf_is_flagged_as_scanned(tmp_path):
    def build(page, _):
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
        pix.clear_with(200)
        page.insert_image(pymupdf.Rect(50, 50, 500, 700), pixmap=pix)
    assert extract(save(tmp_path, build)).status is Status.SCANNED


def test_blank_pdf_is_empty(tmp_path):
    doc = extract(save(tmp_path, lambda page, _: None))
    assert doc.status is Status.EMPTY and doc.lines == []


def test_repeated_footer_is_removed(tmp_path):
    def build(page, i):
        single_column(page, i)
        page.insert_text((60, 830), f"Amina Benali - CV - page {i + 1}", fontname="helv", fontsize=8)
    doc = extract(save(tmp_path, build, pages=2))
    assert len(doc.removed_lines) == 2
    assert not any("page" in l.text for l in doc.lines)


def test_same_file_gives_the_same_output(tmp_path):
    path = save(tmp_path, single_column)
    first, second = extract(path), extract(path)
    assert first.model_dump_json() == second.model_dump_json()
    assert first.source_sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


def test_unsupported_file_type_is_refused(tmp_path):
    path = tmp_path / "cv.txt"
    path.write_text("x")
    with pytest.raises(ValueError):
        extract(path)


def test_words_cut_by_a_hyphen_are_rejoined(tmp_path):
    def build(page, i):
        single_column(page, i)
        for k, t in enumerate(["Built dashboards in Photo-", "shop and stored them in Mon-", "goDB, then tuned XG-",
                               "Boost models with fine-", "tuned settings (fine-tuned twice).", "Stack: XGBoost, Python",
                               "Analyse des données prédic-", "tives.", "• Next item starts a bullet line",
                               "Seeking a six-month end-", "of-studies internship."]):
            page.insert_text((60, 300 + 15 * k), t, fontname="uni", fontsize=10)
    doc = extract(save(tmp_path, build))
    assert doc.joined_words == 6
    assert "six-month end-of-studies\ninternship." in doc.text  # a compound keeps its hyphen
    assert "Built dashboards in Photoshop" in doc.text
    assert "stored them in MongoDB," in doc.text
    assert "then tuned XGBoost" in doc.text      # "XGBoost" appears elsewhere in the CV
    assert "models with fine-tuned" in doc.text  # "fine-tuned" appears elsewhere: the hyphen stays
    assert "données prédictives." in doc.text
    for l in doc.lines:
        assert doc.text[l.start:l.end] == l.text
        for s in l.segments:
            assert doc.text[s.start:s.end] in l.text


def test_a_dash_before_a_bullet_is_not_joined(tmp_path):
    def build(page, i):
        single_column(page, i)
        page.insert_text((60, 300), "Projects -", fontname="uni", fontsize=10)
        page.insert_text((60, 315), "• Search engine", fontname="uni", fontsize=10)
    doc = extract(save(tmp_path, build))
    assert doc.joined_words == 0 and "Projects -" in doc.text


def test_loose_latex_accents_are_repaired(tmp_path):
    def build(page, i):
        single_column(page, i)
        for k, t in enumerate(["Septembre 2024 - pr´esent", "Ing´enierie des donn´ees et syst`emes",
                               "Fran¸cais, 2`eme ann´ee"]):
            page.insert_text((60, 300 + 15 * k), t, fontname="uni", fontsize=10)
    doc = extract(save(tmp_path, build))
    assert doc.accents_repaired
    assert "Septembre 2024 - présent" in doc.text
    assert "Ingénierie des données et systèmes" in doc.text
    assert "Français, 2ème année" in doc.text


@pytest.mark.parametrize("raw, expected", [
    ("ˆıle et ma¨ıs", "île et maïs"),  # accents on a dotless i, as LaTeX draws them
    ("fac¸ade", "façade"),             # cedilla after the c
    ("code `pip` here", "code `pip` here"),  # a backtick before a consonant is not an accent
])
def test_accent_repair_on_text(raw, expected):
    assert normalize_text(raw, repair=True) == expected


def test_accents_are_left_alone_when_the_cv_has_normal_accents(tmp_path):
    def build(page, i):
        single_column(page, i)
        page.insert_text((60, 300), "Expérience: l´équipe, l´entreprise, l´agence", fontname="uni", fontsize=10)
    doc = extract(save(tmp_path, build))
    assert not doc.accents_repaired
    assert "l´entreprise" in doc.text.replace(" ́", "´") or "l ́entreprise" in doc.text


def test_icon_font_glyphs_are_dropped(tmp_path):
    from profileur.extract import _ICON_FONT
    assert _ICON_FONT.search("FontAwesome5Brands-Regular") and not _ICON_FONT.search("Symbol")


@pytest.mark.parametrize("raw, expected", [
    ("pipeline’s “first”", "pipeline's \"first\""),
    ("ﬁnance  and data", "finance and data"),
    ("icon text​", "icon text"),
])
def test_normalize_text(raw, expected):
    assert normalize_text(raw) == expected


def test_a_link_behind_a_word_keeps_the_word_as_its_span(tmp_path):
    from profileur.entities import EntityType, contacts

    def build(page, _):
        page.insert_text((60, 60), "Sarra Ben Salem", fontname="uni", fontsize=14)
        page.insert_text((60, 80), "sarra@example.com | LinkedIn | GitHub", fontname="uni", fontsize=10)
        x = 60 + UNI.text_length("sarra@example.com | LinkedIn | ", fontsize=10)
        w = UNI.text_length("GitHub", fontsize=10)
        page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(x, 71, x + w, 82),
                          "uri": "https://github.com/dev-user01?tab=repositories"})
        for i in range(8):
            page.insert_text((60, 120 + 14 * i), f"Line {i} of the CV body text", fontname="uni", fontsize=10)

    doc = extract(save(tmp_path, build))
    assert [doc.text[l.start:l.end] for l in doc.links] == ["GitHub"]
    gh = [e for e in contacts(doc.text, doc.links) if e.type is EntityType.GITHUB]
    assert [(e.text, e.value["url"], e.method) for e in gh] == [("GitHub", "https://github.com/dev-user01", "pdf_link")]
