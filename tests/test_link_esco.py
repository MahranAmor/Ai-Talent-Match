"""Stage 4 tests with a tiny ESCO and a fake encoder, so no model is needed."""
import json

import numpy as np

from profileur.link_esco import EscoLinker

ESCO = [
    {"uri": "u:python", "label_en": "Python (computer programming)", "label_fr": "Python", "alt_en": ["Python"], "alt_fr": []},
    {"uri": "u:ml", "label_en": "machine learning", "label_fr": "apprentissage automatique", "alt_en": ["ML"], "alt_fr": []},
    {"uri": "u:team", "label_en": "work in teams", "label_fr": "travailler en équipe", "alt_en": ["teamwork"], "alt_fr": []},
]
# Fake 3-d embeddings: one axis per concept; a text points to the concept whose words it contains
AXES = {"python": 0, "machine": 1, "learning": 1, "apprentissage": 1, "ml": 1, "team": 2, "teams": 2, "équipe": 2,
        "teamwork": 2}


def fake_encode(self, texts, query, batch=128, progress=False):
    out = []
    for t in texts:
        v = np.full(3, 0.05, dtype=np.float32)
        for word in t.lower().replace("query: ", "").replace("passage: ", "").replace("(", " ").split():
            if word in AXES:
                v[AXES[word]] += 1.0
        out.append(v / np.linalg.norm(v))
    return np.array(out, dtype=np.float32)


def linker(tmp_path, monkeypatch, threshold=None):
    path = tmp_path / "esco.jsonl"
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in ESCO), encoding="utf-8")
    monkeypatch.setattr(EscoLinker, "_encode", fake_encode)
    l = EscoLinker(path, tmp_path, threshold=threshold)
    l.build_index()
    return l


def test_exact_match_on_any_label_and_language(tmp_path, monkeypatch):
    l = linker(tmp_path, monkeypatch)
    results = l.link(["Python", "Apprentissage automatique", "TEAMWORK"])
    assert [(r.esco_uri, r.method) for r in results] == [("u:python", "exact"), ("u:ml", "exact"), ("u:team", "exact")]


def test_dense_match_scores_a_concept_by_its_best_label(tmp_path, monkeypatch):
    l = linker(tmp_path, monkeypatch)
    (r,) = l.link(["deep machine learning models"])
    assert r.method == "dense" and r.esco_uri == "u:ml" and r.candidates[0].uri == "u:ml"


def test_low_similarity_is_not_in_esco(tmp_path, monkeypatch):
    l = linker(tmp_path, monkeypatch, threshold=0.9)
    (r,) = l.link(["Kubernetes operators"])  # no word of any concept
    assert r.method == "nil" and r.hors_taxonomie and r.esco_uri is None
    assert r.candidates  # the closest concepts stay available for review


SHARED = [
    {"uri": "u:dbms", "label_en": "database management systems", "label_fr": "systèmes de gestion de base de données",
     "alt_en": ["SQL"], "alt_fr": ["Microsoft SQL Server"]},
    {"uri": "u:sqlserver", "label_en": "SQL Server", "label_fr": "SQL Server", "alt_en": ["Microsoft SQL Server"], "alt_fr": []},
    {"uri": "u:sql", "label_en": "SQL", "label_fr": "SQL", "alt_en": [], "alt_fr": []},
    {"uri": "u:ocr", "label_en": "optical character recognition software", "label_fr": "logiciel de reconnaissance optique",
     "alt_en": [], "alt_fr": ["ROC"]},
    {"uri": "u:w3c", "label_en": "World Wide Web Consortium standards", "label_fr": "normes W3C", "alt_en": [], "alt_fr": ["HTML"]},
    {"uri": "u:web", "label_en": "web programming", "label_fr": "programmation web", "alt_en": [], "alt_fr": ["HTML"]},
]


def shared_linker(tmp_path, monkeypatch):
    path = tmp_path / "esco.jsonl"
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in SHARED), encoding="utf-8")
    axes = {"html": 0, "programming": 0, "sql": 1, "server": 1, "roc": 2}

    def encode(self, texts, query, batch=128, progress=False):
        out = []
        for t in texts:
            v = np.full(3, 0.05, dtype=np.float32)
            for w in t.lower().replace("query: ", "").replace("passage: ", "").split():
                if w in axes:
                    v[axes[w]] += 1.0
            out.append(v / np.linalg.norm(v))
        return np.array(out, dtype=np.float32)

    monkeypatch.setattr(EscoLinker, "_encode", encode)
    l = EscoLinker(path, tmp_path)
    l.build_index()
    return l


def test_shared_label_prefers_preferred_then_english_alternative(tmp_path, monkeypatch):
    l = shared_linker(tmp_path, monkeypatch)
    uris = [r.esco_uri for r in l.link(["SQL", "Microsoft SQL Server"])]
    assert uris == ["u:sql", "u:sqlserver"]


def test_shared_label_tie_goes_to_the_closest_preferred_label(tmp_path, monkeypatch):
    l = shared_linker(tmp_path, monkeypatch)
    (r,) = l.link(["HTML"])
    assert r.method == "exact" and r.esco_uri == "u:web"


def test_french_alternative_acronym_still_matches(tmp_path, monkeypatch):
    l = shared_linker(tmp_path, monkeypatch)  # ESCO stores English acronyms (GIT, XML) as French labels too
    (r,) = l.link(["ROC"])
    assert r.method == "exact" and r.esco_uri == "u:ocr"


def test_index_is_cached(tmp_path, monkeypatch):
    l = linker(tmp_path, monkeypatch)
    assert l.cache.exists()
    again = EscoLinker(tmp_path / "esco.jsonl", tmp_path)
    assert again.embeddings is not None and again.embeddings.shape == l.embeddings.shape


class FakeCrossEncoder:
    """Scores 1.0 when the concept text names teams, 0.0 otherwise."""

    def predict(self, pairs, batch_size=32):
        return [1.0 if "team" in doc else 0.0 for _, doc in pairs]


def test_reranker_can_overturn_the_dense_order_and_feeds_the_threshold(tmp_path, monkeypatch):
    l = linker(tmp_path, monkeypatch, threshold=0.5)
    l.reranker_name, l.rerank_alpha, l._reranker = "fake", 0.6, FakeCrossEncoder()
    (r,) = l.link(["deep machine learning models"])  # dense prefers machine learning
    assert r.method == "rerank" and r.esco_uri == "u:team"
    assert l.link(["Python"])[0].method == "exact"  # exact matches are not reranked
    l._reranker.predict = lambda pairs, batch_size=32: [0.0] * len(pairs)
    (r,) = l.link(["deep machine learning models"])
    assert r.method == "nil"  # 0.4 * similarity stays under the threshold
