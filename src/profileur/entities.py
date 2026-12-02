"""Stage 3: entity extraction, as a cascade from the cheapest method up (spec, section 5).

Level 1 (this module, deterministic): email, phone, links, dates and date ranges, candidate name.
Level 2 (dictionary) and level 3 (learned model) come next.

Every entity is a span of the stage 1 text: text[start:end] == entity.text. Its `value` holds the
normalized form (a phone in E.164, a date range as start/end/ongoing with its precision), never a
guessed one: a year without a month stays a year.
"""
from __future__ import annotations

import bisect
import json
import re
import unicodedata
from enum import Enum
from pathlib import Path

import phonenumbers
from pydantic import BaseModel

from profileur.extract import ExtractedDocument
from profileur.segment import Label

STAGE_VERSION = "stage3-0.5.0"


class EntityType(str, Enum):
    NAME = "NAME"
    EMAIL = "EMAIL"
    PHONE = "PHONE"
    LINKEDIN = "LINKEDIN"
    GITHUB = "GITHUB"
    URL = "URL"
    DATE = "DATE"              # one date: "Apr. 2025", "2024"
    DATE_RANGE = "DATE_RANGE"  # "Sep 2022 – Jul 2027", "Juin - Juillet 2025", "2024 – présent"
    SKILL = "SKILL"            # level 2 (dictionary) or 3 (model): a skill, tool or technology
    JOB_TITLE = "JOB_TITLE"    # level 3: "AI Engineer Intern", "Stagiaire en machine learning"
    ORGANIZATION = "ORGANIZATION"  # level 3: an employer
    SCHOOL = "SCHOOL"          # level 3: a school or university
    DEGREE = "DEGREE"          # level 3: "Engineering Degree — Software Engineering"


class Entity(BaseModel):
    type: EntityType
    start: int
    end: int
    text: str
    level: int = 1
    method: str
    value: dict | None = None


class EntitiesDocument(BaseModel):
    source_sha256: str
    stage_version: str = STAGE_VERSION
    entities: list[Entity]


def _fold(s: str) -> str:
    """Lower case without accents, character by character, so the result has the same length and
    every position in it is a position in the original text."""
    out = []
    for c in s:
        base = [x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)]
        c = base[0] if len(base) == 1 else c  # "é" -> "e"; "…" (three dots) stays one character
        low = c.lower()
        out.append(low if len(low) == 1 else c)
    return "".join(out)


# ---------------------------------------------------------------- contacts

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
LINKEDIN = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/(?:in|pub)/[\w%-]+/?", re.I)
GITHUB = re.compile(r"(?:https?://)?github\.com/[\w-]+(?:/[\w.-]+)?/?", re.I)
URL = re.compile(r"(?:https?://|www\.)[^\s|,;]+", re.I)
PHONE_REGIONS = ("TN", "FR")  # numbers without a country code are read as Tunisian, then French


def contacts(text: str, links=()) -> list[Entity]:
    """Level 1 contacts. `links` are the PDF's clickable links (extract.Link): a LinkedIn or GitHub
    URL hidden behind its anchor text ("GitHub") counts, on the anchor's span."""
    found = []
    for m in EMAIL.finditer(text):
        found.append(Entity(type=EntityType.EMAIL, start=m.start(), end=m.end(), text=m.group(), method="regex",
                            value={"email": m.group().lower()}))
    for kind, pattern in ((EntityType.LINKEDIN, LINKEDIN), (EntityType.GITHUB, GITHUB), (EntityType.URL, URL)):
        for m in pattern.finditer(text):
            if any(e.start <= m.start() < e.end for e in found):
                continue  # a LinkedIn or GitHub link is not also a plain URL
            found.append(Entity(type=kind, start=m.start(), end=m.end(), text=m.group(), method="regex",
                                value={"url": m.group().rstrip("/")}))
    for link in links:
        for kind, pattern in ((EntityType.LINKEDIN, LINKEDIN), (EntityType.GITHUB, GITHUB)):
            m = pattern.search(link.uri)
            if m and not any(e.start < link.end and link.start < e.end for e in found):
                found.append(Entity(type=kind, start=link.start, end=link.end, text=text[link.start:link.end],
                                    method="pdf_link", value={"url": m.group().split("?")[0].rstrip("/")}))
    seen = set()
    for region in PHONE_REGIONS:
        for m in phonenumbers.PhoneNumberMatcher(text, region, leniency=phonenumbers.Leniency.VALID):
            e164 = phonenumbers.format_number(m.number, phonenumbers.PhoneNumberFormat.E164)
            if e164 in seen or any(e.start <= m.start < e.end for e in found):
                continue
            seen.add(e164)
            found.append(Entity(type=EntityType.PHONE, start=m.start, end=m.end, text=m.raw_string,
                                method="phonenumbers", value={"e164": e164}))
    return found


