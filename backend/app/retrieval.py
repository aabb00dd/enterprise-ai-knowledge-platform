import json
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from time import perf_counter, time

from qdrant_client import models
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import Principal, redis
from .config import settings
from .db import Chunk, Document
from .embedding import REVISIONS, embed, rerank
from .lexical import EQUIPMENT_PATTERN as EQUIPMENT_PATTERN
from .lexical import STOP, sparse_vector
from .lexical import tokenize as tokenize
from .schemas import SearchInput
from .storage import VECTOR_COLLECTION, vectors

REWRITES = (
    (r"\b(cadence|periodicity)\b", "interval schedule frequency"),
    (r"\b(checks?|checks cadence)\b", "inspection"),
    (r"\b(normal|usual|routine)\b", "standard"),
    (r"\b(last serviced|most recent service)\b", "last recorded service"),
    (r"\b(service log|maintenance log)\b", "service ledger"),
    (r"\b(spare part|replacement filter)\b", "filter cartridge part"),
    (r"\b(servicejournal\w*)\b", "service ledger"),
    (r"\b(felmeddeland\w*)\b", "status banner"),
    (r"\b(filterkontroll\w*)\b", "filter inspection"),
    (r"\b(standardintervall\w*)\b", "standard interval"),
)


@dataclass(frozen=True)
class Hit:
    document_id: str
    title: str
    version: str
    page: int
    excerpt: str
    score: float
    current: bool
    equipment_code: str | None


def keywords(text: str) -> set[str]:
    return {
        word
        for word in tokenize(text)
        if word not in STOP and not EQUIPMENT_PATTERN.fullmatch(word) and not word.isnumeric()
    }


def rewrite(query: str) -> str:
    extras = [replacement for pattern, replacement in REWRITES if re.search(pattern, query, re.IGNORECASE)]
    return (" ".join((query, *extras)))[:1800]


# Adapted from DV2658 Project 2520 by Abdalrahman Mohammed and Casper Aborres.
# See the repository LICENSE and documentation for source attribution.
def reciprocal_rank_fusion(
    ranked_lists: dict[str, list[str]],
    k: int = 60,
    weights: dict[str, float] | None = None,
) -> list[tuple[str, float]]:
    weights = weights or {name: 1.0 for name in ranked_lists}
    scores: defaultdict[str, float] = defaultdict(float)
    best_rank: dict[str, int] = {}
    for name, ranking in ranked_lists.items():
        for rank, chunk_id in enumerate(dict.fromkeys(ranking), start=1):
            scores[chunk_id] += weights[name] / (k + rank)
            best_rank[chunk_id] = min(best_rank.get(chunk_id, rank), rank)
    return sorted(scores.items(), key=lambda item: (-item[1], best_rank[item[0]], item[0]))


def visible_documents(principal: Principal):
    constraints = [Document.tenant == principal.tenant, Document.status != "deleting"]
    if not principal.admin:
        constraints.append(Document.visibility == "workspace")
    return select(Document).where(*constraints)


def document_for(db: Session, principal: Principal, document_id: str) -> Document | None:
    return db.scalar(visible_documents(principal).where(Document.id == document_id))


@lru_cache(maxsize=256)
def query_embedding(tenant: str, query: str) -> list[float]:
    cfg = settings()
    revision = cfg.embedding_revision or REVISIONS.get(cfg.embedding_model)
    digest = sha256(f"{tenant}\0{cfg.embedding_model}\0{revision}\0{query}".encode()).hexdigest()
    key = f"embedding:{digest}"
    try:
        if cached := redis.get(key):
            return json.loads(cached)
    except (RedisError, ValueError):
        pass
    value = embed([query])[0]
    try:
        redis.set(key, json.dumps(value, separators=(",", ":")), ex=600)
    except RedisError:
        pass
    return value


@lru_cache(maxsize=256)
def vector_rank(
    query: str,
    index_ids: tuple[str, ...],
    tenant: str,
    employee: bool,
    count: int,
    kind: str,
    epoch: int,
) -> tuple[tuple[str, float], ...]:
    filters = [
        models.FieldCondition(key="tenant", match=models.MatchValue(value=tenant)),
        models.FieldCondition(key="index_id", match=models.MatchAny(any=list(index_ids))),
    ]
    if employee:
        filters.append(models.FieldCondition(key="visibility", match=models.MatchValue(value="workspace")))
    query_vector = sparse_vector(query, query=True) if kind == "lexical" else query_embedding(tenant, query)
    if isinstance(query_vector, models.SparseVector) and not query_vector.indices:
        return ()
    points = (
        vectors()
        .query_points(
            VECTOR_COLLECTION,
            query=query_vector,
            using=kind,
            query_filter=models.Filter(must=filters),
            limit=count,
            with_payload=False,
        )
        .points
    )
    return tuple((str(point.id), point.score) for point in points)


def retrieve(db: Session, principal: Principal, args: SearchInput) -> tuple[list[Hit], float]:
    start = perf_counter()
    query = rewrite(args.query) if args.strategy in {"rewrite", "agent"} else args.query
    statement = visible_documents(principal).where(Document.status == "ready")
    if not args.include_archived:
        statement = statement.where(Document.current.is_(True))
    found_codes = list(dict.fromkeys(id_match.upper() for id_match in EQUIPMENT_PATTERN.findall(args.query)))
    codes = [args.equipment_code] if args.equipment_code else found_codes[:8]
    if codes:
        statement = statement.where(Document.equipment_code.in_(codes) | Document.equipment_code.is_(None))
    docs = list(db.scalars(statement.order_by(Document.id)).all())
    if not docs:
        return [], (perf_counter() - start) * 1000
    by_id = {doc.id: doc for doc in docs}
    candidate_count = max(18, args.limit * 3)
    index_ids = tuple(sorted(doc.index_id for doc in docs))
    scope = (query, index_ids, principal.tenant, not principal.admin, candidate_count)
    epoch = int(time() // 15)
    sparse = vector_rank(*scope, "lexical", epoch) if args.strategy != "dense" else ()
    dense = vector_rank(*scope, "dense", epoch) if args.strategy != "bm25" else ()
    if args.strategy == "bm25":
        ranked = sparse
    elif args.strategy == "dense":
        ranked = dense
    else:
        ranked = reciprocal_rank_fusion(
            {"bm25": [key for key, _ in sparse], "dense": [key for key, _ in dense]}
        )
    if not ranked:
        return [], (perf_counter() - start) * 1000
    known = {
        chunk.id: chunk
        for chunk in db.scalars(
            select(Chunk).where(Chunk.id.in_([key for key, _ in ranked]), Chunk.document_id.in_(by_id))
        )
    }
    ranked = [(key, score) for key, score in ranked if key in known]
    if ranked and args.strategy in {"rerank", "agent"}:
        rerank_ids = [key for key, _ in ranked[: min(candidate_count, 18)]]
        scores = rerank(query, [known[key].text for key in rerank_ids])
        ranked = sorted(zip(rerank_ids, scores, strict=True), key=lambda row: -row[1])

    hits = []
    seen = set()
    for chunk_id, score in ranked:
        chunk = known[chunk_id]
        location = (chunk.document_id, chunk.page)
        if location in seen:
            continue
        seen.add(location)
        doc = by_id[chunk.document_id]
        hits.append(
            Hit(
                doc.id,
                doc.title,
                doc.version,
                chunk.page,
                chunk.text,
                round(score, 7),
                doc.current,
                doc.equipment_code,
            )
        )
        if len(hits) >= args.limit:
            break
    return hits, (perf_counter() - start) * 1000
