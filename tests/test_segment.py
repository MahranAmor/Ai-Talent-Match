"""Stage 2 tests: heading dictionary, label filling, metrics and a CRF trained on tiny CVs."""
import pymupdf
import pytest

from profileur.extract import extract
from profileur.segment import (
    CrfSegmenter, HeadingDictionary, Label, RuleSegmenter, _fill, boundaries, line_features, score,
)

UNI = pymupdf.Font("cjk")


def test_dictionary_learns_only_unambiguous_words():
    d = HeadingDictionary([
        ("Work Experience", Label.EXPERIENCE), ("Expérience professionnelle", Label.EXPERIENCE),
        ("Education & Training", Label.EDUCATION), ("Training & Certifications", Label.OTHER),
        ("Technical Skills", Label.SKILLS),
    ])
    assert d.family("PROFESSIONAL EXPERIENCE") is Label.EXPERIENCE  # case and accents ignored
    assert d.family("Expériences") is None  # never seen: left to the layout clues
    assert "training" not in d.words  # 50/50 between two sections
    assert "professional" not in d.words  # stopword


def test_fill_gives_contact_before_the_first_heading():
    headers = [None, None, Label.EDUCATION, None, Label.SKILLS, None]
    assert _fill(headers, 6) == ["CONTACT", "CONTACT", "SECTION_HEADER", "EDUCATION", "SECTION_HEADER", "SKILLS"]


def test_boundary_f1_counts_section_starts():
    gold = [["CONTACT", "SECTION_HEADER", "EXPERIENCE", "EXPERIENCE"]]
    shifted = [["CONTACT", "CONTACT", "SECTION_HEADER", "EXPERIENCE"]]
    assert boundaries(gold[0]) == {1, 2}
    s = score(gold, shifted)
    assert s["accuracy"] == 0.5 and s["boundary_f1"] == 0.5
    assert score(gold, gold)["boundary_f1"] == 1.0
    assert s["f1_per_label"]["SKILLS"] is None  # absent on both sides


def cv(tmp_path, name, sections):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="uni", fontbuffer=UNI.buffer)
    page.insert_text((60, 60), "Amina Benali", fontname="hebo", fontsize=20)
    page.insert_text((60, 80), "amina@example.com", fontname="uni", fontsize=10)
    y, gold = 120, ["CONTACT", "CONTACT"]
    for title, label, items in sections:
        page.insert_text((60, y), title, fontname="hebo", fontsize=13)
        page.draw_line((60, y + 4), (535, y + 4))
        gold.append("SECTION_HEADER")
        y += 20
        for item in items:
            page.insert_text((60, y), "• " + item, fontname="uni", fontsize=10)
            gold.append(label)
            y += 15
        y += 12
    path = tmp_path / name
    doc.save(path)
    return extract(path), gold


SECTIONS = [
    ("Experience", "EXPERIENCE", ["Data analyst at Acme, built dashboards with Python.", "Reporting automation."]),
    ("Education", "EDUCATION", ["Master in data science, ENET'Com Sfax.", "Bachelor in computer science."]),
    ("Skills", "SKILLS", ["Python, SQL, Docker, Power BI.", "Machine learning, NLP."]),
]


def test_features_have_one_dict_per_line(tmp_path):
    doc, gold = cv(tmp_path, "a.pdf", SECTIONS)
    feats = line_features(doc)
    assert len(feats) == len(doc.lines) == len(gold)
    assert feats[2]["rule_below"] and feats[2]["bigger"] and not feats[3]["rule_below"]


def test_rules_and_crf_label_a_simple_cv(tmp_path):
    doc, gold = cv(tmp_path, "a.pdf", SECTIONS)
    d = HeadingDictionary([("Experience", Label.EXPERIENCE), ("Education", Label.EDUCATION), ("Skills", Label.SKILLS)])
    assert RuleSegmenter(d).predict(doc) == gold
    crf = CrfSegmenter(d, c1=0.01, c2=0.01).fit([doc], [gold])
    assert crf.predict(doc) == gold


def test_crf_round_trips_through_a_file(tmp_path):
    doc, gold = cv(tmp_path, "a.pdf", SECTIONS)
    d = HeadingDictionary([("Experience", Label.EXPERIENCE), ("Skills", Label.SKILLS)])
    crf = CrfSegmenter(d, c1=0.01, c2=0.01).fit([doc], [gold])
    crf.save(tmp_path / "m.pkl")
    again = CrfSegmenter.load(tmp_path / "m.pkl")
    assert again.predict(doc) == crf.predict(doc)
    assert again.dictionary.words == d.words
