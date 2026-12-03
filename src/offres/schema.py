"""A2 data model: a job offer as indexed, and a search request built from an A1 profile."""
from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field

Contract = Literal["CDI", "CDD", "STAGE", "ALTERNANCE", "FREELANCE", "AUTRE"]
Remote = Literal["sur_site", "hybride", "teletravail", "inconnu"]


class JobOffer(BaseModel):
    """One offer of the corpus. Recruiter contact details are masked in the description."""
    offer_id: str                       # "li-<LinkedIn jobId>"
    source: str = "linkedin"
    url: str
    scraped_on: date
    posted_on: Optional[date] = None
    title: str
    company: str
    city: Optional[str] = None
    country: Optional[str] = None
    remote: Remote = "inconnu"
    contract: Contract = "AUTRE"
    seniority: Optional[str] = None
    sector: Optional[str] = None        # LinkedIn "industries"
    language: Literal["fr", "en", "other"] = "other"
    description: str
    search_queries: list[str] = Field(default_factory=list)  # the corpus searches that returned it


class Chunk(BaseModel):
    """A semantic section of an offer, with title and company repeated in its header (spec 5.2)."""
    chunk_id: str                       # "<offer_id>#<n>"
    offer_id: str
    section: Literal["entreprise", "missions", "profil", "conditions", "autre"]
    text: str                           # header line + section text, the text that is embedded


class SearchFilters(BaseModel):
    cities: list[str] = Field(default_factory=list)
    countries: list[str] = Field(default_factory=list)
    remote: list[Remote] = Field(default_factory=list)
    contracts: list[Contract] = Field(default_factory=list)
    posted_after: Optional[date] = None