# ---------------------------------------------------------------- dates

MONTHS = {
    "jan": 1, "janv": 1, "january": 1, "janvier": 1,
    "feb": 2, "febr": 2, "february": 2, "fev": 2, "fevr": 2, "fevrier": 2,
    "mar": 3, "march": 3, "mars": 3,
    "apr": 4, "april": 4, "avr": 4, "avril": 4,
    "may": 5, "mai": 5,
    "jun": 6, "june": 6, "juin": 6,
    "jul": 7, "july": 7, "juil": 7, "juillet": 7,
    "aug": 8, "august": 8, "aou": 8, "aout": 8,
    "sep": 9, "sept": 9, "september": 9, "septembre": 9,
    "oct": 10, "october": 10, "octobre": 10,
    "nov": 11, "november": 11, "novembre": 11,
    "dec": 12, "december": 12, "decembre": 12,
}
_WORD = r"[A-Za-zÀ-ÿ]{3,9}"
_YEAR = r"(?:19[5-9]\d|20[0-4]\d)"
MONTH_YEAR = re.compile(rf"\b({_WORD})\.?\s*({_YEAR})\b")
NUMERIC = re.compile(rf"\b(0?[1-9]|1[0-2])\s*[/.]\s*({_YEAR})\b")
YEAR_ONLY = re.compile(rf"\b({_YEAR})\b")
MONTH_ONLY = re.compile(rf"\b({_WORD})\b\.?")
PRESENT = re.compile(r"\b(?:present|current|now|today|ongoing|aujourd'hui|en cours|actuel(?:lement)?|a ce jour)\b", re.I)
SEPARATOR = re.compile(r"^\s*(?:-|–|—|→|to|until|a|au|jusqu'a|jusqu'au)\s*$", re.I)
SINCE = re.compile(r"(?:since|depuis|from|des)\s*$", re.I)


class _Atom:
    def __init__(self, start, end, year=None, month=None, present=False):
        self.start, self.end, self.year, self.month, self.present = start, end, year, month, present

    def value(self) -> str:
        return f"{self.year}-{self.month:02d}" if self.month else str(self.year)

    @property
    def precision(self) -> str:
        return "mois" if self.month else "annee"


def _atoms(text: str) -> list[_Atom]:
    """Every date piece in the text, longest first: "Sep. 2024", "09/2024", "2024", "Juin", "présent"."""
    folded = _fold(text)  # same length as text: accents are dropped from single characters only
    taken = [False] * len(text)
    atoms = []

    def add(atom):
        if not any(taken[atom.start:atom.end]):
            atoms.append(atom)
            for k in range(atom.start, atom.end):
                taken[k] = True

    for m in MONTH_YEAR.finditer(folded):
        month = MONTHS.get(m.group(1).lower())
        if month:
            add(_Atom(m.start(), m.end(), int(m.group(2)), month))
    for m in NUMERIC.finditer(folded):
        add(_Atom(m.start(), m.end(), int(m.group(2)), int(m.group(1))))
    for m in YEAR_ONLY.finditer(folded):
        add(_Atom(m.start(), m.end(), int(m.group(1))))
    for m in PRESENT.finditer(folded):
        add(_Atom(m.start(), m.end(), present=True))
    for m in MONTH_ONLY.finditer(folded):  # kept only when it starts a range: "Juin - Juillet 2025"
        month = MONTHS.get(m.group(1))
        if month:
            add(_Atom(m.start(), m.end(), None, month))
    return sorted(atoms, key=lambda a: a.start)


