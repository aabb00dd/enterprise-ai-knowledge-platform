"""Copy active PostgreSQL chunks to the named sparse+dense collection."""

from qdrant_client import models
from sqlalchemy import select

from .db import Chunk, Document, SessionLocal
from .embedding import embed
from .lexical import sparse_vector
from .storage import (
    DEFAULT_VECTOR_COLLECTION,
    LEGACY_VECTOR_COLLECTION,
    VECTOR_COLLECTION,
    ensure_collection,
    vectors,
)


def migrate() -> tuple[int, int]:
    ensure_collection()
    client = vectors()
    has_legacy = VECTOR_COLLECTION == DEFAULT_VECTOR_COLLECTION and client.collection_exists(
        LEGACY_VECTOR_COLLECTION
    )
    copied = embedded = 0
    with SessionLocal() as db:
        statement = (
            select(Chunk, Document)
            .join(Document, Document.id == Chunk.document_id)
            .where(Document.status == "ready")
            .order_by(Chunk.id)
            .execution_options(yield_per=96)
        )
        for batch in db.execute(statement).partitions(96):
            ids = [chunk.id for chunk, _ in batch]
            already = {str(point.id) for point in client.retrieve(VECTOR_COLLECTION, ids=ids)}
            missing = [(chunk, doc) for chunk, doc in batch if chunk.id not in already]
            if not missing:
                continue
            legacy = (
                {
                    str(point.id): point.vector
                    for point in client.retrieve(
                        LEGACY_VECTOR_COLLECTION,
                        ids=[chunk.id for chunk, _ in missing],
                        with_vectors=True,
                        with_payload=False,
                    )
                    if isinstance(point.vector, list) and point.vector
                }
                if has_legacy
                else {}
            )
            absent = [chunk for chunk, _ in missing if chunk.id not in legacy]
            if absent:
                inferred = embed([chunk.text for chunk in absent])
                legacy.update({chunk.id: value for chunk, value in zip(absent, inferred, strict=True)})
            client.upsert(
                VECTOR_COLLECTION,
                points=[
                    models.PointStruct(
                        id=chunk.id,
                        vector={"dense": legacy[chunk.id], "lexical": sparse_vector(chunk.text)},
                        payload={
                            "tenant": doc.tenant,
                            "index_id": doc.index_id,
                            "document_id": doc.id,
                            "visibility": doc.visibility,
                            "equipment_code": doc.equipment_code,
                            "page": chunk.page,
                        },
                    )
                    for chunk, doc in missing
                ],
                wait=True,
            )
            copied += len(missing) - len(absent)
            embedded += len(absent)
    return copied, embedded


if __name__ == "__main__":
    copied, embedded = migrate()
    print(f"Qdrant migration copied {copied} dense vectors and generated {embedded}.")
