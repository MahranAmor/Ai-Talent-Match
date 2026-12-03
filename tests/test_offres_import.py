from datetime import date

from offres.importer import contract, from_apify, language, mask_contacts, place, remote


def row(**kw):
    base = {"jobId": "123", "title": "Data Engineer", "company": "Nexsoft", "location": "Tunis, Tunis, Tunisia",
            "postedDate": "2026-11-30", "employmentType": "Full-time", "industries": "IT Services",
            "url": "https://tn.linkedin.com/jobs/view/123?trk=x",
            "description": "We are looking for a data engineer to join our team. You will build pipelines with Spark."}
    return base | kw


def test_from_apify_fields():
    o = from_apify(row(), date(2026, 12, 2), "data-engineer_tunisia")
    assert (o.offer_id, o.city, o.country, o.contract, o.language) == ("li-123", "Tunis", "Tunisia", "CDI", "en")
    assert o.url == "https://tn.linkedin.com/jobs/view/123" and o.posted_on == date(2026, 11, 30)


def test_recruiter_contacts_masked():
    t = mask_contacts("Envoyez votre CV à rh.jobs@nexsoft.tn ou au +216 71 234 567 avant 2026-12-15.")
    assert "[email]" in t and "[téléphone]" in t and "2026-12-15" in t and "nexsoft.tn" not in t


def test_contract_remote_place_language():
    assert contract("Stage PFE - Data Science", "Internship", "") == "STAGE"
    assert contract("PFE27 - SDV Semantic Event Link H/F", "Full-time", "") == "STAGE"
    assert contract("Process Engineering End-of-Studies Internship", "", "") == "STAGE"
    assert contract("Développeur Java", "Full-time", "Contrat : CDD de 6 mois") == "CDD"
    assert remote("Tunis, Tunisia", "Dev", "Mode de travail hybride, 2 jours sur site") == "hybride"
    assert remote("Remote", "Dev", "") == "teletravail"
    assert place("Grand Tunis Metropolitan Area") == ("Tunis", None)
    assert place("Tunisia") == (None, "Tunisia")
    assert language("Nous recherchons un ingénieur pour rejoindre notre équipe et vous accompagner dans les projets") == "fr"
