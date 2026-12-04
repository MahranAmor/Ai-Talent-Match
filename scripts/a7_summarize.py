"""A7 explanations and summaries for the top 5 applicants of each offer (docs/annotation-a7.md).

  python scripts/a7_summarize.py --set dev

Explanation: required skills found / missing and the level gap, from the A3 features (no generation).
Summary: 2-3 sentences from the applicant's CV blocks closest to the offer (A4 retrieval), JSON with
sources, then the A4 NLI verifier; unsupported sentences are dropped. One GPU at a time: BGE-M3 for the
retrieval, then Qwen (Ollama), then the verifier.
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from a4_build import RAG_LINES  # noqa: E402
from a7_screen import OUT, pairs  # noqa: E402
from autolabel import DATA  # noqa: E402

from candidature.generate import LANG, chat, passages_block, require_ollama_gpu, unload  # noqa: E402
from candidature.passages import cv_passages, select_blocks  # noqa: E402
from candidature.schema import Passage, Sentence, Unit  # noqa: E402
from offres.features import skill_gaps  # noqa: E402
from offres.importer import load_corpus  # noqa: E402
from offres.sections import split_sections  # noqa: E402
from profileur.entities import SkillDictionary  # noqa: E402
from profileur.schema import CandidateProfile  # noqa: E402

PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "a7" / "summary.txt"
SCHEMA = {"type": "object", "required": ["phrases"],
          "properties": {"phrases": {"type": "array", "items": Sentence.model_json_schema()}}}
TOP = 5


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="dev", choices=["dev", "test"])
    ap.add_argument("--confirm", action="store_true")
    a = ap.parse_args()
    if a.set == "test" and not a.confirm:
        sys.exit("The A7 test is run once, after the user's go: add --confirm.")
    rows = json.loads((OUT / f"features_{a.set}.json").read_text(encoding="utf-8"))["rows"]
    offers = {o.offer_id: o for o in load_corpus(DATA / "offers" / "corpus_2026-12-02.jsonl")}
    skills = SkillDictionary.load(DATA / "models" / "skills.json")
    by = {}
    for r in rows:
        by.setdefault(r["offer_id"], []).append(r)
    jobs = []
    for oid, rs in by.items():
        o = offers[oid]
        focus = o.title + "\n" + "\n".join(v for k, v in split_sections(o.description) if k in ("missions", "profil"))
        for rank, r in enumerate(sorted(rs, key=lambda r: -r["a7"]), 1):
            p = CandidateProfile.model_validate_json((DATA / "offers" / "eval" / "profiles" / f"{r['qid']}.json").read_text(encoding="utf-8"))
            matched, missing = skill_gaps(skills, p, o)
            job = {"offer_id": oid, "qid": r["qid"], "rank": rank, "score": r["a7"], "lang": o.language,
                   "explanation": {"offer_skills_found": matched, "required_skills_missing": missing,
                                   "level_gap": r["level_gap"], "years_gap": r["years_gap"]}}
            if rank <= TOP:
                name = (p.nom.valeur if p.nom else "") or ""
                # blind screening (spec 7.4): the name line never reaches the model
                job["cv_passages"] = [x.model_dump() for x in cv_passages(p.texte_normalise)
                                      if not (name and x.text.strip().lower() == name.strip().lower())]
                job["focus"] = focus[:4000]
                job["offer_text"] = focus[:2500]
            jobs.append(job)
    todo = [j for j in jobs if "cv_passages" in j]

    from offres.encode import BgeM3
    enc = BgeM3()
    for j in todo:
        vec, _ = enc.encode([j["focus"]] + [x["text"] for x in j["cv_passages"]])
        sims = [sum(x * y for x, y in zip(vec[0], v)) for v in vec[1:]]
        j["rag"] = select_blocks([Passage(**x) for x in j["cv_passages"]], sims, max_lines=RAG_LINES)
        del j["focus"]
    del enc

    require_ollama_gpu()
    tmpl = PROMPT.read_text(encoding="utf-8")
    for j in todo:
        ev = passages_block([Passage(**x) for x in j["cv_passages"] if x["pid"] in j["rag"]])
        t0 = time.time()
        raw = chat(tmpl.format(offer=j["offer_text"], evidence=ev, lang_name=LANG[j["lang"]]), schema=SCHEMA)
        try:
            j["units"] = [Unit(section="resume", texte=s["texte"], sources=s.get("sources", [])).model_dump()
                          for s in json.loads(raw)["phrases"] if s.get("texte", "").strip()]
        except Exception:
            j["units"] = []
        j["seconds"] = round(time.time() - t0, 1)
        print(j["offer_id"], j["rank"], len(j["units"]), "sentences", flush=True)
    unload()

    from candidature.verify import Verifier
    v = Verifier()
    for j in todo:
        units = [Unit(**u) for u in j["units"]]
        v.check(units, [Passage(**x) for x in j["cv_passages"]], [])
        j["units"] = [u.model_dump() for u in units]
        j["summary"] = " ".join(u.texte for u in units if u.supported)
        del j["offer_text"]
    v.release()
    (OUT / f"summaries_{a.set}.json").write_text(json.dumps({"jobs": jobs}, ensure_ascii=False, indent=1), encoding="utf-8")
    n = sum(len(j["units"]) for j in todo)
    k = sum(u["supported"] for j in todo for u in j["units"])
    print(f"{len(todo)} summaries, {n} sentences, {k} kept by the verifier ({100 * k / max(1, n):.0f} %)")


if __name__ == "__main__":
    main()
