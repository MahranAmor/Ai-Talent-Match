"""Qdrant index of offer chunks (dense + sparse) and hybrid search aggregated per offer.

Embedded mode (a local folder) by default; pass url="http://localhost:6333" for the Docker server.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from qdrant_client import QdrantClient, models

from .encode import BgeM3
from .schema import Chunk, JobOffer, SearchFilters
from .sections import chunk_offer

COLLECTION = "offres_chunks"


def client(path: Path | None = None, url: str | None = None) -> QdrantClient:
    return QdrantClient(url=url) if url else QdrantClient(path=str(path))


def build_index(qc: QdrantClient, offers: list[JobOffer], enc: BgeM3, batch: int = 64) -> int:
    if qc.collection_exists(COLLECTION):
        qc.delete_collection(COLLECTION)
    qc.create_collection(COLLECTION, vectors_config={"dense": models.VectorParams(size=1024, distance=models.Distance.COSINE)},
                         sparse_vectors_config={"sparse": models.SparseVectorParams()})
    chunks: list[tuple[Chunk, JobOffer]] = [(c, o) for o in offers for c in chunk_offer(o)]
    for b in range(0, len(chunks), batch):
        part = chunks[b:b + batch]
        dense, sparse = enc.encode([c.text for c, _ in part])
        qc.upsert(COLLECTION, points=[
            models.PointStruct(id=b + k, vector={"dense": d, "sparse": models.SparseVector(indices=list(s), values=list(s.values()))},
                               payload=_payload(c, o))
            for k, ((c, o), d, s) in enumerate(zip(part, dense, sparse))])
    return len(chunks)


def _payload(c: Chunk, o: JobOffer) -> dict:
    return {"chunk_id": c.chunk_id, "offer_id": o.offer_id, "section": c.section, "title": o.title, "company": o.company,
            "city": (o.city or "").lower(), "country": (o.country or "").lower(), "remote": o.remote,
            "contract": o.contract, "posted": o.posted_on.toordinal() if o.posted_on else 0}


def qdrant_filter(f: SearchFilters | None) -> models.Filter | None:
    if f is None:
        return None
    must = []
    for key, vals in (("city", [v.lower() for v in f.cities]), ("country", [v.lower() for v in f.countries]),
                      ("remote", f.remote), ("contract", f.contracts)):
        if vals:
            must.append(models.FieldCondition(key=key, match=models.MatchAny(any=list(vals))))
    if f.posted_after:
        must.append(models.FieldCondition(key="posted", range=models.Range(gte=f.posted_after.toordinal())))
    return models.Filter(must=must) if must else None


def search(qc: QdrantClient, enc: BgeM3, query: str, filters: SearchFilters | None = None, k: int = 50,
           mode: str = "hybrid", chunk_k: int = 400) -> list[tuple[str, float]]:
    """Top-k offers for a query: chunk scores (RRF of dense and sparse, or one of them) max-pooled per offer."""
    dense, sparse = enc.encode([query])
    d, s = dense[0], models.SparseVector(indices=list(sparse[0]), values=list(sparse[0].values()))
    flt = qdrant_filter(filters)
    if mode == "hybrid":
        res = qc.query_points(COLLECTION, prefetch=[models.Prefetch(query=d, using="dense", limit=chunk_k, filter=flt),
                                                    models.Prefetch(query=s, using="sparse", limit=chunk_k, filter=flt)],
                              query=models.FusionQuery(fusion=models.Fusion.RRF), limit=chunk_k, with_payload=["offer_id"])
    else:
        res = qc.query_points(COLLECTION, query=d if mode == "dense" else s, using=mode, query_filter=flt, limit=chunk_k,
                              with_payload=["offer_id"])
    best: dict[str, float] = {}
    for p in res.points:
        oid = p.payload["offer_id"]
        best[oid] = max(best.get(oid, float("-inf")), p.score)
    return sorted(best.items(), key=lambda x: -x[1])[:k]
