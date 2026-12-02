"""Download all ESCO skills or occupations (English and French labels) from the public ESCO API.

    python scripts/download_esco.py                     -> data/esco/esco_skills.jsonl
    python scripts/download_esco.py --kind occupation   -> data/esco/esco_occupations.jsonl

One concept per line: uri, preferred and alternative labels in English and French, English
description; occupations also keep their code ("2511.1": the first four digits are the ISCO-08
unit group) and the URIs of their essential and optional skills. ISCO groups, which share the occupations scheme, are left out. Pages are cached in
data/esco/pages*/, so an interrupted download resumes where it stopped.
Adapted from the profiler benchmark notebook (talentmatch-ai.ipynb).
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import certifi
import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "esco"
KINDS = {
    "skill": ("https://ec.europa.eu/esco/api/resource/skill",
              "http://data.europa.eu/esco/concept-scheme/member-skills", "esco_skills.jsonl", "pages"),
    "occupation": ("https://ec.europa.eu/esco/api/resource/occupation",
                   "http://data.europa.eu/esco/concept-scheme/occupations", "esco_occupations.jsonl", "pages_occupations"),
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=KINDS, default="skill")
    kind = ap.parse_args().kind
    URL, SCHEME, filename, pages_dir = KINDS[kind]
    cache = OUT / pages_dir
    cache.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.verify = certifi.where()

    def page(n: int, limit: int, tries: int = 4):
        path = cache / f"{limit}_{n}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        for attempt in range(tries):
            try:
                r = session.get(URL, params={"isInScheme": SCHEME, "language": "en", "limit": limit, "offset": n}, timeout=60)
                r.raise_for_status()
                res = list(r.json()["_embedded"].values())
                path.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
                return res
            except Exception:
                time.sleep(2 + 3 * attempt)
        return None

    def get(n: int, limit: int):
        """A page that keeps failing is fetched again in smaller pages, so only a bad record is lost."""
        res = page(n, limit)
        if res is not None or limit == 1:
            return res or []
        return [x for k in range(10) for x in get(n * 10 + k, limit // 10)]

    first = session.get(URL, params={"isInScheme": SCHEME, "language": "en", "limit": 1}, timeout=60).json()
    total = first["total"]
    print(f"ESCO reports {total} {kind}s; downloading in pages of 100...")
    with ThreadPoolExecutor(3) as ex:
        pages = list(ex.map(lambda n: get(n, 100), range((total + 99) // 100)))

    concepts = {}
    for res in pages:
        for r in res:
            if kind == "occupation" and "/occupation/" not in r["uri"]:
                continue  # an ISCO group, not an ESCO occupation
            pl, al, de = r.get("preferredLabel") or {}, r.get("alternativeLabel") or {}, r.get("description") or {}
            d = de.get("en", {})
            concepts[r["uri"]] = {
                "uri": r["uri"], "label_en": pl.get("en") or r.get("title"), "label_fr": pl.get("fr"),
                "alt_en": al.get("en", []), "alt_fr": al.get("fr", []),
                "desc_en": d.get("literal") if isinstance(d, dict) else d,
            }
            if kind == "occupation":
                links = r.get("_links") or {}
                concepts[r["uri"]].update({
                    "code": r.get("code"),
                    "essential_skills": [x["uri"] for x in links.get("hasEssentialSkill") or []],
                    "optional_skills": [x["uri"] for x in links.get("hasOptionalSkill") or []]})
    with open(OUT / filename, "w", encoding="utf-8") as f:
        for v in concepts.values():
            f.write(json.dumps(v, ensure_ascii=False) + "\n")
    with open(OUT / "README.txt", "a", encoding="utf-8") as f:
        f.write(f"ESCO {kind}s downloaded {time.strftime('%Y-%m-%d')} from {URL}: {len(concepts)} saved "
                f"({total} in the scheme), labels in English and French -> {filename}\n")
    print(f"saved {len(concepts)} {kind}s to {(OUT / filename).relative_to(ROOT)}")


if __name__ == "__main__":
    main()
