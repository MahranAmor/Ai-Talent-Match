"""Text augmentation for stage 3 level 3: training CVs rewritten with the entry formats of real CVs.

The overfitting check (reports/overfitting.md) showed the model learned the generator's way of
writing entries and missed formats real CVs use: "Company | Title | mission", a title under the
company line, entries as bullets, "Title at Company." sentences, "ABBR – School full name",
"Company (Title)". This module writes extra training text from the JSON profiles of TRAINING CVs
only, each entry in a randomly chosen format. Every span is recorded while its line is built, so
the labels are exact by construction (tests/test_ner.py checks it). Dev and test CVs never pass here.
"""
import random
import re
from dataclasses import dataclass, field

from profileur.extract import normalize_text

MONTHS = {"en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
          "fr": ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]}
PRESENT = {"en": ["Present", "Current", "Now"], "fr": ["Présent", "Aujourd'hui", "En cours"]}
TITLES = {
    "en": {"experience": ["Experience", "Work Experience", "Professional Experience", "EXPERIENCE", "Internships"],
           "education": ["Education", "EDUCATION", "Academic Background", "Education & Training"],
           "projects": ["Projects", "Academic Projects", "PROJECTS"],
           "skills": ["Skills", "Technical Skills", "SKILLS"]},
    "fr": {"experience": ["Expérience", "Expériences professionnelles", "EXPÉRIENCES PROFESSIONNELLES", "Stages"],
           "education": ["Formation", "FORMATION", "Parcours académique", "Études"],
           "projects": ["Projets", "Projets académiques", "PROJETS"],
           "skills": ["Compétences", "Compétences techniques", "COMPÉTENCES"]},
}
AT = {"en": " at ", "fr": " chez "}
DISTINCTION = {"en": ["", "", " – Very Good distinction", " (With honours)"],
               "fr": ["", "", " – Mention Très Bien", " – Mention : Bien"]}


def clean(s: str) -> str:
    return normalize_text((s or "").replace("**", ""))


@dataclass
class _Line:
    start: int
    end: int
    text: str


@dataclass
class AugmentedDoc:
    """Just what the model's windows need: the text and its lines (stage 1 shape)."""
    text: str = ""
    lines: list = field(default_factory=list)
    spans: list = field(default_factory=list)
    source_sha256: str = ""

    def add(self, *parts) -> None:
        """One line from (text, entity type or None) parts."""
        if self.lines:
            self.text += "\n"
        start = len(self.text)
        for part, typ in parts:
            if typ and part:
                self.spans.append((len(self.text), len(self.text) + len(part), typ))
            self.text += part
        self.lines.append(_Line(start, len(self.text), self.text[start:]))


def date_range(x: dict, lang: str, rng: random.Random, style: str) -> str:
    def one(d):
        if d == "present" or d is None:
            return rng.choice(PRESENT[lang])
        y, m = d.split("-")
        return {"num": f"{m}/{y}", "dot": f"{m}.{y}", "mon": f"{MONTHS[lang][int(m) - 1]} {y}", "year": y}[style]
    if not x.get("start"):
        return ""
    end = x.get("end")
    if end == x["start"]:
        return one(x["start"])
    return f"{one(x['start'])} – {one(end)}"


def _abbreviation(school: str) -> tuple[str, str] | None:
    m = re.search(r"\(([A-Z][A-Za-z'’.-]{1,12})\)\s*$", school)
    return (m.group(1), school[:m.start()].strip()) if m else None


