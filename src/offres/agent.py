"""A2 agent (LangGraph): rewrite the profile query, retrieve, self-critique, retry at most twice.

rewrite  : the local LLM turns the profile text into 3 short search queries (FR and EN job titles
           and key skills), so that a French CV finds English offers and the reverse.
retrieve : hybrid search for each query, fused by reciprocal rank (RRF) with the profile query.
critique : the LLM reads the top-10 titles against the profile; if fewer than 6 fit, it proposes
           corrected queries and the graph goes back to retrieve (max 2 rounds), else it stops.
The LLM never ranks or drops offers itself: it only writes queries, so a bad answer costs recall,
not invented results. Any LLM failure falls back to the profile query alone.
"""
from __future__ import annotations

import json
import urllib.request
from typing import TypedDict

from langgraph.graph import END, StateGraph

from .index import search
from .schema import SearchFilters

OLLAMA = "http://localhost:11434/api/chat"
MODEL = "qwen2.5:7b"
RRF_K = 60

REWRITE = """<profil>
{profile}
</profil>
<consignes>
Écris 3 requêtes de recherche d'offres d'emploi pour ce candidat. Chaque requête contient un intitulé de poste
visé et 3 à 6 compétences clés du profil, sur une seule ligne de texte. Mets au moins une requête en
anglais et une en français.
Exemple de forme : {{"queries": ["Data Engineer Spark Airflow SQL", "Ingénieur données Spark Kafka Python", "..."]}}
Réponds en JSON avec exactement cette forme : une liste de chaînes de caractères.
</consignes>"""

CRITIQUE = """<profil>
{profile}
</profil>
<offres>
{offers}
</offres>
<consignes>
Pour chaque offre numérotée, dis si elle correspond au métier et au niveau du candidat (true/false).
Si moins de 6 correspondent, écris 3 nouvelles requêtes de recherche qui corrigent le problème (métier
mal visé, compétence trop générale, mauvaise langue). Une requête est un intitulé de poste suivi de
compétences, sans phrase ni conseil, par exemple "Développeur Vue.js TypeScript Symfony".
Sinon, laisse la liste vide.
Réponds en JSON : {{"fits": [true, false, ...], "queries": ["...", "...", "..."]}}
</consignes>"""


def as_queries(items, n: int = 3) -> list[str]:
    """Search strings from the LLM answer. Small models sometimes return objects such as
    {"job_title": .., "skills": [..]} instead of strings: their values are joined into one line."""
    def flat(x):
        if isinstance(x, str):
            return x
        if isinstance(x, dict):
            return " ".join(flat(v) for v in x.values())
        if isinstance(x, list):
            return " ".join(flat(v) for v in x)
        return ""
    out = [" ".join(flat(x).split()) for x in (items if isinstance(items, list) else [])]
    return [q for q in out if q][:n]


class State(TypedDict, total=False):
    profile: str
    filters: SearchFilters | None
    queries: list[str]
    ranked: list[tuple[str, float]]
    rounds: int
    trace: list[dict]


def ask(prompt: str, model: str = MODEL, timeout: int = 120) -> dict:
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "format": "json", "stream": False,
            "options": {"temperature": 0, "seed": 7}}
    req = urllib.request.Request(OLLAMA, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(json.load(r)["message"]["content"])


def build(qc, enc, titles: dict[str, str], k: int = 50, model: str = MODEL, max_rounds: int = 2):
    """titles: offer_id -> "title — company", shown to the critique step."""

    def rewrite(s: State) -> State:
        try:
            q = as_queries(ask(REWRITE.format(profile=s["profile"]), model).get("queries"))
        except Exception as e:  # noqa: BLE001 - any LLM failure: the profile query alone
            q = []
            s.setdefault("trace", []).append({"step": "rewrite", "error": repr(e)})
        return {"queries": q, "rounds": 0, "trace": s.get("trace", []) + [{"step": "rewrite", "queries": q}]}

    def retrieve(s: State) -> State:
        fused: dict[str, float] = {}
        for q in [s["profile"]] + s.get("queries", []):
            for rank, (oid, _) in enumerate(search(qc, enc, q, s.get("filters"), k=200)):
                fused[oid] = fused.get(oid, 0.0) + 1.0 / (RRF_K + rank + 1)
        ranked = sorted(fused.items(), key=lambda x: -x[1])[:k]
        return {"ranked": ranked, "trace": s["trace"] + [{"step": "retrieve", "top10": [o for o, _ in ranked[:10]]}]}

    def critique(s: State) -> State:
        top = [titles[o] for o, _ in s["ranked"][:10]]
        try:
            a = ask(CRITIQUE.format(profile=s["profile"], offers="\n".join(f"{i + 1}. {t}" for i, t in enumerate(top))), model)
            fits = [bool(x) for x in a.get("fits", [])][:len(top)]
            new = as_queries(a.get("queries"))
        except Exception as e:  # noqa: BLE001
            fits, new = [], []
            s["trace"].append({"step": "critique", "error": repr(e)})
        retry = len(fits) == len(top) and sum(fits) < 6 and bool(new)
        return {"queries": new if retry else s["queries"], "rounds": s["rounds"] + (1 if retry else 0),
                "trace": s["trace"] + [{"step": "critique", "fits": sum(fits), "retry": retry, "queries": new}]}

    def again(s: State) -> str:
        last = s["trace"][-1]
        return "retrieve" if last.get("retry") and s["rounds"] <= max_rounds else END

    g = StateGraph(State)
    g.add_node("rewrite", rewrite)
    g.add_node("retrieve", retrieve)
    g.add_node("critique", critique)
    g.set_entry_point("rewrite")
    g.add_edge("rewrite", "retrieve")
    g.add_edge("retrieve", "critique")
    g.add_conditional_edges("critique", again, {"retrieve": "retrieve", END: END})
    return g.compile()
