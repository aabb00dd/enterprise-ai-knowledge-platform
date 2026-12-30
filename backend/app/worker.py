import logging
from datetime import UTC, datetime, timedelta

from celery import Celery
from qdrant_client import models
from sqlalchemy import delete, func, select, update

from .config import settings
from .db import Chunk, Document, Page, SessionLocal, uuid
from .embedding import embed
from .lexical import sparse_vector
from .pdf import UnsafeDocument
from .pdf_process import parse_pdf
from .storage import (
    VECTOR_COLLECTION,
    delete_vectors,
    ensure_collection,
    objects,
    vectors,
)

cfg = settings()
logger = logging.getLogger(__name__)
celery = Celery("knowledge", broker=cfg.redis_url)
celery.conf.update(
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_soft_time_limit=480,
    task_time_limit=510,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 900},
    beat_schedule={"recover-ingestion": {"task": "knowledge.recover_stale", "schedule": 60.0}},
)


def _window(text: str, words_per_chunk: int) -> list[str]:
    words = text.split()
    if len(words) <= words_per_chunk:
        return [text] if words else []
    overlap = min(cfg.chunk_overlap, words_per_chunk // 3)
    return [
        " ".join(words[start : start + words_per_chunk])
        for start in range(0, len(words), words_per_chunk - overlap)
        if start == 0 or start + overlap < len(words)
    ]


def chunk_text(text: str) -> list[str]:
    if len(text.split()) <= cfg.chunk_words:
        return [text] if text.strip() else []
    if not any(line.lstrip().startswith(("#", "|")) for line in text.splitlines()):
        return _window(text, cfg.chunk_words)
    chunks = []
    heading = ""
    lines = []
    table_header: list[str] = []
    count = 0

    def emit():
        if lines:
            chunks.append("\n".join(([heading] if heading else []) + lines))
        lines.clear()

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(("# ", "## ", "### ", "#### ")):
            emit()
            heading = " ".join(line.split()[: cfg.chunk_words // 3])
            table_header = []
            count = 0
            continue
        table_row = line.startswith("|") and line.endswith("|")
        if not table_row and table_header:
            table_header = []
        budget = cfg.chunk_words - len(heading.split())
        for part in _window(line, budget):
            size = len(part.split())
            if count + size > budget:
                emit()
                prefix = sum(len(row.split()) for row in table_header)
                if table_row and prefix + size <= budget:
                    lines.extend(table_header)
                    count = prefix
                else:
                    count = 0
            lines.append(part)
            count += size
        if table_row and len(table_header) < 2:
            table_header.append(line)
    emit()
    if heading and not chunks:
        chunks.append(heading)
    return chunks


def set_progress(doc_id: str, index_id: str, progress: int) -> bool:
    with SessionLocal.begin() as db:
        result = db.execute(
            update(Document)
            .where(
                Document.id == doc_id,
                Document.index_id == index_id,
                Document.status.in_(("queued", "processing")),
            )
            .values(status="processing", progress=progress, job_touched_at=func.now())
        )
        return result.rowcount == 1


def materialize(doc_id: str, index_id: str) -> None:
    with SessionLocal() as db:
        doc = db.get(Document, doc_id)
        if not doc or doc.index_id != index_id or doc.status not in {"queued", "processing"}:
            return
        tenant, key, visibility, equipment_code = (
            doc.tenant,
            doc.object_key,
            doc.visibility,
            doc.equipment_code,
        )
    if not set_progress(doc_id, index_id, 10):
        return
    body = objects().get_object(Bucket=cfg.s3_bucket, Key=key)["Body"]
    try:
        data = body.read(cfg.max_upload_mb * 1024 * 1024 + 1)
        pages = parse_pdf(data)
    finally:
        body.close()
    if not set_progress(doc_id, index_id, 35):
        return
    chunks = [
        Chunk(id=uuid(), document_id=doc_id, page=page, text=chunk)
        for page, text in pages
        for chunk in chunk_text(text)
    ]
    if not chunks or len(chunks) > 2500:
        raise UnsafeDocument("PDF has no usable passages or exceeds the passage limit")
    ensure_collection()
    points = []
    for offset in range(0, len(chunks), 24):
        batch = chunks[offset : offset + 24]
        vectors_batch = embed([chunk.text for chunk in batch])
        points.extend(
            models.PointStruct(
                id=chunk.id,
                vector={"dense": vector, "lexical": sparse_vector(chunk.text)},
                payload={
                    "tenant": tenant,
                    "document_id": doc_id,
                    "index_id": index_id,
                    "page": chunk.page,
                    "visibility": visibility,
                    "equipment_code": equipment_code,
                },
            )
            for chunk, vector in zip(batch, vectors_batch, strict=True)
        )
    # Publication, deletion and supersession lock the same document metadata.
    with SessionLocal.begin() as db:
        doc = db.scalar(select(Document).where(Document.id == doc_id).with_for_update())
        if not doc or doc.index_id != index_id or doc.status != "processing":
            return
        delete_vectors(tenant, index_id=index_id)
        for offset in range(0, len(points), 128):
            vectors().upsert(VECTOR_COLLECTION, points=points[offset : offset + 128], wait=True)
        db.execute(delete(Chunk).where(Chunk.document_id == doc_id))
        db.execute(delete(Page).where(Page.document_id == doc_id))
        db.add_all([Page(document_id=doc_id, number=number, text=text) for number, text in pages])
        db.add_all(chunks)
        if doc.requested_current:
            db.execute(
                update(Document)
                .where(
                    Document.tenant == tenant,
                    Document.title_key == doc.title_key,
                    Document.id != doc_id,
                    Document.current.is_(True),
                    Document.created_at <= doc.created_at,
                )
                .values(current=False, requested_current=False)
            )
        newer = db.scalar(
            select(Document.id)
            .where(
                Document.tenant == tenant,
                Document.title_key == doc.title_key,
                Document.current.is_(True),
                Document.status == "ready",
                Document.created_at > doc.created_at,
            )
            .limit(1)
        )
        doc.current = bool(doc.requested_current and not newer)
        doc.status, doc.progress, doc.error = "ready", 100, None
        doc.storage_bytes = len(data)
    logger.info("document_indexed id=%s pages=%s chunks=%s", doc_id, len(pages), len(chunks))


def mark_failed(doc_id: str, index_id: str, error: str) -> None:
    with SessionLocal.begin() as db:
        db.execute(
            update(Document)
            .where(Document.id == doc_id, Document.index_id == index_id, Document.status == "processing")
            .values(status="failed", error=error)
        )


@celery.task(bind=True, name="knowledge.index", max_retries=2)
def index_document(self, doc_id: str, index_id: str) -> None:
    try:
        materialize(doc_id, index_id)
    except UnsafeDocument as exc:
        mark_failed(doc_id, index_id, str(exc))
    except Exception as exc:
        logger.error("document_index_error id=%s error_type=%s", doc_id, type(exc).__name__)
        if self.request.retries < self.max_retries:
            raise self.retry(countdown=2 ** (self.request.retries + 1)) from exc
        mark_failed(doc_id, index_id, "Indexing failed. Check dependencies and retry reindexing.")


@celery.task(name="knowledge.purge", autoretry_for=(Exception,), retry_backoff=True, max_retries=5)
def purge_document(doc_id: str) -> None:
    with SessionLocal.begin() as db:
        doc = db.scalar(select(Document).where(Document.id == doc_id).with_for_update())
        if doc is None or doc.status != "deleting":
            return
        delete_vectors(doc.tenant, document_id=doc.id)
        objects().delete_object(Bucket=cfg.s3_bucket, Key=doc.object_key)
        db.delete(doc)


@celery.task(name="knowledge.purge_index", autoretry_for=(Exception,), retry_backoff=True, max_retries=5)
def purge_index(tenant: str, index_id: str) -> None:
    delete_vectors(tenant, index_id=index_id)


@celery.task(name="knowledge.recover_stale")
def recover_stale() -> int:
    cutoff = datetime.now(UTC) - timedelta(minutes=20)
    with SessionLocal.begin() as db:
        stale = list(
            db.scalars(
                select(Document)
                .where(
                    Document.status.in_(("queued", "processing", "deleting")),
                    Document.job_touched_at < cutoff,
                )
                .order_by(Document.job_touched_at, Document.id)
                .limit(32)
                .with_for_update(skip_locked=True)
            )
        )
        for doc in stale:
            if doc.status == "deleting":
                purge_document.apply_async(args=(doc.id,), retry=False)
            else:
                index_document.apply_async(args=(doc.id, doc.index_id), retry=False)
            doc.job_touched_at = func.now()
    if stale:
        logger.info("ingestion_jobs_recovered count=%s", len(stale))
    return len(stale)
