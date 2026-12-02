"""CandidateProfile: the single schema shared by the API, downstream agents and tests.

Every value read from the CV carries the span it came from in `texte_normalise`.
Partial dates are stored on the first day of their period, with their precision alongside.
"""
from datetime import date
from enum import Enum
from typing import Generic, Iterator, TypeVar

from pydantic import BaseModel, Field, model_validator

from profileur.github import GithubSummary

T = TypeVar("T")


class Span(BaseModel):
    start: int = Field(ge=0)
    end: int
    text: str  # verbatim, never rephrased

    @model_validator(mode="after")
    def _end_after_start(self) -> "Span":
        if self.end <= self.start:
            raise ValueError("span end must be greater than start")
        return self


class Extrait(BaseModel, Generic[T]):
    """A value together with the passage of the CV that supports it."""

    valeur: T
    span: Span


class Precision(str, Enum):
    JOUR = "jour"
    MOIS = "mois"
    ANNEE = "annee"


class DateExtraite(BaseModel):
    valeur: date
    precision: Precision
    span: Span


class Palier(str, Enum):
    DEMONTRE = "demontre"
    PRATIQUE = "pratique"
    DECLARE = "declare"


class Skill(BaseModel):
    libelle_brut: str  # as written in the CV
    esco_uri: str | None = None  # None when out of taxonomy
    esco_libelle: str | None = None
    score_liaison: float | None = None
    hors_taxonomie: bool = False
    palier: Palier
    mois_experience: int | None = None  # union of periods, not their sum
    spans: list[Span] = Field(min_length=1)  # every occurrence in the CV
    justifications: list[Span] = Field(min_length=1)  # the passages behind the tier


class Experience(BaseModel):
    intitule: Extrait[str]
    intitule_normalise: str | None = None
    code_isco: str | None = Field(default=None, pattern=r"^\d{4}$")
    seniorite: Extrait[str] | None = None
    employeur: Extrait[str] | None = None
    debut: DateExtraite | None = None
    fin: DateExtraite | None = None
    en_cours: bool = False
    est_stage: bool = False
    description: Extrait[str] | None = None  # source text, not rephrased
    span: Span


class Education(BaseModel):
    diplome: Extrait[str]
    etablissement: Extrait[str] | None = None
    debut: DateExtraite | None = None
    fin: DateExtraite | None = None
    en_cours: bool = False
    description: Extrait[str] | None = None
    span: Span


class Language(BaseModel):
    langue: Extrait[str]
    niveau: Extrait[str] | None = None


class CandidateProfile(BaseModel):
    nom: Extrait[str] | None = None  # None rather than invented
    courriel: Extrait[str] | None = None
    telephone: Extrait[str] | None = None
    ville: Extrait[str] | None = None
    liens: dict[str, Extrait[str]] = Field(default_factory=dict)
    resume: Extrait[str] | None = None
    experiences: list[Experience] = Field(default_factory=list)
    formations: list[Education] = Field(default_factory=list)
    competences: list[Skill] = Field(default_factory=list)
    langues: list[Language] = Field(default_factory=list)
    mois_experience_total: int | None = None  # excludes internships
    mois_stage_total: int | None = None
    github: GithubSummary | None = None  # only when enrichment was asked for (profileur.github)
    # traceability
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    texte_normalise: str
    version_pipeline: str
    date_reference: date  # an input: "ongoing" is computed up to this date, so reruns match


def iter_spans(node: object) -> Iterator[Span]:
    """Yield every Span in a model, so that fields added later are checked automatically."""
    if isinstance(node, Span):
        yield node
    elif isinstance(node, BaseModel):
        for name in type(node).model_fields:
            yield from iter_spans(getattr(node, name))
    elif isinstance(node, dict):
        for value in node.values():
            yield from iter_spans(value)
    elif isinstance(node, list):
        for value in node:
            yield from iter_spans(value)


def _truncate(d: date, precision: Precision) -> tuple[int, ...]:
    if precision is Precision.ANNEE:
        return (d.year,)
    if precision is Precision.MOIS:
        return (d.year, d.month)
    return (d.year, d.month, d.day)


def _coarser(a: Precision, b: Precision) -> Precision:
    order = [Precision.ANNEE, Precision.MOIS, Precision.JOUR]
    return min(a, b, key=order.index)


def _is_after(a: DateExtraite, b: DateExtraite) -> bool:
    """Compare at the coarser precision: "2021" is not before "mars 2021"."""
    p = _coarser(a.precision, b.precision)
    return _truncate(a.valeur, p) > _truncate(b.valeur, p)


def _is_future(d: DateExtraite, reference: date) -> bool:
    return _truncate(d.valeur, d.precision) > _truncate(reference, d.precision)


def check_invariants(profile: CandidateProfile) -> list[str]:
    """Return the violated invariants (spec, section 8.2). An empty list means the profile is sound."""
    errors = []

    # 1. Every span points into the text
    for span in iter_spans(profile):
        if profile.texte_normalise[span.start:span.end] != span.text:
            errors.append(f"span [{span.start}:{span.end}] does not match the text")

    # 2. Dates are ordered, and none is in the future outside an ongoing period
    for item in [*profile.experiences, *profile.formations]:
        if item.debut and item.fin and _is_after(item.debut, item.fin):
            errors.append(f"end before start at [{item.span.start}:{item.span.end}]")
        dates = [d for d in (item.debut, item.fin) if d]
        if not item.en_cours and any(_is_future(d, profile.date_reference) for d in dates):
            errors.append(f"future date at [{item.span.start}:{item.span.end}]")

    # 3. Every skill has a non-empty justification
    for skill in profile.competences:
        if not any(j.text.strip() for j in skill.justifications):
            errors.append(f"empty justification for {skill.libelle_brut!r}")

    return errors
