"""Level 3 skill cleaning (profileur.ner.skill_filter), with hand-made spans instead of a model."""
from profileur.entities import Entity, EntityType
from profileur.ner import skill_filter
from tests.test_entities import doc_of


def run(lines, words):
    doc = doc_of(lines)
    spans = []
    for w in words:
        start = doc.text.index(w)
        spans.append(Entity(type=EntityType.SKILL, start=start, end=start + len(w), text=w, level=3, method="ner"))
    out = skill_filter(spans, doc)
    assert all(doc.text[e.start:e.end] == e.text for e in out)
    return [e.text for e in out]


def test_a_name_followed_by_a_score_is_a_metric():
    assert run(["CatBoost (ROC-AUC 0,7964 ; F1 0,7086), Accuracy 99,3 %, Python 3.11"],
               ["CatBoost", "ROC-AUC", "F1", "Accuracy", "Python"]) == ["CatBoost", "Python"]


def test_a_skill_in_a_dated_project_title_is_kept():
    assert run(["Distributed Rate Limiter in Rust Feb. 2026 - May 2026"], ["Rust"]) == ["Rust"]


def test_a_cut_name_is_extended():
    found = run(["Stack: Python, Dense Retrieval, Multi-Task Learning, (Retrieval-Augmented Generation) et IA générative"],
                ["Retrieval", "Learning", "Generation", "générative"])
    assert found == ["Dense Retrieval", "Multi-Task Learning", "Retrieval-Augmented Generation", "IA générative"]


def test_a_name_filling_a_header_piece_is_not_a_skill():
    from profileur.ner import header_name_filter
    doc = doc_of(["PaperPilot | In progress Oct 2026 - Present", "Distributed Rate Limiter in Rust Feb. 2026 - May 2026",
                  "Stack: Python, Rust, Docker"])
    doc.lines[0].bold = doc.lines[1].bold = 1.0
    spans = []
    for w, n in (("PaperPilot", 0), ("Rust", 0), ("Python", 0), ("Rust", 1)):
        start = [i for i in range(len(doc.text)) if doc.text.startswith(w, i)][n]
        spans.append(Entity(type=EntityType.SKILL, start=start, end=start + len(w), text=w, level=3, method="ner"))
    kept = header_name_filter(spans, doc, ["PROJECT"] * 3)
    assert [(e.text, e.start) for e in kept] == [(e.text, e.start) for e in spans[1:]]


def test_no_extension_over_a_comma_a_lower_case_word_an_acronym_or_the_first_word():
    assert run(["Built Docker images with PyTorch, Flask, CRDT Yjs and WAN MPLS"],
               ["Docker", "PyTorch", "Flask", "Yjs", "MPLS"]) == ["Docker", "PyTorch", "Flask", "Yjs", "MPLS"]


def test_edges_suffixes_and_function_words():
    found = run(['Conception du modèle "Data Vault" avec un module YOLOv8-based', "traitement de données et .NET"],
                ['Data Vault"', "YOLOv8-based", "de données", ".NET"])
    assert found == ["Data Vault", "YOLOv8", "traitement de données", ".NET"]


def test_event_acronyms_and_introduced_names_are_dropped():
    from profileur.ner import name_filter
    doc = doc_of(["ranked fourth at the IEEE TRYP 13 PES & YP Technical Challenge with Python",
                  "Projet : Workflow Maturity Scoring System (WMSS)",
                  "Built CodeAtlas, a LangGraph multi-agent system",
                  "Mots-clés : CodeAtlas, LangGraph"])
    spans = []
    for w, n in (("TRYP 13", 0), ("YP", 1), ("Python", 0), ("Workflow Maturity Scoring System", 0),
                 ("CodeAtlas", 0), ("LangGraph", 0), ("CodeAtlas", 1), ("LangGraph", 1)):
        start = [i for i in range(len(doc.text)) if doc.text.startswith(w, i)][n]
        spans.append(Entity(type=EntityType.SKILL, start=start, end=start + len(w), text=w, level=3, method="ner"))
    assert [e.text for e in name_filter(spans, doc)] == ["Python", "LangGraph", "LangGraph"]
