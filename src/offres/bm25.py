"""BM25 baseline over whole offers (title + description), the reference A2 must beat by 15 %."""
from __future__ import annotations

import re

from rank_bm25 import BM25Okapi

from .importer import fold
from .schema import JobOffer

STOP = set("""a au aux avec ce ces dans de des du en et est il ils la le les leur mais ne nous on ou par pas pour qui que sa
se ses son sur un une vos votre vous the and of to in for with on at by an is are be as or our your you we will from this that
it its""".split())


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9+#]+", fold(text)) if t not in STOP and len(t) > 1]


class Bm25Index:
    def __init__(self, offers: list[JobOffer]):
        self.offers = offers
        self.bm25 = BM25Okapi([tokens(f"{o.title} {o.title} {o.description}") for o in offers])

    def search(self, query: str, k: int = 50, allowed: set[str] | None = None) -> list[tuple[str, float]]:
        scores = self.bm25.get_scores(tokens(query))
        ranked = sorted(((o.offer_id, float(s)) for o, s in zip(self.offers, scores)
                         if allowed is None or o.offer_id in allowed), key=lambda x: -x[1])
        return ranked[:k]
