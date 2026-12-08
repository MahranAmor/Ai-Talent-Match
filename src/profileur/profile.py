"""Assemble a CandidateProfile from a CV (stages 1 to 5).

    extract (1) -> line labels (2) -> entities (3) -> ESCO links (4) -> entries, tiers, months (5)

Stage 5 is all rules on top of what earlier stages produced:

- Entries: inside an EXPERIENCE or EDUCATION block, each line with a date starts an entry if it is
  not a bullet, or is a bold one. A bold line just before it (a title written above the dates) and the non-bullet line just
  after it (a title or subtitle written below) belong to its header; the rest, up to the next entry,
  is its description. Title, employer, school and degree are the level 3 entities of the header;
  without one, the first piece of the header line stands in (it is still a verbatim span).
- Skill tiers (spec 7.3), from the line where the skill is written:
    demontre: in a dated experience entry, in a degree name, or next to a quantified impact;
    pratique: in a project, in education, or in an undated experience entry;
    declare:  anywhere else (skills list, summary).
  A skill keeps its strongest tier, the lines that justify it, and one line of a weaker tier.
  Tiers measure the strength of the evidence in the document, not a level of mastery.
- Months: the union of periods, not their sum (spec 6.5). Internships are counted apart. An
  ongoing period runs to `date_reference` (an input, so a rerun gives the same profile). A period
  without an end and not marked ongoing has an unknown length and is left out. A year alone counts
  from January (start) or to December (end), capped at the reference date.

- City: in the contact block, "Sfax, Tunisia" (a place before a known country) or a known city alone.

- Job titles: without seniority or internship words, linked to ESCO occupations; the occupation's
  code gives the ISCO-08 unit group (spec 6.4).
- GitHub (only when asked, profileur.github): declared languages that make up >= 5% of the
  candidate's own active code become "pratique".
"""
from __future__ import annotations

import bisect
import json
import re
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

from profileur import entities as stage3
from profileur import extract as stage1
from profileur import link_esco as stage4
from profileur import segment as stage2
from profileur.entities import LANGUAGE_NAMES, Entity, EntityType, SkillDictionary, _fold, extract_entities
from profileur.extract import ExtractedDocument, Status, extract
from profileur.schema import (CandidateProfile, DateExtraite, Education, Experience, Extrait, Language, Palier,
                              Precision, Skill, Span, check_invariants)
from profileur.segment import CrfSegmenter, Label
from pydantic import BaseModel

STAGE_VERSION = "stage5-0.3.0"
PIPELINE_VERSION = "+".join([stage1.STAGE_VERSION, stage2.STAGE_VERSION, stage3.STAGE_VERSION,
                             stage4.STAGE_VERSION, STAGE_VERSION])

# Whole words: "apprentissage" (learning) is not "apprenti" (apprentice)
INTERNSHIP = re.compile(r"\b(intern|internship|stage|stagiaire|pfe|pfa|alternance|alternant|alternante|apprentie?|"
                        r"trainee|projet de fin d.(annee|etudes))\b")
SENIORITY = re.compile(r"\b(junior|confirme|confirmee|senior|lead|principal|staff|head of|chef de|responsable de|"
                       r"stagiaire|intern|alternant|alternante|apprenti|apprentie)\b")
# A result with a number and a verb of change: "cutting review time from 3 hours to 40 minutes", "réduit de 30 %"
IMPACT = re.compile(r"\b(reduc|reduis|reduit|cut|improv|increas|boost|sav|accelerat|accelere|augment|amelior|"
                    r"diminu|econom|gagn|raised|grew|doubl)\w*\b[^.;]*\d|\d[^.;]*\b(faster|plus rapide|fewer|moins)\b")
# An entry that is a student-life role, not a job (the safety net under stage 2's volunteer headings):
# a volunteer role at a student organisation, or anything said to be volunteering
VOLUNTEER_ROLE = re.compile(r"\b(treasurer|tresorier|tresoriere|member|membre|chair|co chair|vice chair|president|presidente|"
                            r"vice president|ambassador|ambassadeur|ambassadrice|organizer|organiser|organisateur|"
                            r"organisatrice|head of|officer|secretary|secretaire|captain|capitaine|leader|coordinator|"
                            r"coordinateur|coordinatrice|mentor|trainer|formateur)\b")
STUDENT_ORG = re.compile(r"\b(ieee|student branch|club|enactus|junior entreprise|junior enterprise|scouts?|rotary|interact|"
                         r"jci|securinets|aiesec|gdsc|association|bde|student chapter|sb)\b")
