from candidature.generate import build_prompt, parse_free, parse_schema, render
from candidature.passages import cv_passages, split_sentences
from candidature.schema import Application, GeneratedApplication


def test_cv_passages_join_wrapped_lines_and_drop_contacts():
    text = ("Amine Guesmi\n+216 22 000 107 | amine@example.com\nProfessional Experience\n"
            "Built a multi-agent workflow with LangGraph that extracts criteria from Arabic\nand French tender PDFs.\n"
            "Cut review time per tender from\n3 hours to 40 minutes.")
    ps = [p.text for p in cv_passages(text)]
    assert ps[0] == "Amine Guesmi" and not any("@" in p for p in ps)
    assert "Arabic and French tender PDFs." in ps[2]
    assert ps[-2:] == ["Cut review time per tender from", "3 hours to 40 minutes."]   # short line: not joined
    assert ps == [p.text for p in cv_passages(text)]


def test_split_sentences():
    assert split_sentences("J'ai 3 ans d'expérience. Je maîtrise Python ! Vers 2027 ?") == [
        "J'ai 3 ans d'expérience.", "Je maîtrise Python !", "Vers 2027 ?"]
    assert split_sentences("Version 2.5 of the tool.") == ["Version 2.5 of the tool."]


FREE = """## Résumé
Ingénieur data. Spécialiste des pipelines.
## Expériences
### Data Engineer — Acme
- Construit des pipelines Spark.
- Réduit les coûts.
### Projet — RAG
- Indexé 2 000 offres.
## Lettre
Votre offre m'intéresse. Elle correspond à mon parcours.

J'ai construit des pipelines.

Je suis disponible en février.
"""


def test_parse_free():
    units, ok = parse_free(FREE)
    assert ok
    assert [u.section for u in units].count("resume") == 2
    assert [(u.group, u.texte) for u in units if u.section == "experience"][-1] == (1, "Indexé 2 000 offres.")
    assert [u.group for u in units if u.section == "lettre"] == [0, 0, 1, 2]


def test_parse_free_missing_section():
    units, ok = parse_free("## Résumé\nBonjour.")
    assert not ok and len(units) == 1


def test_parse_schema_and_render():
    g = GeneratedApplication.model_validate({
        "resume": [{"texte": "Data engineer.", "sources": ["P2"]}],
        "experiences": [{"intitule": "Acme", "puces": [{"texte": "Built pipelines.", "sources": ["P5"]}]}],
        "lettre": [{"phrases": [{"texte": "I built pipelines.", "sources": []}]}]})
    units, ok = parse_schema(g.model_dump_json())
    assert ok and [u.sources for u in units] == [["P2"], ["P5"], []]
    assert parse_schema("not json") == ([], False)
    app = Application(app_id="x", condition="rag_schema", lang="en", offer_id="li-1", units=units)
    app.units[1].removed = True
    text = render(app, "A. B.")
    assert "Built pipelines." not in text and text.startswith("## Summary") and "Dear Hiring Manager," in text


def test_build_prompt_conditions():
    job = {"offer_text": "Data Engineer — Acme", "digest": "- Compétences : Python", "cv_text": "FULL CV",
           "cv_passages": [{"pid": "P1", "text": "Ali", "source": "cv"}, {"pid": "P2", "text": "Spark", "source": "cv"}],
           "rag": ["P2"], "lang": "fr", "missing": ["Kafka"]}
    assert "FULL CV" in build_prompt(job, "cv_free")
    rag = build_prompt(job, "rag_schema")
    assert "[P2] Spark" in rag and "[P1]" not in rag and "Kafka" in rag and '"sources"' in rag
    assert "- Compétences : Python" in build_prompt(job, "profile_free")


def test_parse_free_drops_letter_frame():
    from candidature.generate import parse_free
    raw = ("## Résumé\nData engineer.\n## Expériences\n### A\n- Built X.\n## Lettre\nDear Hiring Manager,\n\n"
           "I built X at A.\n\nThank you for considering my application.\n\nBest regards, Jane Doe")
    units, ok = parse_free(raw)
    assert ok and [u.texte for u in units if u.section == "lettre"] == ["I built X at A."]


def test_cv_blocks_and_block_selection():
    from candidature.passages import select_blocks
    text = ("Ali Ben\nData engineer\nExpérience professionnelle\nAcme — Stagiaire data Juil. 2026 – Août 2026\n"
            "Built a CDC pipeline with Debezium, latency under 2 minutes, coverage 58 % to 81\n%.\n"
            "Beta — Stagiaire web Juil. 2025 – Août 2025\nBuilt a React app.\nProjets\nLakehouse Janv. 2026 – Mai 2026\n"
            "Projet personnel\nPySpark ingestion.\nCompétences\nPython, SQL")
    ps = cv_passages(text)
    by = {p.text: p for p in ps}
    assert ps[4].text.endswith("81%.") and by["Built a React app."].ctx.startswith("Beta")
    assert by["Projet personnel"].block == by["PySpark ingestion."].block == by["Lakehouse Janv. 2026 – Mai 2026"].block
    assert by["Built a React app."].premise().startswith("Beta — Stagiaire web")
    sims = [0.0] * len(ps)
    sims[4] = 0.9                                     # the Acme bullet
    keep = select_blocks(ps, sims, max_lines=4)
    assert keep == ["P1", "P2", "P4", "P5"]           # headline block + the whole Acme block, nothing else fits


def test_qualifier_rule():
    from candidature.rules import qualifier_flags
    cv = "Développé une API REST en Go. Expert Python certifié."
    assert qualifier_flags("J'ai une expertise en Go.", cv) == ["expertise"]
    assert qualifier_flags("Expert Python, j'ai développé une API REST.", cv) == []     # the CV says it
    assert qualifier_flags("I have a strong background in Go and ensured robust APIs.", cv) == ["robust", "strong background"]
