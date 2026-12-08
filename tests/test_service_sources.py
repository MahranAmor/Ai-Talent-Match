"""Live offers from outside sources (service/sources.py): kept apart from the frozen corpus, by id and table."""
import json
from datetime import datetime, timedelta

import pytest

from offres.schema import JobOffer
from service import sources, store

DESC = ("Nous recherchons un ou une stagiaire pour un projet de fin d'études en science des données. "
        "Vous développerez des modèles de prévision avec Python et SQL, puis un tableau de bord pour "
        "l'équipe commerciale. Contact : rh.recrutement@example.com ou +216 71 000 000.")


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "APP", tmp_path)
    monkeypatch.setattr(store, "DB", tmp_path / "t.db")
    monkeypatch.setattr(store, "CVS", tmp_path / "cvs")
    store.init()
    return tmp_path


def test_apify_export_is_imported_with_live_ids(db, tmp_path):
    rows = [{"jobId": "4400000001", "url": "https://www.linkedin.com/jobs/view/4400000001/?trk=x", "title": "Data Scientist (PFE)",
             "company": "Acme", "location": "Sfax, Tunisia", "description": DESC, "employmentType": "Internship"},
            {"jobId": "4400000002", "url": "https://x", "title": "Trop court", "description": "court"},
            {"title": "sans identifiant", "description": DESC}]
    f = tmp_path / "export.json"
    f.write_text(json.dumps(rows), encoding="utf-8")
    offers = sources.from_apify_file(f)
    assert len(offers) == 2 and all(o.offer_id.startswith("live-apify-") for o in offers)
    assert sources.add(offers, "apify") == {"added": 1, "replaced": 0, "too_short": 1}
    o = sources.get(offers[0].offer_id)
    assert o.contract == "STAGE" and o.city == "Sfax" and o.url.endswith("/4400000001/")
    assert "@example.com" not in o.description and "[email]" in o.description     # recruiter contact masked
    assert sources.add(offers[:1], "apify")["replaced"] == 1                       # re-import refreshes
    assert sources.counts() == {"apify": 1}


def test_pfe_folder_one_subject_per_file(db, tmp_path):
    d = tmp_path / "book"
    d.mkdir()
    (d / "s1.txt").write_text("PFE : prévision de la demande\n" + DESC, encoding="utf-8")
    (d / "notes.md").write_text("ignored", encoding="utf-8")
    offers = sources.from_folder(d, "Acme")
    assert [o.title for o in offers] == ["PFE : prévision de la demande"]
    assert offers[0].company == "Acme" and offers[0].contract == "STAGE" and offers[0].language == "fr"


def test_france_travail_needs_keys(monkeypatch):
    monkeypatch.delenv("FT_CLIENT_ID", raising=False)
    monkeypatch.delenv("FT_CLIENT_SECRET", raising=False)
    with pytest.raises(SystemExit):
        sources.from_france_travail("data")


def test_live_offers_expire(db):
    o = JobOffer(offer_id="live-pfe-x", source="pfe", url="", scraped_on="2026-12-01", title="PFE", company="Acme",
                 description=DESC)
    sources.add([o], "pfe")
    old = (datetime.now() - timedelta(days=store.LIVE_DAYS + 1)).isoformat(timespec="seconds")
    store.run("UPDATE live_offers SET imported = ?", old)
    store.purge_expired()
    assert sources.counts() == {}
