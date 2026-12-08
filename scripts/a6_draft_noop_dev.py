"""Why the A6 rewrite can leave a drafted offer unchanged: drafts invented briefs (dev only, no test data)
and prints, for each flagged sentence, the agentic terms, the proposal and why it was kept or refused.

  python scripts/a6_draft_noop_dev.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from profileur.entities import _key  # noqa: E402
from service import engine  # noqa: E402

BRIEFS = [
    {"offer_id": "dev-1", "language": "fr", "title": "Data Scientist", "contract": "STAGE", "city": "Sfax",
     "remote": "hybride", "seniority": "stage", "skills": ["Python", "machine learning", "SQL", "pandas", "scikit-learn"],
     "description": ""},
    {"offer_id": "dev-2", "language": "en", "title": "Backend Engineer", "contract": "CDI", "city": "Tunis",
     "remote": "hybride", "seniority": "entry level", "skills": ["Java", "Spring Boot", "PostgreSQL", "Docker", "Kafka"],
     "description": ""},
]


def main():
    out = []
    for b in BRIEFS:
        b = dict(b, skills=[{"text": s, "keys": [_key(s)]} for s in b["skills"]])
        rec = engine.draft_offer(b)
        print("=" * 80, "\n", b["title"], json.dumps(rec["summary"], ensure_ascii=False))
        for it in rec["items"]:
            print(" -", it["terms"], "| accepted:", it.get("accepted"), it.get("reasons"))
            print("   ", it["original"][:160])
            print("   ", (it["proposal"] or "")[:160])
        out.append({"brief": b["title"], "summary": rec["summary"], "items": rec["items"], "text": rec["text"]})
    (engine.DATA / "a6" / "draft_noop_dev.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