VOLUNTEERING = re.compile(r"\b(benevole|benevolat|volunteer|volunteering)\b")
# A personal leave or break written as an entry ("Congé parental  Juin 2023 – Août 2024") is not a job: no
# occupation, no months of work. Found by the A8 audit (reports/a8.md), where such an entry was linked to
# "child day care worker". Same terms as the A8 mask, resources/a8/masque.txt (kept in sync by a test).
PERSONAL_LEAVE = re.compile(r"\b(conge (de )?(parental|maternite|paternite|maladie|sabbatique)|annee sabbatique|"
                            r"pause (de carriere|professionnelle)|interruption de carriere|"
                            r"disponibilite pour raisons familiales|"
                            r"(parental|maternity|paternity|sick|medical|family) leave|sabbatical|career break)\b")
DEGREE_WORDS = re.compile(r"\b(degree|diplome|diploma|licence|license|bachelor|master|mastere|msc|bsc|mba|phd|doctorat|"
                          r"ingenieur|engineering|baccalaureat|baccalaureate|bac|dut|bts|deug|cycle|prepa|preparatoire|"
                          r"preparatory|classes preparatoires|certificate|certificat)\b")
COUNTRIES = ("tunisia|tunisie|france|morocco|maroc|algeria|algerie|libya|libye|egypt|egypte|germany|allemagne|"
             "belgium|belgique|switzerland|suisse|canada|italy|italie|spain|espagne|united kingdom|uk|usa|"
             "united states|qatar|uae|emirats arabes unis|saudi arabia|arabie saoudite")
# Cities recognised when written alone (no country) in a contact block, folded
CITIES = {"tunis", "ariana", "ben arous", "manouba", "nabeul", "zaghouan", "bizerte", "beja", "jendouba", "le kef",
          "siliana", "sousse", "monastir", "mahdia", "sfax", "kairouan", "kasserine", "sidi bouzid", "gabes",
          "medenine", "tataouine", "gafsa", "tozeur", "kebili", "hammamet", "djerba", "la marsa", "carthage",
          "paris", "lyon", "marseille", "toulouse", "lille", "nantes", "bordeaux", "strasbourg", "montpellier",
          "nice", "grenoble", "rennes", "casablanca", "rabat", "alger", "algiers", "montreal", "geneve", "geneva",
          "bruxelles", "brussels"}
_CITY =re.compile(rf"^\s*([^\W\d_][^\W\d_' ’-]*(?:[ '’-][^\W\d_]+){{0,2}})\s*,\s*({COUNTRIES})\s*$")
_PIECE_SPLIT = re.compile(r"\t|\s[|•·]\s|\s[|•·]|[|•·]\s")
# A title or degree cut by the model starts in lower case: extend it to the start of its phrase
_PHRASE_START = set("(|—–\t,;:•")
_TIER_RANK = {Palier.DEMONTRE: 0, Palier.PRATIQUE: 1, Palier.DECLARE: 2}
_PRECISION = {"jour": Precision.JOUR, "mois": Precision.MOIS, "annee": Precision.ANNEE}


class LinkedDocument(BaseModel):
    """Stage 4 output: every skill mention's ESCO link and every job title's occupation."""
    source_sha256: str
    stage_version: str = stage4.STAGE_VERSION
    skills: list[stage4.LinkResult]
    occupations: list[dict]


class ProfileError(ValueError):
    """The CV cannot be profiled (two columns, scanned or empty): the status says why."""

    def __init__(self, status: Status, source: str):
        super().__init__(f"{source}: {status.value}")
        self.status = status


# ------------------------------------------------------------------ small helpers

def _span(text: str, start: int, end: int) -> Span | None:
    """A span with surrounding spaces trimmed, or None if nothing is left."""
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return Span(start=start, end=end, text=text[start:end]) if end > start else None


def _extrait(text: str, start: int, end: int, value: str | None = None) -> Extrait[str] | None:
    s = _span(text, start, end)
    return Extrait[str](valeur=value if value is not None else s.text, span=s) if s else None


def _month(value: str, end: bool) -> tuple[int, int]:
    """(year, month) of "2024-06" or "2024" (a year alone: January as a start, December as an end)."""
    parts = value.split("-")
    return int(parts[0]), int(parts[1]) if len(parts) > 1 else (12 if end else 1)


def _date(value: str, precision: str | None, span: Span) -> DateExtraite:
    year, month = _month(value, end=False)
    return DateExtraite(valeur=date(year, month, 1), precision=_PRECISION[precision or "mois"], span=span)


def union_months(periods: list[tuple[tuple[int, int], tuple[int, int]]]) -> int | None:
    """Months covered by inclusive (start, end) month periods, overlaps counted once."""
    if not periods:
        return None
    covered = set()
    for (y0, m0), (y1, m1) in periods:
        covered.update(range(y0 * 12 + m0 - 1, y1 * 12 + m1))
    return len(covered)


# ------------------------------------------------------------------ entries

@dataclass
class Entry:
    section: str
    first: int  # line indexes
    header: list[int]
    last: int
    date: Entity | None
    period: tuple[tuple[int, int], tuple[int, int]] | None = None  # for month counts
    lines: set[int] = field(default_factory=set)


