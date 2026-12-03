from datetime import date

from offres.schema import JobOffer
from offres.sections import chunk_offer, heading_section, split_sections

TEXT = """À propos de nous
Nexsoft est une société de conseil en données.
Vos missions
Concevoir des pipelines Spark.
Déployer les modèles en production.
Profil recherché
Diplôme d'ingénieur, 2 ans d'expérience en Python.
Soft skills
Esprit d'équipe.
Ce que nous offrons
Mode de travail hybride, assurance groupe."""


def test_heading_section():
    assert heading_section("Profil recherché") == "profil"
    assert heading_section("Key Responsibilities") == "missions"
    assert heading_section("About the role") == "missions"
    assert heading_section("What we offer") == "conditions"
    assert heading_section("Nous recherchons un profil autonome et rigoureux pour notre équipe.") is None


def test_split_and_chunk():
    secs = dict(split_sections(TEXT))
    assert set(secs) == {"entreprise", "missions", "profil", "conditions"}
    assert "Esprit d'équipe" in secs["profil"] and "Spark" in secs["missions"]
    o = JobOffer(offer_id="li-1", url="u", scraped_on=date(2026, 12, 2), title="Data Engineer", company="Nexsoft",
                 city="Tunis", description=TEXT)
    chunks = chunk_offer(o)
    assert len(chunks) == 4 and all(c.text.startswith("Data Engineer — Nexsoft (Tunis)\n") for c in chunks)


def test_agent_queries_accept_objects():
    from offres.agent import as_queries
    assert as_queries(["Data Engineer Spark", "  "]) == ["Data Engineer Spark"]
    assert as_queries([{"job_title": "UI Developer", "skills": ["Vue 3", "Nuxt 3"]}]) == ["UI Developer Vue 3 Nuxt 3"]
    assert as_queries(None) == []
