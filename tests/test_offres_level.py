from offres.level import candidate_level, offer_level, rerank, years_asked
from offres.schema import JobOffer


def offer(title, description="", contract="CDI", seniority=None):
    return JobOffer(offer_id="li-1", source="linkedin", url="https://x", scraped_on="2026-12-02", title=title,
                    company="ACME", description=description, contract=contract, seniority=seniority)


def test_years_asked():
    assert years_asked("Vous justifiez de 3 à 5 ans d'expérience en Java") == 3
    assert years_asked("at least 4 years of experience with Python") == 4
    assert years_asked("5+ years experience building APIs") == 5
    assert years_asked("Créée en 2010, notre société compte 200 salariés") is None


def test_offer_level():
    assert offer_level(offer("Stage PFE - Data", contract="STAGE")) == "stage"
    assert offer_level(offer("Senior Data Engineer")) == "senior"
    assert offer_level(offer("Développeur Java Junior")) == "junior"
    assert offer_level(offer("Data Engineer", "Expérience de 6 ans minimum.")) == "senior"
    assert offer_level(offer("Data Engineer", "1 an d'expérience")) == "junior"
    assert offer_level(offer("Data Engineer", seniority="Entry level")) == "junior"
    assert offer_level(offer("Data Engineer")) == "mid"


def test_candidate_level_and_rerank():
    assert candidate_level(0, True) == "stage"
    assert [candidate_level(m, False) for m in (None, 12, 40, 120)] == ["junior", "junior", "mid", "senior"]
    hits = [("a", 1.0), ("b", 0.9), ("c", 0.8)]
    out = [o for o, _ in rerank(hits, {"a": "senior", "b": "junior", "c": "junior"}, "junior")]
    assert out == ["b", "c", "a"]  # same order inside a level, nothing dropped
