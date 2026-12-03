"""Apify LinkedIn rows -> deduplicated JobOffer corpus (a dated, frozen snapshot).

Kept: what a candidate sees in the public offer. Dropped: applicant counts, logos, company ids.
Masked: e-mail addresses and phone numbers in the description (recruiter personal data).
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date
from pathlib import Path

from .schema import JobOffer

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w/])(\+?\d[\d .()-]{7,}\d)(?![\w/])")
INTERN = re.compile(r"\b(stage|stagiaire|stages|intern|internship|pfe ?\d*|end.of.studies|fin d.?etudes?|praktikum)\b")
ALTERN = re.compile(r"\b(alternance|alternant|apprenti|apprentice|apprenticeship)\b")
FREELANCE = re.compile(r"\b(freelance|independant|contractor)\b")
CDD = re.compile(r"\b(cdd|contrat a duree determinee|fixed.term)\b")
HYBRID = re.compile(r"\b(hybrid|hybride)\b")
REMOTE = re.compile(r"\b(full remote|fully remote|100 ?% remote|remote|teletravail|work from home)\b")
FR_WORDS = {"le", "la", "les", "des", "et", "vous", "nous", "une", "pour", "dans", "du", "est", "avec", "sur"}
EN_WORDS = {"the", "and", "you", "we", "our", "with", "for", "will", "are", "of", "to", "in", "is", "your"}


def fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def mask_contacts(text: str) -> str:
    text = EMAIL.sub("[email]", text)
    def sub(m):
        s = m.group(1)
        if sum(c.isdigit() for c in s) < 8 or DATE.fullmatch(s.strip()):
            return m.group(0)
        return "[téléphone]"
    return PHONE.sub(sub, text)


DATE = re.compile(r"\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{1,2}[-./]\d{1,2}[-./]\d{2,4}|\d{4} ?- ?\d{4}")


def language(text: str) -> str:
    words = re.findall(r"[a-z]+", fold(text[:3000]))
    fr, en = sum(w in FR_WORDS for w in words), sum(w in EN_WORDS for w in words)
    return "other" if fr + en < 5 else ("fr" if fr > en else "en")


def contract(title: str, employment: str, text: str, seniority: str = "") -> str:
    head = fold(f"{title} {employment} {seniority}")
    if INTERN.search(head) or "internship" in head:
        return "STAGE"
    if ALTERN.search(head):
        return "ALTERNANCE"
    if FREELANCE.search(head) or "contract" in head:
        return "FREELANCE"
    if CDD.search(head) or "temporary" in head:
        return "CDD"
    if CDD.search(fold(text[:4000])):
        return "CDD"
    return "CDI" if "full-time" in head or "part-time" in head else "AUTRE"


def remote(location: str, title: str, text: str) -> str:
    head, body = fold(f"{location} {title}"), fold(text)
    if HYBRID.search(head) or HYBRID.search(body):
        return "hybride"
    if REMOTE.search(head) or re.search(r"\b(full remote|fully remote|100 ?% (remote|teletravail))\b", body):
        return "teletravail"
    return "sur_site" if location and not REMOTE.search(fold(location)) else "inconnu"


def place(location: str) -> tuple[str | None, str | None]:
    parts = [p.strip() for p in (location or "").split(",") if p.strip()]
    if not parts:
        return None, None
    if len(parts) == 1:  # "Tunisia", "Grand Tunis Metropolitan Area", "Remote"
        p = re.sub(r"^(Grand |Greater )|( Metropolitan Area| Area)$", "", parts[0])
        return (None, p) if p in {"Tunisia", "France", "Remote"} else (p, None)
    return parts[0], parts[-1]


def from_apify(row: dict, scraped_on: date, query: str) -> JobOffer:
    desc = mask_contacts((row.get("description") or "").strip())
    city, country = place(row.get("location") or "")
    searched = query.rsplit("_", 1)[-1].capitalize()  # "data-engineer_tunisia" -> "Tunisia"
    if country is None and searched in {"Tunisia", "France"}:
        country = searched
    posted = row.get("postedDate")
    return JobOffer(
        offer_id=f"li-{row['jobId']}", url=row["url"].split("?")[0], scraped_on=scraped_on,
        posted_on=date.fromisoformat(posted[:10]) if posted else None,
        title=row["title"].strip(), company=(row.get("company") or "").strip(), city=city, country=country,
        remote=remote(row.get("location") or "", row["title"], desc),
        contract=contract(row["title"], row.get("employmentType") or "", desc, row.get("seniority") or ""),
        seniority=row.get("seniority") or None, sector=row.get("industries") or None,
        language=language(desc), description=desc, search_queries=[query])


def build_corpus(raw_dir: Path, out: Path, min_chars: int = 300) -> dict:
    """Merge every raw file of raw_dir (named <date>_<keywords>_<location>.json) into out (JSONL)."""
    offers: dict[str, JobOffer] = {}
    dropped = {"no_description": 0, "duplicate": 0}
    for f in sorted(raw_dir.glob("*.json")):
        day, query = f.stem.split("_", 1)
        for row in json.loads(f.read_text(encoding="utf-8")):
            if len((row.get("description") or "").strip()) < min_chars:
                dropped["no_description"] += 1
                continue
            o = from_apify(row, date.fromisoformat(day), query)
            if o.offer_id in offers:
                dropped["duplicate"] += 1
                offers[o.offer_id].search_queries.append(query)
                continue
            offers[o.offer_id] = o
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as w:
        for o in sorted(offers.values(), key=lambda o: o.offer_id):
            w.write(o.model_dump_json() + "\n")
    manifest = {"offers": len(offers), "dropped": dropped, "raw_files": sorted(p.name for p in raw_dir.glob("*.json")),
                "sha256": hashlib.sha256(out.read_bytes()).hexdigest()}
    out.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


def load_corpus(path: Path) -> list[JobOffer]:
    return [JobOffer.model_validate_json(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
