"""A4 jobs (docs/annotation-a4.md): one (profile, offer) pair per application -> data/a4/jobs.json.

Dev: the 28 dev profiles with their first offer from A2's default pre-selection. Test: the 72 test
profiles with their first offer, and 28 of them (seed 2026) with their second. Each job carries the
CV passages, the offer passages, the A3 skill gaps and the RAG selection: whole CV blocks (an experience,
project, degree or section with its heading), ranked by their best line's BGE-M3 similarity to the offer's
missions and profile, up to 24 lines, plus the headline block, in CV order. Whole blocks keep each fact
with its employer (dev, 2026-12-03: single lines made the model move facts between employers).
"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA  # noqa: E402
from candidature.passages import cv_passages, offer_passages, profile_digest, select_blocks  # noqa: E402
from candidature.schema import Passage  # noqa: E402
from offres.features import skill_gaps  # noqa: E402
from offres.importer import load_corpus  # noqa: E402
from offres.preselect import Preselector  # noqa: E402
from offres.schema import SearchFilters  # noqa: E402
from offres.sections import split_sections  # noqa: E402
from profileur.entities import SkillDictionary  # noqa: E402
from profileur.schema import CandidateProfile  # noqa: E402

OUT = DATA / "a4"
RAG_LINES = 24


def offer_text(o) -> str:
    head = f"{o.title} — {o.company} ({', '.join(x for x in (o.city, o.country, o.contract) if x)})"
    return head + "\n" + o.description[:3500]


def main():
    offers = load_corpus(DATA / "offers" / "corpus_2026-12-02.jsonl")
    byid = {o.offer_id: o for o in offers}
    pre = Preselector(offers)
    queries = json.loads((DATA / "offers" / "eval" / "queries.json").read_text(encoding="utf-8"))["queries"]
    skills = SkillDictionary.load(DATA / "models" / "skills.json")
    test_q = [q for q in queries if q["split"] == "test"]
    second = set(random.Random(2026).sample([q["qid"] for q in test_q], 28))
    jobs = []
    for q in queries:
        p = CandidateProfile.model_validate_json((DATA / "offers" / "eval" / "profiles" / f"{q['qid']}.json").read_text(encoding="utf-8"))
        f = SearchFilters(**q["filters"])
        ranked = pre(q["query"], f, p.mois_experience_total, f.contracts == ["STAGE"], k=5)
        ranks = [1] + ([2] if q["split"] == "test" and q["qid"] in second else [])
        for r in ranks:
            o = byid[ranked[r - 1][0]]
            matched, missing = skill_gaps(skills, p, o)
            lang = o.language if o.language in ("fr", "en") else q["cv_lang"]
            jobs.append({"app_id": f"{'D' if q['split'] == 'dev' else 'T'}-{q['qid']}-{r}", "split": q["split"],
                         "qid": q["qid"], "offer_id": o.offer_id, "offer_rank": r, "lang": lang, "cv_lang": q["cv_lang"],
                         "domain": q["domain"], "name": p.nom.valeur if p.nom else "",
                         "matched": matched, "missing": missing, "offer_text": offer_text(o),
                         "cv_text": "\n".join(x.text for x in cv_passages(p.texte_normalise)),
                         "cv_passages": [x.model_dump() for x in cv_passages(p.texte_normalise)],
                         "offer_passages": [x.model_dump() for x in offer_passages(o.title, o.company, o.description)],
                         "digest": profile_digest(p),
                         "offer_focus": o.title + "\n" + "\n".join(v for k, v in split_sections(o.description) if k in ("missions", "profil"))})
    from offres.encode import BgeM3
    enc = BgeM3()
    for j in jobs:
        vec, _ = enc.encode([j["offer_focus"][:4000]] + [x["text"] for x in j["cv_passages"]])
        sims = [sum(a * b for a, b in zip(vec[0], v)) for v in vec[1:]]
        j["rag"] = select_blocks([Passage(**x) for x in j["cv_passages"]], sims, max_lines=RAG_LINES)
        del j["offer_focus"]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "jobs.json").write_text(json.dumps({"jobs": jobs}, ensure_ascii=False, indent=1), encoding="utf-8")
    n = {s: sum(j["split"] == s for j in jobs) for s in ("dev", "test")}
    print(n, "offer languages:", {lang: sum(j["lang"] == lang for j in jobs) for lang in ("fr", "en")})


if __name__ == "__main__":
    main()
