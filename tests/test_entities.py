"""Stage 3 tests: dates, contacts, the candidate name (level 1) and the skill dictionary (level 2)."""
import pytest

from profileur.entities import EntityType, SkillDictionary, _fold, candidate_name, contacts, dates, extract_entities
from profileur.extract import ExtractedDocument, Line, Segment, Status


@pytest.mark.parametrize("text, start, end, ongoing", [
    ("Sep. 2022 – Jul. 2027", "2022-09", "2027-07", False),
    ("sept. 2022 – juil. 2027", "2022-09", "2027-07", False),
    ("06/2024 – Present", "2024-06", None, True),
    ("06.2024 – En cours", "2024-06", None, True),
    ("Septembre 2024 - présent :", "2024-09", None, True),
    ("Juin - Juillet 2025", "2025-06", "2025-07", False),   # the start month takes the end's year
    ("Jun–Jul 2026", "2026-06", "2026-07", False),
    ("Novembre2025 - Présent", "2025-11", None, True),        # no space between month and year
    ("2025–Present", "2025", None, True),                     # a year stays a year
    ("2024 – 2026", "2024", "2026", False),
    ("Depuis janvier 2021", "2021-01", None, True),
])
def test_date_ranges(text, start, end, ongoing):
    (e,) = dates(text)
    assert e.type is EntityType.DATE_RANGE
    assert (e.value["start"], e.value["end"], e.value["ongoing"]) == (start, end, ongoing)
    assert text[e.start:e.end] == e.text


def test_precision_is_never_invented():
    (e,) = dates("2021 – Mars 2023")
    assert e.value["precision_start"] == "annee" and e.value["precision_end"] == "mois"


def test_single_date_and_non_dates():
    (e,) = dates("Certificate obtained in Apr. 2025")
    assert e.type is EntityType.DATE and e.value == {"date": "2025-04", "precision": "mois"}
    assert dates("Python 3.11, Data Vault 2.0, 2 400 runs, 0.86 ROC-AUC") == []


def test_folding_keeps_length_so_offsets_stay_exact():
    text = "Expérience… œuvre İstanbul — Sep. 2024 – Juin 2025"
    assert len(_fold(text)) == len(text)
    (e,) = dates(text)
    assert text[e.start:e.end] == "Sep. 2024 – Juin 2025"


def test_contacts():
    text = "+216 22 000 107 | amina.b@example.com | linkedin.com/in/amina-b | github.com/aminab | 29000116"
    found = {e.type: e for e in contacts(text)}
    assert found[EntityType.EMAIL].value["email"] == "amina.b@example.com"
    assert found[EntityType.LINKEDIN].text == "linkedin.com/in/amina-b"
    assert found[EntityType.GITHUB].text == "github.com/aminab"
    phones = sorted(e.value["e164"] for e in contacts(text) if e.type is EntityType.PHONE)
    assert phones == ["+21622000107", "+21629000116"]  # with and without the country code
    assert all(text[e.start:e.end] == e.text for e in contacts(text))


def doc_of(lines: list[str]) -> ExtractedDocument:
    out, pos = [], 0
    for i, t in enumerate(lines):
        out.append(Line(start=pos, end=pos + len(t), text=t, page=0, x0=40, y0=40 + 15 * i, x1=500, y1=52 + 15 * i,
                        size=10, size_ratio=1.0, bold=0, italic=0, small_caps=False, font="F", bullet=False,
                        rule_below=False, gap_above=None, segments=[Segment(start=pos, end=pos + len(t), x0=40, x1=500)]))
        pos += len(t) + 1
    return ExtractedDocument(source_name="x.pdf", source_sha256="0" * 64, status=Status.OK, pages=1, page_width=595,
                             body_size=10, text="\n".join(lines), lines=out, removed_lines=[])


@pytest.mark.parametrize("lines, expected", [
    (["Amina Ben Salah", "Data Analyst"], "Amina Ben Salah"),
    (["SARRA BEN SALEM", "Étudiante ingénieure"], "Sarra Ben Salem"),
    (["Youssef Trabelsi Élève Ingénieur en IA | AI Engineering"], "Youssef Trabelsi"),  # name and headline on one line
    (["DÉVELOPPEUR FULL-STACK", "Amina Ben Salah"], "Amina Ben Salah"),         # spec 5.5: a title is not a name
    (["Data Scientist Senior", "Machine Learning Engineer"], None),            # no name: leave it empty
])
def test_candidate_name(lines, expected):
    doc = doc_of(lines)
    name = candidate_name(doc, ["CONTACT"] * len(lines))
    assert (name.value["name"] if name else None) == expected
    if name:
        assert doc.text[name.start:name.end] == name.text


def skills_of(lines, labels=None, terms=("Python", "machine learning", "Go", "R", "C++", ".NET", "Hugging Face Transformers", "SQL")):
    d = SkillDictionary()
    for t in terms:
        d.add(t, "tech")
    doc = doc_of(lines)
    return doc, [e for e in extract_entities(doc, labels, d).entities if e.type is EntityType.SKILL]


def test_whole_words_and_longest_match():
    doc, found = skills_of(["Built machine learning models in Python at Google; used C++ and .NET."])
    assert [e.text for e in found] == ["machine learning", "Python", "C++", ".NET"]  # no "Go" in "Google"
    assert all(doc.text[e.start:e.end] == e.text for e in found)


def test_ambiguous_short_terms_need_capitals_and_a_list():
    _, found = skills_of(["Languages: Python, Go, R, SQL"])
    assert [e.text for e in found] == ["Python", "Go", "R", "SQL"]
    _, prose = skills_of(["We go to R&D meetings and r packages"])
    assert [e.text for e in prose] == []


def test_short_term_inside_a_hyphenated_compound_is_not_a_skill():
    _, found = skills_of(["XGBoost (ROC-AUC 0,79; PR-AUC 0,74), Python-based tools, ROC curves"],
                         terms=("XGBoost", "ROC", "Python", "AUC"))
    assert [e.text for e in found] == ["XGBoost", "Python", "ROC"]


def test_skill_across_a_line_break_and_accents():
    _, found = skills_of(["Fine-tuned models with Hugging Face", "Transformers on PYTHON."])
    assert [e.text for e in found] == ["Hugging Face\nTransformers", "PYTHON"]


def test_level_1_wins_over_level_2():
    _, found = skills_of(["github.com/python-tools and python@example.com, also Python"])
    assert [e.text for e in found] == ["Python"]  # the link and the email are not skills


def test_dictionary_round_trips(tmp_path):
    d = SkillDictionary()
    d.add("LangGraph", "tech")
    d.add("Python (computer programming)", "esco", canonical="Python (computer programming)", uri="http://esco/python")
    d.save(tmp_path / "s.json")
    again = SkillDictionary.load(tmp_path / "s.json")
    assert again.entries == d.entries
