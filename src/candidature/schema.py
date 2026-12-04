"""A4 data model (spec 5.2): one schema for the generation constraint, the verifier and the tests.

A generated application is a list of units: the sentences of the tailored summary, the rewritten
bullets of the relevant experiences, and the sentences of the cover letter body. The greeting and
the closing come from a fixed template (generate.py) and are not units.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Section = Literal["resume", "experience", "lettre"]


class Passage(BaseModel):
    pid: str                 # "P3" for the CV, "O2" for the offer
    text: str
    source: Literal["cv", "offre"]
    block: int = 0           # CV block: one experience, project, degree or section (passages.cv_passages)
    ctx: str = ""            # the block's heading line (employer, title, dates), "" for section blocks

    def premise(self) -> str:
        """The passage with its block heading, so that the verifier sees where a fact comes from."""
        return f"{self.ctx} : {self.text}" if self.ctx and self.ctx != self.text else self.text


class Sentence(BaseModel):
    texte: str
    sources: list[str] = Field(default_factory=list, description="ids of the CV passages that back this sentence, e.g. P3")


class ExperienceBlock(BaseModel):
    intitule: str = Field(description="the job title and employer, as in the CV")
    puces: list[Sentence]


class Paragraph(BaseModel):
    phrases: list[Sentence]


class GeneratedApplication(BaseModel):
    """What the model must return in the schema-constrained conditions."""
    resume: list[Sentence] = Field(description="2 to 3 sentences: the candidate seen from this offer")
    experiences: list[ExperienceBlock] = Field(description="the 2 experiences or projects most relevant to the offer")
    lettre: list[Paragraph] = Field(description="the letter body, 3 paragraphs, no greeting and no closing")


class Unit(BaseModel):
    """One graded unit: a sentence or a bullet, with where it sits and what the verifier found."""
    section: Section
    group: int = 0           # paragraph or experience index
    texte: str
    sources: list[str] = Field(default_factory=list)
    p_entail: Optional[float] = None
    p_contra: Optional[float] = None
    evidence: list[str] = Field(default_factory=list)   # passage ids the verifier compared it with
    qualifiers: list[str] = Field(default_factory=list)  # inflating words absent from the CV (rules.py)
    supported: Optional[bool] = None
    rewritten_from: Optional[str] = None
    removed: bool = False


class Application(BaseModel):
    app_id: str
    condition: str
    lang: Literal["fr", "en"]
    offer_id: str
    units: list[Unit]
    raw: str = ""            # the model's answer, kept to debug parsing
    seconds: float = 0.0
    parse_ok: bool = True

    def kept(self) -> list[Unit]:
        return [u for u in self.units if not u.removed]