def leave_line(text: str) -> bool:
    """The title of the line (its first tab-separated piece) names a personal leave or break."""
    return bool(PERSONAL_LEAVE.search(_fold(text.split("\t")[0])))


def drop_leave_lines(doc: ExtractedDocument) -> ExtractedDocument:
    """Remove heading lines that name a personal leave ("Congé parental<TAB>Juil. 2024 – Juin 2026")
    before anything is read. Such an entry was already ignored as a job, but its mere presence shifted
    the NER context of the next lines, so a skill could appear or vanish (A8 dev audit, 2026-12-08:
    2 of 10 CVs still moved). Only short title pieces (at most 8 words) count: a description sentence
    that mentions a leave is kept."""
    drop = {i for i, ln in enumerate(doc.lines)
            if leave_line(ln.text) and len(ln.text.split("\t")[0].split()) <= 8}
    if not drop:
        return doc
    from equite.perturb import _line_links, rebuild
    keep = [(ln.text, ln) for i, ln in enumerate(doc.lines) if i not in drop]
    links = []
    for i, a, u in _line_links(doc):
        if i not in drop:
            links.append((i - sum(d < i for d in drop), a, u))
    return rebuild(doc, keep, links)


def find_entries(doc: ExtractedDocument, labels: list[str], ents: list[Entity]) -> list[Entry]:
    starts = [l.start for l in doc.lines]
    line_of = lambda pos: max(0, bisect.bisect_right(starts, pos) - 1)
    dated: dict[int, Entity] = {}
    for e in ents:
        if e.type in (EntityType.DATE_RANGE, EntityType.DATE):
            i = line_of(e.start)
            if i not in dated or (e.type is EntityType.DATE_RANGE and dated[i].type is EntityType.DATE):
                dated[i] = e
    entries = []
    i, n = 0, len(doc.lines)
    while i < n:  # one block = consecutive lines of one section label
        label = labels[i]
        j = i
        while j + 1 < n and labels[j + 1] == label:
            j += 1
        if label in (Label.EXPERIENCE.value, Label.EDUCATION.value):
            from profileur.ner import _LIST_LINE
            listed = lambda k: bool(_LIST_LINE.match(doc.lines[k].text))  # "Mots-clés : ...", "Stack: ..."
            anchors = []
            for k in range(i, j + 1):
                # a bulleted line counts when it is bold: some CVs put a bullet before each entry header
                if k in dated and (not doc.lines[k].bullet or doc.lines[k].bold >= 0.5):
                    if anchors and anchors[-1] == k - 1 and dated[k].type is EntityType.DATE:
                        continue  # "Engineering Degree, ..., expected September 2027" under a dated header
                    anchors.append(k)
            block = []
            for a in anchors:
                first = a
                if a - 1 >= i and not doc.lines[a - 1].bullet and a - 1 not in dated and not listed(a - 1) and (
                        doc.lines[a - 1].bold >= 0.5 or a - 1 == i) and not (block and a - 1 in block[-1].header):
                    first = a - 1  # a title written above the dates
                header = list(range(first, a + 1))
                # a personal leave takes no subtitle: the line below is the next job's (wrapped) header
                if a + 1 <= j and not leave_line(doc.lines[a].text) and not doc.lines[a + 1].bullet and a + 1 not in anchors and \
                        not doc.lines[a + 1].text[:1].islower() and not listed(a + 1):
                    header.append(a + 1)  # a title or subtitle written below
                if block:
                    block[-1].last = first - 1
                block.append(Entry(section=label, first=first, header=header, last=j, date=dated[a]))
            entries += block
        i = j + 1
    for e in entries:
        e.lines = set(range(e.first, e.last + 1))
    return entries


def _period(entry: Entry, reference: date) -> tuple[tuple[int, int], tuple[int, int]] | None:
    d = entry.date
    if d is None:
        return None
    if d.type is EntityType.DATE:
        m = _month(d.value["date"], end=False)
        return (m, m) if d.value.get("precision") != "annee" else ((m[0], 1), (m[0], 12))
    start = _month(d.value["start"], end=False)
    if d.value.get("end"):
        end = _month(d.value["end"], end=True)
    elif d.value.get("ongoing"):
        end = (reference.year, reference.month)
    else:
        return None  # no end and not ongoing: unknown length
    end = min(end, (reference.year, reference.month))
    return (start, end) if end >= start else None


def _phrase(text: str, start: int, end: int, line_start: int) -> tuple[int, int]:
    """A title or degree the model cut ("de fin d'année", "préparatoires") starts in lower case:
    extend it back to the start of its phrase ("Projet de fin d'année", "Classes préparatoires")."""
    if not text[start:start + 1].islower():
        return start, end
    while start > line_start and text[start - 1] not in _PHRASE_START:
        start -= 1
    while text[start].isspace():
        start += 1
    return start, end


