"""Stage 5 tests: entries, months, tiers and the assembled profile, without trained models."""
from datetime import date

from profileur.entities import SkillDictionary
from profileur.profile import Profiler, union_months
from profileur.schema import Palier, check_invariants
from tests.test_entities import doc_of


class FixedLabels:
    """Stands in for the stage 2 CRF."""

    def __init__(self, labels):
        self.labels = labels

    def predict(self, doc):
        return self.labels


CV = [  # (text, label, bullet, bold)
    ("Amine Guesmi", "CONTACT", False, 1.0),
    ("amine@example.com | +216 22 000 107", "CONTACT", False, 0.0),
    ("Experience", "SECTION_HEADER", False, 1.0),
    ("Data Engineer | Brightwave Sep. 2023 – Present", "EXPERIENCE", False, 1.0),
    ("Built Airflow pipelines in Python, cutting load time by 40%", "EXPERIENCE", True, 0.0),
    ("Data Intern | Fernlab Jul. 2022 – Dec. 2023", "EXPERIENCE", False, 1.0),
    ("Cleaned data with SQL", "EXPERIENCE", True, 0.0),
    ("Education", "SECTION_HEADER", False, 1.0),
    ("Engineering Degree in Computer Science Sep. 2019 – Jul. 2022", "EDUCATION", False, 1.0),
    ("Projects", "SECTION_HEADER", False, 1.0),
    ("Chatbot with Docker and Python", "PROJECT", True, 0.0),
    ("Skills", "SECTION_HEADER", False, 1.0),
    ("Python, SQL, Docker, Kubernetes", "SKILLS", False, 0.0),
    ("Languages", "SECTION_HEADER", False, 1.0),
    ("French: native, English (C1)", "LANGUAGE", False, 0.0),
]


def build():
    doc = doc_of([t for t, *_ in CV])
    for line, (_, _, bullet, bold) in zip(doc.lines, CV):
        line.bullet, line.bold = bullet, bold
    skills = SkillDictionary()
    for t in ("Python", "SQL", "Docker", "Kubernetes", "Airflow"):
        skills.add(t, "tech")
    profiler = Profiler(FixedLabels([lab for _, lab, *_ in CV]), skills)
    return profiler.profile_document(doc, date(2026, 12, 1))


def test_union_of_periods_not_their_sum():
    assert union_months([((2022, 1), (2022, 12)), ((2022, 7), (2023, 6))]) == 18
    assert union_months([]) is None


def test_profile_is_sound_and_reads_the_contacts():
    p = build()
    assert check_invariants(p) == []
    assert p.courriel.valeur == "amine@example.com" and p.telephone.valeur == "+21622000107"


def test_entries_dates_and_internships():
    p = build()
    assert [(e.intitule.valeur, e.est_stage, e.en_cours) for e in p.experiences] == [
        ("Data Engineer", False, True), ("Data Intern", True, False)]  # no level 3 model: the first piece
    assert [f.diplome.valeur for f in p.formations] == ["Engineering Degree in Computer Science"]
    # Work: Sep 2023 - Dec 2026 = 40 months; the overlapping internship is counted apart
    assert (p.mois_experience_total, p.mois_stage_total) == (40, 18)


def test_tiers_follow_the_evidence():
    tiers = {s.libelle_brut: s for s in build().competences}
    assert tiers["Python"].palier is Palier.DEMONTRE  # in a dated experience
    assert tiers["Python"].mois_experience == 40
    assert len(tiers["Python"].justifications) == 2  # the experience line, and one weaker line kept
    assert tiers["SQL"].palier is Palier.DEMONTRE and tiers["SQL"].mois_experience == 18
    assert tiers["Docker"].palier is Palier.PRATIQUE  # a project only
    assert tiers["Kubernetes"].palier is Palier.DECLARE  # the skills list only
    assert tiers["Kubernetes"].justifications[0].text == "Python, SQL, Docker, Kubernetes"


def test_city_from_the_contact_block():
    from profileur.profile import find_city
    for lines, city in ((["Sarra Ben Salem", "Sfax, Tunisie\t|\t+216 28 000 240"], "Sfax"),
                        (["Youssef Trabelsi", "+216 26 000 092 | a@b.com | LinkedIn | Sfax, Tunisia"], "Sfax"),
                        (["Amine Guesmi", "Ben Arous | amine@example.com"], "Ben Arous"),
                        (["Amine Guesmi", "amine@example.com"], None)):
        doc = doc_of(lines)
        found = find_city(doc, ["CONTACT"] * len(lines))
        assert (doc.text[found[0]:found[1]] if found else None) == city


def test_a_cut_title_is_extended_to_its_phrase():
    from profileur.profile import _phrase
    text = "Société Nexsoft (Projet de fin d'année)"
    start = text.index("de fin")
    a, b = _phrase(text, start, len(text) - 1, 0)
    assert text[a:b] == "Projet de fin d'année"
    assert _phrase(text, text.index("Nexsoft"), 15, 0) == (text.index("Nexsoft"), 15)  # capitalised: unchanged


