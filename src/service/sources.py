"""Live offers from outside sources (Adam's review, next step 6), kept apart from the frozen corpus.

The 600-offer corpus in data/offers is a dated snapshot that every evaluation was run on; it is never
changed. Offers imported here go to the `live_offers` table of the app database, get an id starting with
"live-", expire after store.LIVE_DAYS, and are only searched when a candidate picks "Autres sources".

Importers, run by hand (nothing is fetched in the background):

  cd src
  ..\\.venv\\Scripts\\python -m service.sources apify  FILE.json             # an Apify LinkedIn dataset export
  ..\\.venv\\Scripts\\python -m service.sources folder DIR --company "X"     # PFE book: one PDF/DOCX/TXT per subject
  ..\\.venv\\Scripts\\python -m service.sources france-travail "data scientist" [--n 50]
  ..\\.venv\\Scripts\\python -m service.sources list | purge

France Travail needs a free application on francetravail.io (API "Offres d'emploi v2"); its two keys are
read from FT_CLIENT_ID and FT_CLIENT_SECRET and never written to a file. Only the keywords are sent.
Apify runs cost money: run the actor on apify.com yourself and import its JSON export here.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

from offres.importer import contract, from_apify, language, mask_contacts, remote
from offres.schema import JobOffer

from . import store

SOURCES = {"apify": "LinkedIn (export Apify)", "pfe": "Livre de PFE", "france-travail": "France Travail"}
MIN_CHARS = 200


def _id(source: str, key: str) -> str:
    return f"live-{source}-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def add(offers: list[JobOffer], source: str) -> dict:
    """Insert new offers (same id: replaced, so a re-import refreshes the text and the date)."""
    store.init()
    n = {"added": 0, "replaced": 0, "too_short": 0}
    for o in offers:
        if len(o.description.strip()) < MIN_CHARS:
            n["too_short"] += 1
            continue
        old = store.one("SELECT id FROM live_offers WHERE id = ?", o.offer_id)
        store.run("INSERT OR REPLACE INTO live_offers (id, source, offer, imported, dense) VALUES (?, ?, ?, ?, NULL)",
                  o.offer_id, source, o.model_dump_json(), store.now())
        n["replaced" if old else "added"] += 1
    return n


def all_offers() -> list[JobOffer]:
    return [JobOffer.model_validate_json(r["offer"]) for r in store.rows("SELECT offer FROM live_offers ORDER BY imported DESC")]


def get(oid: str) -> JobOffer | None:
    r = store.one("SELECT offer FROM live_offers WHERE id = ?", oid)
    return JobOffer.model_validate_json(r["offer"]) if r else None


def counts() -> dict:
    return {r["source"]: r["n"] for r in store.rows("SELECT source, COUNT(*) AS n FROM live_offers GROUP BY source")}


# ---------------------------------------------------------------- importers

def from_apify_file(path: Path) -> list[JobOffer]:
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for r in rows:
        if not (r.get("jobId") and r.get("url") and r.get("title")):
            continue
        o = from_apify(r, date.today(), "import")
        out.append(o.model_copy(update={"offer_id": _id("apify", str(r["jobId"])), "source": "apify"}))
    return out


def from_folder(folder: Path, company: str) -> list[JobOffer]:
    """One subject per file. The first non-empty line is the title; the rest is the description."""
    from profileur.extract import extract
    out = []
    for f in sorted(Path(folder).iterdir()):
        if f.suffix.lower() == ".txt":
            text = f.read_text(encoding="utf-8", errors="replace")
        elif f.suffix.lower() in (".pdf", ".docx"):
            text = extract(f).text
        else:
            continue
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            continue
        title, desc = lines[0][:150], mask_contacts("\n".join(lines[1:]))
        out.append(JobOffer(offer_id=_id("pfe", f"{company}|{f.name}|{title}"), source="pfe", url="", scraped_on=date.today(),
                            title=title, company=company, remote=remote("", title, desc),
                            contract=contract(title + " pfe", "", desc) if re.search(r"\bpfe\b|stage|intern", title + desc[:500], re.I) else "AUTRE",
                            language=language(desc), description=desc))
    return out


FT_TOKEN = "https://entreprise.francetravail.fr/connexion/oauth2/access_token?realm=%2Fpartenaire"
FT_SEARCH = "https://api.francetravail.io/partenaire/offresdemploi/v2/offres/search"
FT_CONTRACT = {"CDI": "CDI", "CDD": "CDD", "MIS": "CDD", "SAI": "CDD", "LIB": "FREELANCE"}


def from_france_travail(keywords: str, n: int = 50) -> list[JobOffer]:
    cid, secret = os.environ.get("FT_CLIENT_ID"), os.environ.get("FT_CLIENT_SECRET")
    if not (cid and secret):
        raise SystemExit("FT_CLIENT_ID et FT_CLIENT_SECRET manquent : créez une application sur francetravail.io "
                         "(API Offres d'emploi v2), puis définissez ces deux variables d'environnement.")
    body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": cid, "client_secret": secret,
                                   "scope": "api_offresdemploiv2 o2dsoffre"}).encode()
    with urllib.request.urlopen(urllib.request.Request(FT_TOKEN, data=body), timeout=30) as r:
        token = json.load(r)["access_token"]
    q = urllib.parse.urlencode({"motsCles": keywords, "range": f"0-{max(0, min(n, 150) - 1)}"})
    req = urllib.request.Request(f"{FT_SEARCH}?{q}", headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        rows = json.load(r).get("resultats", []) if r.status in (200, 206) else []
    out = []
    for x in rows:
        desc = mask_contacts((x.get("description") or "").strip())
        title = (x.get("intitule") or "").strip()
        lieu = (x.get("lieuTravail") or {}).get("libelle") or ""
        city = re.sub(r"^\d+\s*-\s*", "", lieu) or None
        kind = x.get("typeContrat") or ""
        out.append(JobOffer(
            offer_id=_id("france-travail", str(x.get("id"))), source="france-travail",
            url=((x.get("origineOffre") or {}).get("urlOrigine") or f"https://candidat.francetravail.fr/offres/recherche/detail/{x.get('id')}"),
            scraped_on=date.today(), posted_on=date.fromisoformat(x["dateCreation"][:10]) if x.get("dateCreation") else None,
            title=title, company=((x.get("entreprise") or {}).get("nom") or "").strip(), city=city, country="France",
            remote=remote(lieu, title, desc), contract=FT_CONTRACT.get(kind) or contract(title, x.get("typeContratLibelle") or "", desc),
            language="fr", description=desc, search_queries=[keywords]))
    return out


# ---------------------------------------------------------------- search

def search(enc, query: str, k: int = 30) -> list[JobOffer]:
    """Dense pre-selection (BGE-M3, the A3 encoder) over the live offers; A3 then scores the k kept.
    Offer vectors are computed once and stored with the offer."""
    rows = store.rows("SELECT id, offer, dense FROM live_offers")
    if not rows:
        return []
    todo = [r for r in rows if not r["dense"]]
    if todo:
        offers = [JobOffer.model_validate_json(r["offer"]) for r in todo]
        vecs, _ = enc.encode([f"{o.title}\n{o.description}"[:4000] for o in offers])
        for r, v in zip(todo, vecs):
            r["dense"] = json.dumps([round(float(x), 5) for x in v])
            store.run("UPDATE live_offers SET dense = ? WHERE id = ?", r["dense"], r["id"])
    (qv,), _ = enc.encode([query])
    scored = []
    for r in rows:
        v = json.loads(r["dense"])
        scored.append((sum(a * b for a, b in zip(qv, v)), r["offer"]))
    scored.sort(key=lambda x: -x[0])
    return [JobOffer.model_validate_json(o) for _, o in scored[:k]]


# ---------------------------------------------------------------- CLI

def main(argv: list[str]) -> None:
    if not argv or argv[0] not in ("apify", "folder", "france-travail", "list", "purge"):
        print(__doc__)
        return
    cmd = argv[0]
    if cmd == "list":
        print(json.dumps(counts(), ensure_ascii=False, indent=1))
        return
    if cmd == "purge":
        store.init()
        store.run("DELETE FROM live_offers")
        print("live offers deleted")
        return
    if cmd == "apify":
        offers, src = from_apify_file(Path(argv[1])), "apify"
    elif cmd == "folder":
        company = argv[argv.index("--company") + 1] if "--company" in argv else Path(argv[1]).name
        offers, src = from_folder(Path(argv[1]), company), "pfe"
    else:
        n = int(argv[argv.index("--n") + 1]) if "--n" in argv else 50
        offers, src = from_france_travail(argv[1], n), "france-travail"
    print(json.dumps(add(offers, src), indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
