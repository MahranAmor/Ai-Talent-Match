"""Compare two runs of scripts/real_dev_check.py (real DEV CVs): letter sentences written, removed, kept,
and kept sentences that name the offer (its company, a title word or one of its ESCO skills); résumé
sentences kept; skills linked to ESCO. Prints numbers only, no CV text.

  python scripts/real_dev_compare.py before after
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from service import engine  # noqa: E402


def stats(tag):
    rows = json.loads((engine.DATA / f"real_dev_check_{tag}.json").read_text(encoding="utf-8"))
    c = engine.corpus()
    from offres.features import offer_skill_keys
    from redacteur.lexicon import fold
    out = {"letters": len(rows), "written": 0, "removed": 0, "kept": 0, "fallback": 0, "names_offer": 0,
           "letters_under_2": 0, "letters_naming_offer": 0, "resume_kept": 0}
    for r in rows:
        o = c.byid[r["letter_offer"]]
        words = {w for w in re.findall(r"\w{4,}", fold(o.title))} - {"stage", "stagiaire", "intern", "internship"}
        skills = offer_skill_keys(c.skills, o.title + "\n" + o.description)
        lt = [u for u in r["units"] if u["section"] == "lettre"]
        kept = [u for u in lt if not u["removed"]]
        out["written"] += sum(not u["fallback"] for u in lt)
        out["removed"] += sum(u["removed"] for u in lt)
        out["kept"] += len(kept)
        out["fallback"] += sum(u["fallback"] for u in kept)
        named = [u for u in kept if (o.company and fold(o.company) in fold(u["texte"]))
                 or any(w in fold(u["texte"]) for w in words) or offer_skill_keys(c.skills, u["texte"]) & skills]
        out["names_offer"] += len(named)
        out["letters_under_2"] += len(kept) < 2
        out["letters_naming_offer"] += bool(named) or (o.company and fold(o.company) in fold(r["letter"]))
        out["resume_kept"] += sum(u["section"] == "resume" and not u["removed"] for u in r["units"])
    return out


if __name__ == "__main__":
    for t in sys.argv[1:]:
        print(t, json.dumps(stats(t)))