def dates(text: str) -> list[Entity]:
    """Date ranges ("Sep 2022 – Jul 2027", "2024 – présent", "Juin - Juillet 2025") and single dates."""
    folded = _fold(text)
    atoms = _atoms(text)
    out, i = [], 0
    while i < len(atoms):
        a = atoms[i]
        b = atoms[i + 1] if i + 1 < len(atoms) else None
        if b and a.end <= b.start and SEPARATOR.match(folded[a.end:b.start]) and not a.present and (a.year or b.year):
            if a.year is None:  # "Juin - Juillet 2025": the start takes the end's year
                a.year = b.year
            if b.present:
                value = {"start": a.value(), "end": None, "ongoing": True,
                         "precision_start": a.precision, "precision_end": None}
            elif b.year is None:
                i += 1
                continue
            else:
                value = {"start": a.value(), "end": b.value(), "ongoing": False,
                         "precision_start": a.precision, "precision_end": b.precision}
            out.append(Entity(type=EntityType.DATE_RANGE, start=a.start, end=b.end, text=text[a.start:b.end],
                              method="date patterns", value=value))
            i += 2
            continue
        if a.year:
            ongoing = bool(SINCE.search(folded[max(0, a.start - 12):a.start]))
            kind = EntityType.DATE_RANGE if ongoing else EntityType.DATE
            value = ({"start": a.value(), "end": None, "ongoing": True, "precision_start": a.precision,
                      "precision_end": None} if ongoing else {"date": a.value(), "precision": a.precision})
            out.append(Entity(type=kind, start=a.start, end=a.end, text=text[a.start:a.end],
                              method="date patterns", value=value))
        i += 1
    return out


# ---------------------------------------------------------------- name

# Words that make a line a job title or a headline, not a name (spec 5.5: the negative test)
TITLE_WORDS = {
    "engineer", "engineering", "ingenieur", "ingenieure", "developer", "developpeur", "developpeuse", "student",
    "etudiant", "etudiante", "eleve", "intern", "stagiaire", "analyst", "analyste", "scientist", "data", "manager",
    "consultant", "consultante", "designer", "architect", "architecte", "lead", "senior", "junior", "head",
    "director", "directeur", "directrice", "officer", "specialist", "specialiste", "expert", "technician",
    "technicien", "researcher", "chercheur", "chercheuse", "full-stack", "fullstack", "backend", "frontend",
    "devops", "ai", "ia", "ml", "machine", "software", "logiciel", "web", "mobile", "cloud", "security",
    "cybersecurity", "network", "reseau", "reseaux", "systems", "systemes", "telecom", "cv", "resume", "curriculum",
}
NAME_TOKEN = re.compile(r"^[A-ZÀ-Ý][A-Za-zÀ-ÿ'’-]+$")


def candidate_name(doc: ExtractedDocument, labels: list[str] | None) -> Entity | None:
    """The candidate's name, or None (spec 5.5): in the CONTACT block on the first page, 2 to 4
    capitalised words without digits, none of them a job-title word. A line that starts with the
    name and continues with a headline ("Youssef Trabelsi Élève Ingénieur en IA") gives its first words.
    Uncertain cases return None, because an invented name is the costliest error of the system."""
    page_top = None
    for i, line in enumerate(doc.lines[:8]):
        if labels and labels[i] != Label.CONTACT.value:
            break
        if line.page != 0:
            break
        page_top = page_top or line.y0
        tokens = []
        for m in re.finditer(r"\S+", line.text.split("\t")[0]):
            word = m.group()
            if not NAME_TOKEN.match(word) or _fold(word).strip("'’-") in TITLE_WORDS:
                break
            tokens.append(m)
            if len(tokens) == 4:
                break
        if 2 <= len(tokens) <= 4:
            start, end = line.start + tokens[0].start(), line.start + tokens[-1].end()
            text = doc.text[start:end]
            return Entity(type=EntityType.NAME, start=start, end=end, text=text, method="position + capitals",
                          value={"name": " ".join(w.capitalize() if w.isupper() else w for w in text.split())})
    return None


