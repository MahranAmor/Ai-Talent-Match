"""Masculine-only forms in French A6 drafts (dev only, invented briefs from a6_draft_noop_dev.py).

Drafts each French dev brief with three seeds WITHOUT the inclusive rule, then prints every word the
rule (redacteur/genre.py) would change and every « vous êtes / vous serez » clause it leaves alone, so
false changes and misses can be checked by hand. The briefs are invented: this prints no personal data.

  python scripts/a6_genre_dev.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from a6_draft_noop_dev import BRIEFS  # noqa: E402
from profileur.entities import _key  # noqa: E402
from redacteur import draft as dr  # noqa: E402
from redacteur.genre import VERB, inclusive  # noqa: E402

dr.inclusive = lambda t: (t, 0)          # raw model output

found = 0
for b in [dict(x, skills=[{"text": s, "keys": [_key(s)]} for s in x["skills"]]) for x in BRIEFS if x["language"] == "fr"]:
    for seed in (42, 43, 44):
        d = dr.draft(b, seed=seed)
        for s in [d["accroche"], *d["missions"], *d["profil"], *d["conditions"]]:
            new, n = inclusive(s)
            if n:
                found += n
                print(f"{b['offer_id']} s{seed} CHANGED: {new}")
            elif VERB.search(s):
                print(f"{b['offer_id']} s{seed} kept   : {s}")
print("words changed:", found)