def test_occupation_query_drops_seniority_and_internship_words():
    from profileur.profile import occupation_query as q
    assert q("Senior Data Engineer") == "Data Engineer" and q("Data engineer senior") == "Data engineer"
    assert q("AI Engineer Intern") == "AI Engineer"
    assert q("Stagiaire en Intelligence Artificielle") == "Intelligence Artificielle"
    assert q("Stagiaire Data Science & Machine Learning –") == "Data Science & Machine Learning"
    assert q("Lead Machine Learning Engineer (PFE)") == "Machine Learning Engineer"
    for kind in ("Stage d'été", "Technical Internship", "Introductory Internship", "Projet de fin d'année", "Stage technique"):
        assert q(kind) == "", kind  # the kind of internship names no job


def test_internship_words_are_whole_words():
    from profileur.profile import INTERNSHIP
    assert INTERNSHIP.search("stagiaire deep learning (projet de fin d'etudes)")
    assert INTERNSHIP.search("societe momsoft (projet de fin d'annee)")
    assert not INTERNSHIP.search("pilotage cvc par apprentissage par renforcement")


def test_languages_with_levels():
    assert [(l.langue.valeur, l.niveau.valeur if l.niveau else None) for l in build().langues] == [
        ("French", "native"), ("English", "C1")]


def test_a_keyword_line_is_never_an_entry_header():
    lines = [("Experience", "SECTION_HEADER", False, 1.0),
             ("Société Nexsoft (Projet de fin d'année)\tNovembre 2025 - Présent", "EXPERIENCE", False, 1.0),
             ("Conception du modèle de données", "EXPERIENCE", True, 0.0),
             ("Mots-clés : Figma, Excalidraw, Data Vault.", "EXPERIENCE", False, 1.0),
             ("Société Nexsoft (Stage d'été)\tJuin - Juillet 2025", "EXPERIENCE", False, 1.0),
             ("Analyse du code Java.", "EXPERIENCE", True, 0.0)]
    doc = doc_of([t for t, *_ in lines])
    for line, (_, _, bullet, bold) in zip(doc.lines, lines):
        line.bullet, line.bold = bullet, bold
    p = Profiler(FixedLabels([lab for _, lab, *_ in lines]), SkillDictionary()).profile_document(doc, date(2026, 12, 1))
    assert len(p.experiences) == 2
    assert not any("Mots-clés" in e.intitule.valeur for e in p.experiences)


def test_each_stage_is_stored_by_the_cv_hash(tmp_path):
    import json
    doc = doc_of([t for t, *_ in CV])
    for line, (_, _, bullet, bold) in zip(doc.lines, CV):
        line.bullet, line.bold = bullet, bold
    skills = SkillDictionary()
    skills.add("Python", "tech")
    profiler = Profiler(FixedLabels([lab for _, lab, *_ in CV]), skills)
    profiler.store = tmp_path
    p = profiler.profile_document(doc, date(2026, 12, 1))
    folder = tmp_path / doc.source_sha256
    assert sorted(f.name for f in folder.iterdir()) == [f"stage{n}.json" for n in range(1, 6)]
    assert json.loads((folder / "stage5.json").read_text(encoding="utf-8"))["courriel"]["valeur"] == p.courriel.valeur
    assert len(json.loads((folder / "stage2.json").read_text(encoding="utf-8"))["labels"]) == len(doc.lines)


def test_volunteer_roles_are_not_jobs():
    from profileur.segment import volunteer_heading
    assert volunteer_heading("Expérience associative") and volunteer_heading("Leadership & Extracurricular Experience")
    assert not volunteer_heading("Professional Experience") and not volunteer_heading("Expériences professionnelles")
    lines = [("Experience", "SECTION_HEADER", False, 1.0),
             ("Data Engineer | Brightwave\tSep 2023 – Present", "EXPERIENCE", False, 1.0),
             ("Built pipelines in Python", "EXPERIENCE", True, 0.0),
             ("Treasurer, IEEE Student Branch\tJan 2024 – Present", "EXPERIENCE", False, 1.0),
             ("Managed the branch budget", "EXPERIENCE", True, 0.0)]
    doc = doc_of([t for t, *_ in lines])
    for line, (_, _, bullet, bold) in zip(doc.lines, lines):
        line.bullet, line.bold = bullet, bold
    p = Profiler(FixedLabels([lab for _, lab, *_ in lines]), SkillDictionary()).profile_document(doc, date(2026, 12, 1))
    assert [e.intitule.valeur for e in p.experiences] == ["Data Engineer"]
    assert p.mois_experience_total == 40  # Sep 2023 - Dec 2026: the treasurer months are not work


def test_a_volunteer_section_is_never_experience():
    from profileur.segment import volunteer_sections
    doc = doc_of(["Name", "Vie associative", "Trésorier, Club Robotique 2024", "Experience", "Data Engineer 2025"])
    labels = ["CONTACT", "SECTION_HEADER", "EXPERIENCE", "SECTION_HEADER", "EXPERIENCE"]
    assert volunteer_sections(doc, labels) == ["CONTACT", "SECTION_HEADER", "OTHER", "SECTION_HEADER", "EXPERIENCE"]