# ---------------------------------------------------------------- level 2: skill dictionary

# Short or everyday words that are also technologies: accepted only with their exact capitals and
# in a list of skills or a SKILLS section (spec 5.3, point 3)
AMBIGUOUS = {"r", "c", "go", "d", "sas", "rust", "swift", "julia", "spark", "dart", "ruby", "excel", "word",
             "access", "oracle", "express", "flask", "shell", "make", "elm", "pig", "hive", "salt", "chef",
             "puppet", "maven", "ant", "unity", "apex", "scheme", "prolog", "logo", "basic", "pascal"}
# Language names are profile languages, not skills (ESCO lists them as language skills)
LANGUAGE_NAMES = {_k for _k in """arabic english french german spanish italian portuguese russian chinese
    mandarin japanese korean turkish dutch hindi urdu persian hebrew greek polish swedish norwegian danish
    finnish berber amazigh tunisian arabe anglais francais allemand espagnol italien portugais russe chinois
    japonais coreen turc neerlandais persan hebreu grec polonais suedois norvegien danois finnois""".split()}
_LIST_BEFORE = set(",;:/(|•-–")
_LIST_AFTER = set(",;/)|.")


def _key(label: str) -> str:
    return " ".join(_fold(label).split())


class SkillDictionary:
    """Skill names searched with an Aho-Corasick automaton: every name in one pass over the text.

    Two sources: ESCO skill labels (English and French, preferred and alternative) and a technology
    vocabulary learned from the training CVs, because ESCO misses most recent tools (LangGraph,
    vLLM...). Single lowercase ESCO words ("design", "communication") are left out: they match
    everyday prose. Single words are kept when they are names or acronyms (Python, SQL, Hadoop).
    """

    def __init__(self):
        import ahocorasick
        self._automaton = ahocorasick.Automaton()
        self.entries: dict[str, dict] = {}
        self._built = False

    def add(self, label: str, source: str, canonical: str | None = None, uri: str | None = None) -> None:
        label = label.strip().rstrip(",;:")
        if label.endswith(".") and not label.startswith("."):  # a final full stop, not ".NET"
            label = label.rstrip(".")
        key = _key(label)
        if len(key) < 1 or len(key.split()) > 6:
            return
        entry = self.entries.get(key)
        if entry is None:
            self.entries[key] = {"label": canonical or label, "case": label, "sources": {source}, "esco_uri": uri}
        else:
            entry["sources"].add(source)
            entry["esco_uri"] = entry["esco_uri"] or uri
            if source == "esco" and canonical:
                entry["label"] = canonical
        self._built = False

    def add_esco(self, path: str | Path) -> int:
        n = 0
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            canonical = r["label_en"]
            for label in [r["label_en"], r.get("label_fr")] + r.get("alt_en", []) + r.get("alt_fr", []):
                if not label:
                    continue
                for variant in {label, re.sub(r"\s*\(.*?\)\s*", " ", label).strip()}:
                    single = len(variant.split()) == 1
                    if single and variant.islower() and not re.search(r"[\d+#.]", variant):
                        continue
                    self.add(variant, "esco", canonical, r["uri"])
                    n += 1
        return n

    def _build(self) -> None:
        for key, entry in self.entries.items():
            self._automaton.add_word(key, key)
        if self.entries:
            self._automaton.make_automaton()
        self._built = True

    def find(self, doc: ExtractedDocument, labels: list[str] | None = None) -> list[Entity]:
        if not self.entries:
            return []
        if not self._built:
            self._build()
        text = doc.text
        folded = _fold(text).replace("\n", " ").replace("\t", " ")
        starts = [l.start for l in doc.lines]
        matches = []
        for end_index, key in self._automaton.iter(folded):
            start, end = end_index - len(key) + 1, end_index + 1
            if start > 0 and folded[start - 1].isalnum() or end < len(folded) and folded[end].isalnum():
                continue  # whole words only: "Go" is not in "Google", "R" is not in "React"
            if len(key) <= 4 and (folded[max(0, start - 2):start].endswith("-") and folded[max(0, start - 2):start][:1].isalnum()
                                  or folded[end:end + 2].startswith("-") and folded[end + 1:end + 2].isalnum()):
                continue  # a short term glued by a hyphen is part of a compound: "ROC" in "ROC-AUC"
            entry = self.entries[key]
            if key in LANGUAGE_NAMES:
                continue
            if " " not in key and entry["sources"] == {"esco"}:
                # A one-word ESCO name must be written with its capitals ("Hadoop", "COBOL"): in lower
                # case it is usually an ordinary word ("AVEC" in ESCO is "avec" in French prose)
                if text[start:end] not in (entry["case"], entry["case"].upper()):
                    continue
            if key in AMBIGUOUS or len(key) <= 2:
                line = max(0, bisect.bisect_right(starts, start) - 1)
                in_skills = labels is not None and labels[line] == Label.SKILLS.value
                before = folded[:start].rstrip()[-1:] or ","
                after = folded[end:].lstrip()[:1] or ","
                in_list = before in _LIST_BEFORE and (after in _LIST_AFTER or after == ",")
                if text[start:end] != entry["case"] or not (in_skills or in_list):
                    continue
            matches.append((start, end, entry))
        # Longest match wins: "machine learning" over "learning"
        matches.sort(key=lambda m: (-(m[1] - m[0]), m[0]))
        taken = [False] * len(text)
        out = []
        for start, end, entry in matches:
            if any(taken[start:end]):
                continue
            for k in range(start, end):
                taken[k] = True
            out.append(Entity(type=EntityType.SKILL, start=start, end=end, text=text[start:end], level=2,
                              method="dictionary", value={"label": entry["label"], "sources": sorted(entry["sources"]),
                                                          "esco_uri": entry["esco_uri"]}))
        return sorted(out, key=lambda e: e.start)

    def save(self, path: str | Path) -> None:
        data = {k: {**v, "sources": sorted(v["sources"])} for k, v in self.entries.items()}
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "SkillDictionary":
        d = cls()
        for key, v in json.loads(Path(path).read_text(encoding="utf-8")).items():
            d.entries[key] = {**v, "sources": set(v["sources"])}
        return d


