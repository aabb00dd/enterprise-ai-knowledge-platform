from functools import lru_cache

import boto3
from botocore.config import Config
from qdrant_client import QdrantClient, models

from .config import settings

cfg = settings()
LEGACY_VECTOR_COLLECTION = "industrial_pages"
DEFAULT_VECTOR_COLLECTION = "industrial_pages_v2"
VECTOR_COLLECTION = cfg.qdrant_collection
VECTOR_SIZE = 384


@lru_cache
def objects():
    return boto3.client(
        "s3",
        endpoint_url=cfg.s3_endpoint_url,
        aws_access_key_id=cfg.s3_access_key,
        aws_secret_access_key=cfg.s3_secret_key.get_secret_value(),
        region_name=cfg.s3_region,
        config=Config(
            s3={"addressing_style": "path"},
            connect_timeout=4,
            read_timeout=12,
            retries={"max_attempts": 2, "mode": "standard"},
        ),
    )


@lru_cache
def vectors() -> QdrantClient:
    return QdrantClient(
        url=cfg.qdrant_url,
        api_key=cfg.qdrant_api_key.get_secret_value() if cfg.qdrant_api_key else None,
        timeout=10,
    )


def ensure_collection() -> None:
    client = vectors()
    if not client.collection_exists(VECTOR_COLLECTION):
        try:
            client.create_collection(
                VECTOR_COLLECTION,
                vectors_config={
                    "dense": models.VectorParams(size=VECTOR_SIZE, distance=models.Distance.COSINE)
                },
                sparse_vectors_config={"lexical": models.SparseVectorParams()},
            )
        except Exception:
            if not client.collection_exists(VECTOR_COLLECTION):
                raise
    indexed = client.get_collection(VECTOR_COLLECTION).payload_schema
    for field in ("tenant", "index_id", "document_id", "visibility", "equipment_code"):
        if field not in indexed:
            client.create_payload_index(VECTOR_COLLECTION, field, models.PayloadSchemaType.KEYWORD, wait=True)


def delete_vectors(tenant: str, *, document_id: str | None = None, index_id: str | None = None) -> None:
    if (document_id is None) == (index_id is None):
        raise ValueError("Select exactly one document or index generation")
    client = vectors()
    other = ("document_id", document_id) if document_id is not None else ("index_id", index_id)
    selector = models.FilterSelector(
        filter=models.Filter(
            must=[
                models.FieldCondition(key="tenant", match=models.MatchValue(value=tenant)),
                models.FieldCondition(key=other[0], match=models.MatchValue(value=other[1])),
            ]
        )
    )
    collections = (
        (VECTOR_COLLECTION, LEGACY_VECTOR_COLLECTION)
        if VECTOR_COLLECTION == DEFAULT_VECTOR_COLLECTION
        else (VECTOR_COLLECTION,)
    )
    for collection in collections:
        if client.collection_exists(collection):
            client.delete(collection, points_selector=selector, wait=True)