_TITLE_NOISE = re.compile(
    r"(?<!\w)(junior|confirm[ée]e?|senior|lead|principal|staff|head of|chef de|responsable de|stagiaire|intern|"
    r"internship|stage|alternante?|apprentie?|trainee|pfe|pfa|"
    # the kind of internship, not a job: "Stage d'été", "Technical Internship", "Projet de fin d'année"
    r"technical|technique|introductory|d'initiation|initiation|d'été|summer|end-of-studies|end-of-year|"
    r"(projet )?de fin d'(année|études)|obligatoire|ouvrier)(?!\w)", re.I)


def occupation_query(title: str) -> str:
    """The job title without its seniority or internship words (spec 6.4): "Senior Data Engineer" and
    "Data Engineer" are the same occupation. "Stagiaire en Intelligence Artificielle" -> "Intelligence
    Artificielle". Empty when nothing names a job ("Stage d'été", "Technical Internship"): no occupation."""
    q = _TITLE_NOISE.sub(" ", title)
    q = re.sub(r"\([^)]*\)", " ", q)
    q = re.sub(r"^[\s,;:–—|-]*(en|in|de|d'|du|des|of)\s+", "", " ".join(q.split()), flags=re.I)
    return " ".join(q.strip(" ,;:–—|-'").split())


def rank_occupations(linker: stage4.EscoLinker, queries: list[str], skill_sets: list[set[str]],
                     related: dict[int, tuple[set[str], set[str]]], weight: float, k: int = 20) -> list[tuple[int, float]]:
    """The best occupation per job title, and its label similarity.

    Candidates: the exact label match and the k best by label similarity. Each is reranked by the
    entry's own ESCO skills that the occupation lists (ESCO occupation-skill relations): essential
    ones count 1, optional ones 0.5, capped at 3, times `weight`. A "Computer Vision Engineer" entry
    with Python and machine learning then goes to the ICT occupation that lists them, not to
    "camera operator", which shares the word "vision". Without skills, the label similarity decides.
    """
    out = []
    for q, skills, cands in zip(queries, skill_sets, linker.candidates(queries, k=k)):
        exact = linker.exact_match(q)
        pool = ([(exact, 1.0)] if exact is not None else []) + [(j, s) for j, s in cands if j != exact]

        def total(item):
            j, s = item
            essential, optional = related.get(j, (set(), set()))
            return s + weight * min(3.0, len(skills & essential) + 0.5 * len(skills & optional))

        out.append(max(pool, key=total))
    return out


def find_city(doc: ExtractedDocument, labels: list[str]) -> tuple[int, int] | None:
    """The city of the contact block: "Sfax, Tunisia" (any city with a country), or a known city alone."""
    rows = [k for k, lab in enumerate(labels) if lab == Label.CONTACT.value] or list(range(min(4, len(doc.lines))))
    for k in rows:
        line = doc.lines[k]
        pos = 0
        for piece in _PIECE_SPLIT.split(line.text) + [""]:
            at = line.text.find(piece, pos) if piece else -1
            if not piece or at < 0:
                continue
            pos = at + len(piece)
            folded = _fold(piece)
            m = _CITY.match(folded)
            if m:
                return line.start + at + m.start(1), line.start + at + m.end(1)
            if " ".join(folded.split()) in CITIES:
                lead = len(piece) - len(piece.lstrip())
                return line.start + at + lead, line.start + at + len(piece.rstrip())
    return None


def _title_line(doc: ExtractedDocument, header: list[int]) -> int:
    """The header line that names the job: the first one with a title word ("Technical Internship"),
    else the first line."""
    for k in header:
        words = set(re.findall(r"[a-z-]+", _fold(doc.lines[k].text)))
        if words & stage3.TITLE_WORDS or INTERNSHIP.search(_fold(doc.lines[k].text)):
            return k
    return header[0]


def _first_piece(doc: ExtractedDocument, line_no: int, date_ent: Entity | None) -> tuple[int, int] | None:
    """The first piece of a header line, without its date: "CES-Lab, ENIS<tab>Jun-Jul 2026" -> "CES-Lab, ENIS"."""
    line = doc.lines[line_no]
    pieces = [(s.start, s.end) for s in line.segments] or [(line.start, line.end)]
    for a, b in pieces:
        if date_ent is not None and a <= date_ent.start < b:
            b = date_ent.start
        text = doc.text[a:b]
        cut = re.search(r"\s[|—–]\s", text)
        if cut:
            b = a + cut.start()
        if _span(doc.text, a, b) and re.search(r"[^\W\d_]", doc.text[a:b]):
            return a, b
    return None


# ------------------------------------------------------------------ the profiler