# ---------------------------------------------------------------- cascade

def _overlaps(e: Entity, others: list[Entity]) -> bool:
    return any(e.start < o.end and o.start < e.end for o in others)


def extract_entities(doc: ExtractedDocument, labels: list[str] | None = None,
                     skills: SkillDictionary | None = None, model=None) -> EntitiesDocument:
    """Entities of a CV, cheapest level first (spec 5.6). `labels` are the stage 2 line labels;
    `model` is a level 3 profileur.ner.NerModel.

    - A level 2 or 3 entity that overlaps a level 1 entity is dropped: a GitHub user name or an
      email is never also read as a skill.
    - A level 3 skill that overlaps a level 2 skill is dropped: the dictionary match wins.
    - Level 3 job titles, employers, schools and degrees only count in their sections (stage 2):
      a job title in the CONTACT block is a headline, not an experience.
    - Level 3 skills are cleaned by profileur.ner.skill_filter (metrics dropped, cut names extended)
      and header_name_filter (a project or employer name that fills a piece of an entry header).
    """
    entities = contacts(doc.text, getattr(doc, "links", [])) + dates(doc.text)
    name = candidate_name(doc, labels)
    if name:
        entities.append(name)
    level1 = list(entities)
    level2 = [e for e in skills.find(doc, labels) if not _overlaps(e, level1)] if skills else []
    entities += level2
    if model is not None:
        from profileur.ner import header_name_filter, name_filter, section_filter, skill_filter
        found = name_filter(skill_filter(model.predict(doc), doc), doc)
        if labels is not None:
            found = header_name_filter(section_filter(found, doc, labels), doc, labels)
        for e in found:
            if _overlaps(e, level1) or (e.type is EntityType.SKILL and _overlaps(e, level2)):
                continue
            entities.append(e)
    entities.sort(key=lambda e: (e.start, e.end))
    return EntitiesDocument(source_sha256=doc.source_sha256, entities=entities)