def augment(p: dict, lang: str, rng: random.Random, negatives: bool = False) -> AugmentedDoc:
    d = AugmentedDoc()
    style = rng.choice(["num", "dot", "mon", "year"])
    sep = rng.choice(["\t", "\t", "  "])  # dates usually far right, sometimes just spaced
    d.add((clean(p["full_name"]), None))
    d.add((f"{p['phone']} | {p['email']}", None))

    d.add((rng.choice(TITLES[lang]["experience"]), None))
    for x in p["experience"]:
        role, company = clean(x["role"][lang]), clean(x["company"])
        mission, city = clean((x.get("subtitle") or {}).get(lang)), clean(x["location"][lang]).split(",")[0]
        dates = date_range(x, lang, rng, style)
        fmt = rng.randrange(8)
        if fmt == 0:    # Nordiq | AI Automation Intern | Case study    Jun 2026 - Aug 2026
            d.add((company, "ORGANIZATION"), (" | ", None), (role, "JOB_TITLE"), (f" | {mission}" if mission else "", None), (sep + dates, None))
        elif fmt == 1:  # CES-Lab, ENIS    Jun–Jul 2026 / Technical Internship — HeartScope-IA: ...
            d.add((company, "ORGANIZATION"), (f", {city}{sep}{dates}", None))
            d.add((role, "JOB_TITLE"), (f" — {mission}" if mission else "", None))
        elif fmt == 2:  # • Stagiaire Data Science – HBC, Sfax    07/2026 – 09/2026
            d.add(("• ", None), (role, "JOB_TITLE"), (" – ", None), (company, "ORGANIZATION"), (f", {city}{sep}{dates}", None))
        elif fmt == 3:  # AI Engineer Intern at Qalamtech Software (Jul 2026 – Aug 2026)
            d.add((role, "JOB_TITLE"), (AT[lang], None), (company, "ORGANIZATION"), (f" ({dates})", None))
        elif fmt == 4:  # Société Nexsoft (Stage d'été)    Juin - Juillet 2025
            d.add((company, "ORGANIZATION"), (" (", None), (role, "JOB_TITLE"), (f"){sep}{dates}", None))
        elif fmt == 5:  # Machine Learning Intern, Fernlab Consulting — Ariana    Jul 2025 – Aug 2025
            d.add((role, "JOB_TITLE"), (", ", None), (company, "ORGANIZATION"), (f" — {city}{sep}{dates}", None))
        elif fmt == 6:  # Treasurer of the ENET'Com Aeromodelling Club. (a sentence)
            d.add(("• " if rng.random() < 0.5 else "", None), (role, "JOB_TITLE"), (AT[lang], None), (company, "ORGANIZATION"), (".", None))
        else:           # Qalamtech Software — AI Engineer Intern    Jul. 2026 – Aug. 2026 (the generator's own format)
            d.add((company, "ORGANIZATION"), (" — ", None), (role, "JOB_TITLE"), (sep + dates, None))
        for b in x["bullets"][: rng.randint(1, len(x["bullets"]))]:
            d.add((rng.choice(["• ", "– ", "▷ ", ""]), None), (clean(b[lang]), None))

    d.add((rng.choice(TITLES[lang]["education"]), None))
    for x in p["education"]:
        school, degree = clean(x["institution"][lang]), clean(x["degree"][lang])
        city = clean(x["location"][lang]).split(",")[0]
        dates = date_range(x, lang, rng, style)
        extra = rng.choice(DISTINCTION[lang])
        ab = _abbreviation(school)
        fmt = rng.randrange(6)
        if fmt == 0:    # school then degree
            d.add((school, "SCHOOL"), (sep + dates, None))
            d.add((degree, "DEGREE"), (extra, None))
        elif fmt == 1:  # Licence en Informatique – ESC Sfax    2021 – 2024
            d.add(("• " if rng.random() < 0.5 else "", None), (degree, "DEGREE"), (" – ", None), (school, "SCHOOL"), (f", {city}{sep}{dates}", None))
        elif fmt == 2:  # Septembre 2024 - présent : Ingénierie des données - (ENET'Com SFAX)
            d.add((f"{dates} : ", None), (degree, "DEGREE"), (" - (", None), (ab[0] + " " + city.upper() if ab else school, "SCHOOL"), (")", None))
        elif fmt == 3 and ab:  # ENET'Com – National School of Electronics ... (one school)
            d.add((f"{ab[0]} – {ab[1]}", "SCHOOL"), (sep + dates, None))
            d.add((degree, "DEGREE"), (extra, None))
        elif fmt == 4:  # Engineering Degree, Software Engineering, INSAT    2027
            d.add((degree, "DEGREE"), (", ", None), (school, "SCHOOL"), (sep + dates, None))
        else:           # degree then school
            d.add((degree, "DEGREE"), (sep + dates, None))
            d.add((school, "SCHOOL"), (f", {city}", None))

    d.add((rng.choice(TITLES[lang]["projects"]), None))
    for x in p["projects"]:
        title, context = clean(x["title"][lang]), clean((x.get("context") or {}).get(lang))
        d.add((title, None), (f" | {context}" if context else "", None), (sep + date_range(x, lang, rng, style), None))
        for b in x["bullets"][:1]:
            d.add(("• ", None), (clean(b[lang]), None))
    if negatives and rng.random() < 0.7:
        from build_skills import profile_skills
        named_lines(d, profile_skills(p, lang), lang, rng)

    d.add((rng.choice(TITLES[lang]["skills"]), None))
    for g in p["skills"]:
        items = [clean(i) for i in g["items"][lang]]
        parts = [("• " if rng.random() < 0.4 else "", None), (clean(g["label"][lang]) + rng.choice([": ", " : "]), None)]
        for k, item in enumerate(items):
            parts += [(", " if k else "", None), (item, "SKILL")]
        d.add(*parts)
    return d


# Invented project and event names (none is a skill): real CVs name their projects ("Projet :
# X (ACR)", "Built X, a ... assistant") and events ("IEEE ABC 13 Challenge"); the model read those
# names as skills (reports/stage3_level3.md). These lines teach them as "not an entity".
NAME_A = ["Code", "Paper", "Plant", "Fleet", "Med", "Agri", "Lex", "Cardio", "Derm", "Task", "Insight", "Talent",
          "Hire", "Path", "Edu", "Shop", "Trip", "Health", "Farm", "Water", "Grid", "Legal", "Crop", "Note"]