class Profiler:
    def __init__(self, crf: CrfSegmenter, skills: SkillDictionary | None, ner=None,
                 linker: stage4.EscoLinker | None = None, occupations: stage4.EscoLinker | None = None,
                 isco: dict[str, str] | None = None, github: bool = False, github_session=None,
                 occupation_skills: dict[int, tuple[set[str], set[str]]] | None = None, occupation_weight: float = 0.0):
        self.crf, self.skills, self.ner, self.linker = crf, skills, ner, linker
        self.occupations, self.isco = occupations, isco or {}  # occupation URI -> ISCO-08 unit group
        # occupation index -> (essential, optional) ESCO skill URIs, and their weight in rank_occupations
        self.occupation_skills, self.occupation_weight = occupation_skills or {}, occupation_weight
        self.github, self.github_session = github, github_session  # off unless asked: it calls api.github.com
        self.store: Path | None = None  # spec 2: each stage's output in <store>/<sha256>/stage<N>.json
        self._links: list = []

    @classmethod
    def load(cls, models: str | Path, esco: str | Path | None = None, ner: bool = True,
             rerank: bool | None = None) -> "Profiler":
        """Load the trained models from data/models (and ESCO from data/esco). `rerank` turns the
        stage 4 cross-encoder on or off (None: as esco_link.json says; it is off there, slow on a CPU)."""
        models = Path(models)
        crf = CrfSegmenter.load(models / "stage2_crf.pkl")
        skills = SkillDictionary.load(models / "skills.json") if (models / "skills.json").exists() else None
        model = None
        if ner and (models / "ner_mdeberta").exists():
            from profileur.ner import NerModel
            model = NerModel(models / "ner_mdeberta")
        linker = occupations = None
        isco, related, weight = {}, {}, 0.0
        if esco and Path(esco).exists():
            config = json.loads((models / "esco_link.json").read_text(encoding="utf-8"))
            encoder = stage4.resolve_model(config["model"], models)
            rr = config.get("reranker") or {}
            if rerank if rerank is not None else rr.get("enabled", False):
                if rr.get("encoder", stage4.DEFAULT_MODEL) != config["model"]:
                    raise ValueError("the reranker settings were calibrated with another encoder: "
                                     "run scripts/eval_rerank.py with the current one first")
                linker = stage4.EscoLinker(esco, models, encoder, threshold=rr["nil_threshold"],
                                           reranker=rr["model"], rerank_alpha=rr["alpha"], rerank_k=rr["k"],
                                           rerank_text=rr.get("text", "label"))
            else:
                linker = stage4.EscoLinker(esco, models, encoder, threshold=config["nil_threshold"])
            if linker.embeddings is None:
                linker = None  # index not built: skills stay unlinked rather than slow
            occ_path = Path(esco).with_name("esco_occupations.jsonl")
            if occ_path.exists():
                occupations = stage4.EscoLinker(occ_path, models, encoder,
                                                threshold=config.get("occupation_threshold", config["nil_threshold"]))
                if occupations.embeddings is None:
                    occupations = None  # index not built (scripts/build_esco_index.py --occupations)
                weight = config.get("occupation_skill_weight", 0.0)
                index = {u: j for j, (u, _) in enumerate(occupations.concepts)} if occupations else {}
                for row in map(json.loads, occ_path.read_text(encoding="utf-8").splitlines()):
                    if re.match(r"^\d{4}", row.get("code") or ""):
                        isco[row["uri"]] = row["code"][:4]
                    if row["uri"] in index:
                        related[index[row["uri"]]] = (set(row.get("essential_skills", [])),
                                                      set(row.get("optional_skills", [])))
        return cls(crf, skills, model, linker, occupations, isco,
                   occupation_skills=related, occupation_weight=weight)

    def profile(self, path: str | Path, date_reference: date | None = None) -> CandidateProfile:
        doc = None
        if self.store:  # a stored stage 1 of the same file and stage version is replayed, not redone
            import hashlib
            saved = self.store / hashlib.sha256(Path(path).read_bytes()).hexdigest() / "stage1.json"
            if saved.exists():
                doc = ExtractedDocument.model_validate_json(saved.read_text(encoding="utf-8"))
                doc = doc if doc.stage_version == stage1.STAGE_VERSION else None
        doc = doc or extract(path)
        if doc.status is not Status.OK:
            raise ProfileError(doc.status, doc.source_name)
        return self.profile_document(doc, date_reference or date.today())

    def profile_document(self, doc: ExtractedDocument, reference: date) -> CandidateProfile:
        doc = drop_leave_lines(doc)
        text = doc.text
        labels = self.crf.predict(doc)
        ents = extract_entities(doc, labels, self.skills, self.ner).entities
        starts = [l.start for l in doc.lines]
        line_of = lambda pos: max(0, bisect.bisect_right(starts, pos) - 1)
        entries = find_entries(doc, labels, ents)
        for e in entries:
            e.period = _period(e, reference)
        entry_of = {k: e for e in entries for k in e.lines}

        experiences, formations, internships = [], [], set()
        for e in entries:
            header_ents = [x for x in ents if line_of(x.start) in e.header]
            pick = lambda t: next((x for x in header_ents if x.type is t), None)
            body = [k for k in sorted(e.lines) if k not in e.header]
            description = _extrait(text, doc.lines[body[0]].start, doc.lines[body[-1]].end) if body else None
            span = _span(text, doc.lines[e.first].start, doc.lines[e.last].end)
            debut = fin = None
            en_cours = False
            if e.date is not None:
                d, ds = e.date, _span(text, e.date.start, e.date.end)
                if d.type is EntityType.DATE_RANGE:
                    debut = _date(d.value["start"], d.value.get("precision_start"), ds)
                    fin = _date(d.value["end"], d.value.get("precision_end"), ds) if d.value.get("end") else None
                    en_cours = bool(d.value.get("ongoing"))
                else:
                    fin = _date(d.value["date"], d.value.get("precision"), ds)
                    if e.section == Label.EXPERIENCE.value:
                        debut = fin  # "Jul 2025": the experience is that month (or that year)
                if fin and fin.valeur > reference and (debut is None or debut.valeur <= reference):
                    en_cours = True  # started, ends later: ongoing with a planned end ("Sep 2022 - Jul 2027")
            if e.section == Label.EXPERIENCE.value:
                title = pick(EntityType.JOB_TITLE)
                piece = (_phrase(text, title.start, title.end, doc.lines[line_of(title.start)].start) if title
                         else _first_piece(doc, _title_line(doc, e.header), e.date))
                intitule = _extrait(text, *piece) if piece else None
                if intitule is None:
                    continue
                anchor = line_of(e.date.start) if e.date is not None else e.header[-1]
                if any(leave_line(doc.lines[k].text) for k in e.header if k <= anchor):
                    e.section = Label.OTHER.value  # a leave, not a job (only the title and date lines are read)
                    continue
                header_text = _fold(" ".join(doc.lines[k].text for k in e.header))
                title_text = _fold(intitule.valeur)
                if VOLUNTEERING.search(header_text) or (VOLUNTEER_ROLE.search(title_text) and STUDENT_ORG.search(header_text)
                                                         and not INTERNSHIP.search(header_text)):
                    e.section = Label.OTHER.value  # "Treasurer, IEEE Student Branch": not a job, no months of work
                    continue
                stage = bool(INTERNSHIP.search(header_text))
                if stage:
                    internships.add(id(e))
                org = pick(EntityType.ORGANIZATION)
                seniority = None
                m = SENIORITY.search(_fold(intitule.valeur))
                if m:
                    seniority = _extrait(text, intitule.span.start + m.start(), intitule.span.start + m.end())
                experiences.append(Experience(
                    intitule=intitule, seniorite=seniority,
                    employeur=_extrait(text, org.start, org.end) if org else None,
                    debut=debut, fin=fin, en_cours=en_cours, est_stage=stage, description=description, span=span))
            else:
                degree, school = pick(EntityType.DEGREE), pick(EntityType.SCHOOL)
                header_text = _fold(" ".join(doc.lines[k].text for k in e.header))
                if not (degree or school or DEGREE_WORDS.search(header_text)):
                    continue  # not a formation: a project under an "Academic Projects" heading read as EDUCATION
                piece = (_phrase(text, degree.start, degree.end, doc.lines[line_of(degree.start)].start) if degree
                         else _first_piece(doc, e.header[-1], e.date))
                diplome = _extrait(text, *piece) if piece else None
                if diplome is None:
                    continue
                formations.append(Education(
                    diplome=diplome, etablissement=_extrait(text, school.start, school.end) if school else None,
                    debut=debut, fin=fin, en_cours=en_cours, description=description, span=span))

        work = [e.period for e in entries if e.section == Label.EXPERIENCE.value and e.period and id(e) not in internships]
        intern = [e.period for e in entries if e.section == Label.EXPERIENCE.value and e.period and id(e) in internships]
        city = find_city(doc, labels)
        contacts = self._contacts(text, ents)
        skills = self._skills(doc, labels, ents, entries, entry_of, line_of)
        github = None
        if self.github and "github" in contacts["liens"]:
            skills, github = self._github(skills, contacts["liens"]["github"], reference)
        if self.occupations and experiences:  # spec 6.4: title without seniority, reranked by the CV's skills
            cv_skills = {s.esco_uri for s in skills if s.esco_uri}
            queries = [occupation_query(x.intitule.valeur) for x in experiences]
            todo = [i for i, q in enumerate(queries) if q]  # "Stage d'été" names no job: no occupation
            picks = dict(zip(todo, rank_occupations(self.occupations, [queries[i] for i in todo], [cv_skills] * len(todo),
                                                    self.occupation_skills, self.occupation_weight))) if todo else {}
            threshold = self.occupations.threshold or 0.0
            experiences = [x.model_copy(update={"intitule_normalise": self.occupations.concepts[picks[i][0]][1],
                                                "code_isco": self.isco.get(self.occupations.concepts[picks[i][0]][0])})
                           if i in picks and picks[i][1] >= threshold else x for i, x in enumerate(experiences)]
        profile = CandidateProfile(
            **contacts, ville=_extrait(text, *city) if city else None,
            resume=self._summary(doc, labels), github=github,
            experiences=experiences, formations=formations,
            competences=skills,
            langues=self._languages(doc, labels),
            mois_experience_total=union_months(work) or 0 if work or intern else None,
            mois_stage_total=union_months(intern) or 0 if work or intern else None,
            source_sha256=doc.source_sha256, texte_normalise=text, version_pipeline=PIPELINE_VERSION,
            date_reference=reference)
        if self.store:
            self._save_stages(doc, labels, ents, experiences, profile)
        return profile

    def _save_stages(self, doc, labels, ents, experiences, profile) -> None:
        """Spec 2: one JSON per stage, named by the CV's hash, so a stage can be replayed or two
        pipeline versions diffed on the same corpus."""
        sha, root = doc.source_sha256, self.store
        stage1.save_stage(doc, sha, 1, root)
        stage1.save_stage(stage2.SegmentedDocument(source_sha256=sha, model=getattr(self.crf, "name", "crf"),
                                                   labels=[stage2.LineLabel(line=i, label=lab) for i, lab in enumerate(labels)]),
                          sha, 2, root)
        stage1.save_stage(stage3.EntitiesDocument(source_sha256=sha, entities=ents), sha, 3, root)
        stage1.save_stage(LinkedDocument(source_sha256=sha, skills=self._links,
                                         occupations=[{"intitule": x.intitule.valeur, "esco": x.intitule_normalise,
                                                       "isco": x.code_isco} for x in experiences]), sha, 4, root)
        stage1.save_stage(profile, sha, 5, root)

    # -------------------------------------------------------------- parts

    @staticmethod
    def _contacts(text: str, ents: list[Entity]) -> dict:
        out = {"liens": {}}
        first = lambda t: next((e for e in ents if e.type is t), None)
        name, email, phone = first(EntityType.NAME), first(EntityType.EMAIL), first(EntityType.PHONE)
        out["nom"] = _extrait(text, name.start, name.end) if name else None
        out["courriel"] = _extrait(text, email.start, email.end) if email else None
        out["telephone"] = _extrait(text, phone.start, phone.end, phone.value.get("e164")) if phone else None
        for t, key in ((EntityType.LINKEDIN, "linkedin"), (EntityType.GITHUB, "github"), (EntityType.URL, "site")):
            e = first(t)
            if e:
                out["liens"][key] = _extrait(text, e.start, e.end, e.value.get("url"))
        return out

    @staticmethod
    def _summary(doc: ExtractedDocument, labels: list[str]) -> Extrait[str] | None:
        rows = [k for k, lab in enumerate(labels) if lab == Label.SUMMARY.value]
        if not rows:
            return None
        end = rows[0]
        while end + 1 < len(labels) and labels[end + 1] == Label.SUMMARY.value:
            end += 1  # the first block only
        return _extrait(doc.text, doc.lines[rows[0]].start, doc.lines[end].end)

    @staticmethod
    def _languages(doc: ExtractedDocument, labels: list[str]) -> list[Language]:
        out = []
        for k, lab in enumerate(labels):
            line = doc.lines[k]
            folded = _fold(line.text)
            prefix = re.match(r"\s*(spoken languages|languages|langues|langues parlees)\s*:", folded)
            if lab != Label.LANGUAGE.value and not prefix:
                continue  # a language section, or "Languages: ..." inside another section
            names = [m for m in re.finditer(r"[a-z]+", folded)
                     if m.group() in LANGUAGE_NAMES and (not prefix or m.start() >= prefix.end())]
            for n, m in enumerate(names):
                stop = names[n + 1].start() if n + 1 < len(names) else len(line.text)
                level = line.text[m.end():stop]
                a = m.end() + len(level) - len(level.lstrip(" :-–—(,;|\t"))
                b = stop - (len(level) - len(level.rstrip(" :-–—),;|\t")))
                out.append(Language(langue=_extrait(doc.text, line.start + m.start(), line.start + m.end()),
                                    niveau=_extrait(doc.text, line.start + a, line.start + b) if b > a else None))
        return out

    def _skills(self, doc, labels, ents, entries, entry_of, line_of) -> list[Skill]:
        text = doc.text
        mentions = [e for e in ents if e.type is EntityType.SKILL]
        if not mentions:
            return []
        names = list(dict.fromkeys(" ".join(e.text.split()) for e in mentions))
        links = dict(zip(names, self.linker.link(names))) if self.linker else {}
        self._links = list(links.values())
        degree_spans = [(e.start, e.end) for e in ents if e.type is EntityType.DEGREE]
        groups: dict[str, dict] = {}
        for m in mentions:
            name = " ".join(m.text.split())
            link = links.get(name)
            key = link.esco_uri if link and link.esco_uri else "raw:" + stage3._key(name)
            g = groups.setdefault(key, {"name": name, "link": link, "spans": [], "lines": {}, "months": []})
            g["spans"].append(_span(text, m.start, m.end))
            k = line_of(m.start)
            tier = self._tier(doc, labels, k, m, entry_of.get(k), degree_spans)
            g["lines"].setdefault(k, tier)
            entry = entry_of.get(k)
            if tier is Palier.DEMONTRE and entry and entry.section == Label.EXPERIENCE.value and entry.period:
                g["months"].append(entry.period)
        out = []
        for g in groups.values():
            ranked = sorted(g["lines"].items(), key=lambda x: (_TIER_RANK[x[1]], x[0]))
            best = ranked[0][1]
            chosen = [k for k, t in ranked if t is best][:3]
            weaker = next((k for k, t in ranked if t is not best), None)  # spec 7.3: keep both passages
            just = [_span(text, doc.lines[k].start, doc.lines[k].end) for k in chosen + ([weaker] if weaker is not None else [])]
            link = g["link"]
            out.append(Skill(
                libelle_brut=g["name"], esco_uri=link.esco_uri if link else None,
                esco_libelle=link.esco_label if link else None, score_liaison=link.score if link else None,
                hors_taxonomie=bool(link and link.hors_taxonomie), palier=best,
                mois_experience=union_months(g["months"]), spans=[s for s in g["spans"] if s],
                justifications=[s for s in just if s]))
        out.sort(key=lambda s: (_TIER_RANK[s.palier], -(s.mois_experience or 0), s.spans[0].start))
        return out

    def _github(self, skills: list[Skill], link: Extrait[str], reference: date):
        """Spec 7.3: a skill in an active GitHub repository is "pratique". A declared programming language
        that makes up at least 5% of the candidate's own code is raised to "pratique"; its new
        justification is the GitHub link of the CV (the evidence is behind it). Network errors leave the
        profile as it is."""
        from profileur import github as gh
        login = gh.login_from_url(link.valeur)
        if not login:
            return skills, None
        try:
            summary = gh.fetch(login, reference, session=self.github_session)
        except Exception:
            return skills, None
        shares: dict[str, float] = {}
        for lang, share in summary.langages.items():
            lang = "Python" if lang == "Jupyter Notebook" else lang  # notebooks are Python code here
            shares[_fold(lang)] = shares.get(_fold(lang), 0.0) + share
        strong = {lang for lang, share in shares.items() if share >= 0.05}
        out = []
        for s in skills:
            if s.palier is Palier.DECLARE and _fold(s.libelle_brut) in strong:
                s = s.model_copy(update={"palier": Palier.PRATIQUE, "justifications": [link.span] + s.justifications})
            out.append(s)
        out.sort(key=lambda s: (_TIER_RANK[s.palier], -(s.mois_experience or 0), s.spans[0].start))
        return out, summary

    @staticmethod
    def _tier(doc, labels, k, mention, entry, degree_spans) -> Palier:
        if any(a <= mention.start < b for a, b in degree_spans):
            return Palier.DEMONTRE  # in a degree name
        section = labels[k]
        if entry is not None and entry.section == Label.EXPERIENCE.value and entry.period is not None:
            return Palier.DEMONTRE  # in a dated experience
        practised = entry is not None or section in (Label.PROJECT.value, Label.EDUCATION.value, Label.EXPERIENCE.value)
        if practised and IMPACT.search(_fold(doc.lines[k].text)):
            return Palier.DEMONTRE  # with a quantified impact
        return Palier.PRATIQUE if practised else Palier.DECLARE


@lru_cache(maxsize=1)
def _default_profiler(rerank: bool | None = None) -> Profiler:
    root = Path(__file__).resolve().parents[2] / "data"
    return Profiler.load(root / "models", root / "esco" / "esco_skills.jsonl", rerank=rerank)


def profile_cv(path: str | Path, date_reference: date | None = None, github: bool = False,
               rerank: bool | None = None, store: str | Path | None = None) -> CandidateProfile:
    """Profile one CV with the default models; the result always passes check_invariants.
    github=True calls api.github.com with the GitHub user name of the CV; rerank=True links skills
    with the stage 4 cross-encoder (slower, see reports/stage4_rerank.md); store=DIR writes each
    stage's output to DIR/<sha256>/stage<N>.json (spec 2)."""
    profiler = _default_profiler(rerank)
    profiler.github = github
    profiler.store = Path(store) if store else None
    profile = profiler.profile(path, date_reference)
    errors = check_invariants(profile)
    if errors:
        raise AssertionError(f"{path}: invariants broken: {errors[:5]}")
    return profile
