"""Live offers from outside sources (Adam's review, next step 6), kept apart from the frozen corpus.

The 600-offer corpus in data/offers is a dated snapshot that every evaluation was run on; it is never
changed. Offers imported here go to the `live_offers` table of the app database, get an id starting with
"live-", expire after store.LIVE_DAYS, and are only searched when a candidate picks "Autres sources".

Importers, run by hand (nothing is fetched in the background):

  cd src
  ..\\.venv\\Scripts\\python -m service.sources apify  FILE.json             # an Apify LinkedIn dataset export
  ..\\.venv\\Scripts\\python -m service.sources folder DIR --company "X"     # PFE book: one PDF/DOCX/TXT per subject
  ..\\.venv\\Scripts\\python -m service.sources france-travail "data scientist" [--n 50]
  ..\\.venv\\Scripts\\python -m service.sources freehire "data scientist" [--countries tn,fr] [--days 30] [--n 50]
  ..\\.venv\\Scripts\\python -m service.sources refresh              # every query in REFRESH_QUERIES, then drop stale offers
  ..\\.venv\\Scripts\\python -m service.sources list | purge

France Travail needs a free application on francetravail.io (API "Offres d'emploi v2"); its two keys are
read from FT_CLIENT_ID and FT_CLIENT_SECRET and never written to a file. Only the keywords are sent.
Apify runs cost money: run the actor on apify.com yourself and import its JSON export here.
freehire.me is a free public job API (no key) that aggregates ~50 ATS platforms; only the search words,
countries and age filter are sent. Its country facet also returns remote offers open to many countries,
so only offers located in the asked countries, or remote, are kept; closed offers are skipped.
`refresh` is meant to run once a day (scripts/refresh_offers.bat, Windows Task Scheduler).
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

SOURCES = {"apify": "LinkedIn (export Apify)", "pfe": "Livre de PFE", "france-travail": "France Travail",
           "freehire": "freehire.me"}
FREEHIRE = os.environ.get("FREEHIRE_API_URL", "https://freehire.me") + "/api/v1/agent/jobs/search"
COUNTRY_NAMES = {"tn": ("tunisia", "tunisie"), "fr": ("france",)}
# Daily refresh: tech roles the corpus already covers, plus other fields it lacks (Kaggle test, 2026-12-08).
REFRESH_QUERIES = ["data scientist", "data engineer", "machine learning", "software engineer", "développeur",
                   "devops", "cybersecurity", "business intelligence", "stage PFE", "embedded",
                   "finance", "comptable", "marketing digital", "ressources humaines", "commercial",
                   "designer", "chef de projet", "support client"]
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


def _plain(html_text: str) -> str:
    import html as _html
    t = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>", "\n", html_text or "")
    t = _html.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", t)).strip()


def from_freehire(query: str, countries=("tn", "fr"), days: int = 30, n: int = 50) -> list[JobOffer]:
    out, seen = [], set()
    for cc in countries:
        q = urllib.parse.urlencode({"q": query, "limit": min(n, 100), "countries": cc, "posted_within_days": days,
                                   "description_format": "text"})
        req = urllib.request.Request(f"{FREEHIRE}?{q}", headers={"Accept": "application/json", "User-Agent": "talentmatch-ai"})
        with urllib.request.urlopen(req, timeout=60) as r:
            rows = json.load(r).get("data", [])
        for x in rows:
            loc = (x.get("location") or "").strip()
            low = loc.lower()
            local = any(name in low for name in COUNTRY_NAMES.get(cc, ())) or (cc == "fr" and low in ("fr", "france"))
            if x.get("closed_at") or not (local or "remote" in low) or x["public_slug"] in seen:
                continue
            seen.add(x["public_slug"])
            title, desc = (x.get("title") or "").strip(), mask_contacts(_plain(x.get("description") or ""))
            posted = (x.get("posted_at") or "")[:10]
            out.append(JobOffer(
                offer_id=_id("freehire", x["public_slug"]), source="freehire",
                url=x.get("url") or x.get("apply_url") or f"https://freehire.me/jobs/{x['public_slug']}",
                scraped_on=date.today(), posted_on=date.fromisoformat(posted) if posted else None,
                title=title, company=(x.get("company") or "").strip(),
                city=((x.get("cities") or [None])[0] or loc.split(",")[0] or None) if local else "Remote",
                country=("Tunisia" if cc == "tn" else "France") if local else None,
                remote=remote(loc, title, desc) if local else "teletravail",
                contract=contract(title, "", desc), language=language(desc), description=desc,
                sector=x.get("category"), search_queries=[f"{query}_{cc}"]))
    return out


def _key(o: JobOffer) -> str:
    """Same offer seen through two sources: same normalised title, company and city."""
    f = lambda t: re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()
    return f"{f(o.title)}|{f(o.company)}|{f(o.city)}"


def refresh(days: int = 30, n: int = 50) -> dict:
    """Pull every REFRESH_QUERIES search from freehire (and France Travail when its keys are set),
    drop cross-source duplicates and the offers older than store.LIVE_DAYS."""
    store.init()
    have = {_key(o) for o in all_offers()}
    report = {}
    for q in REFRESH_QUERIES:
        try:
            got = from_freehire(q, days=days, n=n)
            if os.environ.get("FT_CLIENT_ID") and os.environ.get("FT_CLIENT_SECRET"):
                got += from_france_travail(q, n)
        except Exception as e:  # one failing query must not stop the refresh
            report[q] = f"error: {type(e).__name__}: {e}"
            continue
        fresh = []
        for o in got:
            k = _key(o)
            if k not in have or store.one("SELECT id FROM live_offers WHERE id = ?", o.offer_id):
                have.add(k)
                fresh.append(o)
        by_src = {}
        for o in fresh:
            by_src.setdefault(o.source, []).append(o)
        report[q] = {src: add(v, src) for src, v in by_src.items()}
    cut = (date.today().toordinal() - store.LIVE_DAYS)
    stale = [o.offer_id for o in all_offers() if (o.posted_on or o.scraped_on).toordinal() < cut]
    for oid in stale:
        store.run("DELETE FROM live_offers WHERE id = ?", oid)
    report["_removed_stale"] = len(stale)
    report["_total"] = counts()
    return report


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
    if not argv or argv[0] not in ("apify", "folder", "france-travail", "freehire", "refresh", "list", "purge"):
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
    opt = lambda k, d: argv[argv.index(k) + 1] if k in argv else d
    if cmd == "refresh":
        print(json.dumps(refresh(int(opt("--days", 30)), int(opt("--n", 50))), ensure_ascii=False, indent=1))
        if "--no-encode" not in argv:  # compute the new offers' vectors now, not at a candidate's first search
            from . import engine
            engine.gpu("torch")
            search(engine.bge(), "warm-up", k=1)
            print("vectors ready")
        return
    if cmd == "freehire":
        offers = from_freehire(argv[1], tuple(opt("--countries", "tn,fr").split(",")), int(opt("--days", 30)), int(opt("--n", 50)))
        print(json.dumps(add(offers, "freehire"), indent=1))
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