NAME_B = ["Compass", "Pilot", "Hub", "Lens", "Scope", "Mind", "Sense", "Wave", "Guard", "Mate", "Track", "Wise",
          "Board", "Link", "Check", "Desk", "Cast", "Nest", "Pulse", "Forge"]
KIND = {"en": ["System", "Platform", "Assistant", "Manager", "Analyzer", "Portal"],
        "fr": ["System", "Platform", "Assistant", "Manager", "Suite", "Portal"]}
DOMAIN = {"en": ["medical triage", "legal search", "crop monitoring", "hiring", "invoice processing", "tutoring"],
          "fr": ["triage médical", "recherche juridique", "suivi des cultures", "recrutement", "traitement de factures",
                 "soutien scolaire"]}
EVENT = {"en": ["Technical Challenge", "Hackathon", "Congress 2.0", "Innovation Challenge"],
         "fr": ["Challenge technique", "Hackathon", "Congrès 2.0", "Concours d'innovation"]}


def _invented_name(rng: random.Random) -> tuple[str, str]:
    a, b = rng.choice(NAME_A), rng.choice(NAME_B)
    form = rng.randrange(3)
    if form == 0:
        return a + b, (a[0] + b[0]).upper() + rng.choice(["", "S", "A"])
    if form == 1:
        return f"XAI-{b}", ""
    words = [a, b, rng.choice(KIND["en"])]
    return " ".join(words), "".join(w[0] for w in words).upper()


def named_lines(d: AugmentedDoc, skills: list[str], lang: str, rng: random.Random) -> None:
    """One or two project or event lines with invented names, unlabelled; a skill in them is labelled."""
    for _ in range(rng.choice([1, 1, 2])):
        name, acr = _invented_name(rng)
        skill = clean(rng.choice(skills)) if skills else "Python"
        dom = rng.choice(DOMAIN[lang])
        event = "".join(rng.choice("ABCDEFGHIKLMNPRSTUY") for _ in range(rng.choice([2, 3, 4]))) + "YP"
        kind = rng.randrange(5)
        if kind == 0:
            d.add(("Projet : " if lang == "fr" else "Project: ", None), (name, None), (f" ({acr})" if acr else "", None))
        elif kind == 1:
            if lang == "fr":
                d.add(("• Développement de ", None), (name, None), (f", un assistant de {dom} basé sur ", None),
                      (skill, "SKILL"), (".", None))
            else:
                d.add(("• Built ", None), (name, None), (f", a {dom} assistant built with ", None), (skill, "SKILL"), (".", None))
        elif kind == 2:
            n = rng.randint(2, 15)
            if lang == "fr":
                d.add((f"Classé {rng.choice(['1er', '2e', '3e', '4e'])} au {rng.choice(EVENT['fr'])} IEEE {event} {n}", None))
            else:
                d.add((f"Ranked {rng.choice(['first', 'second', 'third', 'fourth'])} at the IEEE {event} {n} "
                       f"{rng.choice(EVENT['en'])}", None))
        elif kind == 3:
            if lang == "fr":
                d.add((f"Compétition nationale {event} : 2e place obtenue avec le projet ", None), (name, None), (".", None))
            else:
                d.add((f"National {event} competition: second place with the project ", None), (name, None), (".", None))
        else:
            d.add(("Mots-clés : " if lang == "fr" else "Keywords: ", None), (name, None), (", ", None), (skill, "SKILL"))


def label_skills(d: AugmentedDoc, p: dict, lang: str) -> None:
    """Skills also appear inside bullets: label every occurrence, as ner_data does for real
    training CVs, so a skill in a sentence is never taught as "not a skill"."""
    from build_skills import profile_skills
    from ner_data import find_spans
    found, _, _ = find_spans(d.text, [(clean(s), "SKILL") for s in profile_skills(p, lang)])
    taken = d.spans
    d.spans = sorted(taken + [s for s in found if not any(s[0] < t[1] and t[0] < s[1] for t in taken)])


def augmented(profiles, variants: int = 1, seed: int = 0, negatives: bool = False):
    """Yield (doc, spans) for each training profile, language and variant. `negatives` adds lines
    naming invented projects and events, unlabelled (named_lines)."""
    for p in profiles:
        for lang in ("fr", "en"):
            for v in range(variants):
                d = augment(p, lang, random.Random(f"{seed}-{p['id']}-{lang}-{v}"), negatives)
                label_skills(d, p, lang)
                d.source_sha256 = f"aug-{p['id']}-{lang}-{v}"
                yield d, d.spans
