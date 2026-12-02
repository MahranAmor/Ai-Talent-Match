from datetime import date

import pytest
from pydantic import ValidationError

from profileur.schema import (
    CandidateProfile, DateExtraite, Education, Experience, Extrait, Palier, Precision, Skill, Span,
    check_invariants,
)

TEXT = (
    "Amina Benali\n"
    "amina@example.com\n"
    "Data Analyst, Acme, mars 2021 - 2023\n"
    "Analyse des ventes avec Python\n"
    "Master Data Science, 2020\n"
    "Competences : Python, SQL\n"
)
REFERENCE = date(2026, 11, 7)


def span(text: str) -> Span:
    start = TEXT.index(text)
    return Span(start=start, end=start + len(text), text=text)


def extrait(text: str) -> Extrait[str]:
    return Extrait[str](valeur=text, span=span(text))


def month(year: int, m: int, text: str) -> DateExtraite:
    return DateExtraite(valeur=date(year, m, 1), precision=Precision.MOIS, span=span(text))


def year(y: int, text: str) -> DateExtraite:
    return DateExtraite(valeur=date(y, 1, 1), precision=Precision.ANNEE, span=span(text))


def experience(debut: DateExtraite | None, fin: DateExtraite | None, en_cours: bool = False) -> Experience:
    return Experience(
        intitule=extrait("Data Analyst"), employeur=extrait("Acme"), debut=debut, fin=fin,
        en_cours=en_cours, span=span("Data Analyst, Acme, mars 2021 - 2023"),
    )


@pytest.fixture
def profile() -> CandidateProfile:
    return CandidateProfile(
        nom=extrait("Amina Benali"),
        courriel=extrait("amina@example.com"),
        experiences=[experience(month(2021, 3, "mars 2021"), year(2023, "2023"))],
        formations=[Education(
            diplome=extrait("Master Data Science"), fin=year(2020, "2020"),
            span=span("Master Data Science, 2020"),
        )],
        competences=[Skill(
            libelle_brut="Python", palier=Palier.DEMONTRE,
            spans=[span("Python")], justifications=[span("Analyse des ventes avec Python")],
        )],
        source_sha256="0" * 64,
        texte_normalise=TEXT,
        version_pipeline="0.1.0",
        date_reference=REFERENCE,
    )


def test_valid_profile_has_no_violation(profile):
    assert check_invariants(profile) == []


def test_profile_survives_a_json_round_trip(profile):
    assert CandidateProfile.model_validate_json(profile.model_dump_json()) == profile


@pytest.mark.parametrize("field", ["nom", "courriel"])
def test_shifted_top_level_span_is_caught(profile, field):
    getattr(profile, field).span.start += 1
    assert any("does not match" in e for e in check_invariants(profile))


def test_shifted_span_in_nested_field_is_caught(profile):
    profile.experiences[0].employeur.span.end += 1
    assert any("does not match" in e for e in check_invariants(profile))


def test_shifted_justification_is_caught(profile):
    profile.competences[0].justifications[0].start += 1
    assert any("does not match" in e for e in check_invariants(profile))


def test_end_before_start_is_caught(profile):
    profile.experiences[0] = experience(year(2023, "2023"), month(2021, 3, "mars 2021"))
    assert any("end before start" in e for e in check_invariants(profile))


def test_year_and_month_in_the_same_year_are_not_reversed(profile):
    profile.experiences[0] = experience(month(2023, 3, "mars 2021"), year(2023, "2023"))
    assert check_invariants(profile) == []


def test_future_date_is_caught(profile):
    profile.experiences[0] = experience(year(2023, "2023"), year(2030, "2023"))
    assert any("future date" in e for e in check_invariants(profile))


def test_future_date_is_allowed_on_an_ongoing_period(profile):
    profile.experiences[0] = experience(year(2023, "2023"), year(2030, "2023"), en_cours=True)
    assert check_invariants(profile) == []


def test_current_month_is_not_future(profile):
    profile.experiences[0] = experience(month(2026, 11, "mars 2021"), None)
    assert check_invariants(profile) == []


def test_blank_justification_is_caught(profile):
    start = TEXT.index("\n")
    profile.competences[0].justifications = [Span(start=start, end=start + 1, text="\n")]
    assert any("empty justification" in e for e in check_invariants(profile))


def test_skill_without_justification_is_rejected():
    with pytest.raises(ValidationError):
        Skill(libelle_brut="Python", palier=Palier.DECLARE, spans=[span("Python")], justifications=[])


def test_empty_span_is_rejected():
    with pytest.raises(ValidationError):
        Span(start=3, end=3, text="")
