"""A2 pre-selection. Without a dense index: BM25 over whole offers, restricted by the filters, then the level
rerank (the A2 default of reports/a2.md, kept by the A3/A4 build scripts so their frozen data reproduce).
With a dense index (offres.dense, used by the application since the model benchmark, reports/bench_fresh.md):
RRF of BM25 and dense e5-esco over the top 150 of each, then the level rerank."""
from __future__ import annotations

from .bm25 import Bm25Index
from .level import candidate_level, offer_level, rerank
from .schema import JobOffer, SearchFilters


def passes(o: JobOffer, f: SearchFilters | None) -> bool:
    if f is None:
        return True
    return ((not f.countries or (o.country or "") in f.countries) and (not f.contracts or o.contract in f.contracts)
            and (not f.remote or o.remote in f.remote) and (not f.posted_after or (o.posted_on and o.posted_on >= f.posted_after))
            and (not f.cities or (o.city or "").lower() in {c.lower() for c in f.cities}))


class Preselector:
    def __init__(self, offers: list[JobOffer], dense=None):
        self.offers = {o.offer_id: o for o in offers}
        self.bm25 = Bm25Index(offers)
        self.dense = dense
        self.levels = {oid: offer_level(o) for oid, o in self.offers.items()}

    def __call__(self, query: str, filters: SearchFilters | None, months: int | None, student: bool,
                 k: int = 50) -> list[tuple[str, float]]:
        allowed = {oid for oid, o in self.offers.items() if passes(o, filters)}
        hits = self.bm25.search(query, 150, allowed)
        if self.dense is not None:
            from .dense import rrf
            hits = rrf(hits, self.dense.search(query, 150, allowed))[:150]
        return rerank(hits, self.levels, candidate_level(months, student), k=k)
