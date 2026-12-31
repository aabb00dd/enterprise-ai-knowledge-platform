import logging
from hashlib import sha256
from typing import Annotated, Literal

from botocore.exceptions import BotoCoreError, ClientError
from botocore.response import StreamingBody
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.types import Receive, Scope, Send

from .auth import Principal, actor, admin, audit
from .config import settings
from .db import Document, Equipment, Page, session, uuid
from .retrieval import document_for, visible_documents
from .schemas import UploadMetadata
from .storage import objects
from .worker import index_document, purge_document, purge_index

cfg = settings()
logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["documents"])
DOCUMENT_FIELDS = (
    "id",
    "title",
    "version",
    "visibility",
    "equipment_code",
    "current",
    "status",
    "progress",
    "error",
    "created_at",
)


def summary(doc: Document) -> dict:
    return {field: getattr(doc, field) for field in DOCUMENT_FIELDS}


def lookup(db: Session, principal: Principal, document_id: str) -> Document:
    doc = document_for(db, principal, document_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


def enqueue(doc: Document) -> None:
    generation = doc.index_id
    try:
        index_document.delay(doc.id, generation)
    except Exception as exc:
        # Metadata remains queued so the periodic recovery task can republish it.
        logger.error("document_queue_error id=%s error_type=%s", doc.id, type(exc).__name__)


def enforce_workspace_quota(db: Session, tenant: str, upload_bytes: int | None = None) -> None:
    # Authenticated writes and explicit reindexes serialize quota checks per workspace.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(tenant, 0))))
    criteria = Document.tenant == tenant
    pending = func.count().filter(Document.status.in_(("queued", "processing")))
    if upload_bytes is None:
        in_flight = db.scalar(select(pending).where(criteria))
    else:
        legacy_size = cfg.max_upload_mb * 1024 * 1024
        in_flight, count, used = db.execute(
            select(
                pending,
                func.count(),
                func.coalesce(func.sum(func.coalesce(Document.storage_bytes, legacy_size)), 0),
            ).where(criteria)
        ).one()
        if (
            count >= cfg.workspace_max_documents
            or used + upload_bytes > cfg.workspace_max_storage_mb * 1024 * 1024
        ):
            raise HTTPException(409, "This workspace has reached its document storage quota")
    if in_flight >= cfg.workspace_max_pending:
        raise HTTPException(
            429, "This workspace has reached its pending processing quota", headers={"Retry-After": "60"}
        )


@router.get("")
def documents(principal: Principal = Depends(actor), db: Session = Depends(session)):
    return [
        summary(doc)
        for doc in db.scalars(visible_documents(principal).order_by(Document.created_at.desc(), Document.id))
    ]


@router.post("", status_code=201)
def upload(
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form(max_length=160)],
    version: Annotated[str, Form(max_length=40)],
    visibility: Annotated[Literal["workspace", "admin"], Form()] = "workspace",
    equipment_code: Annotated[str | None, Form(max_length=32)] = None,
    current: Annotated[bool, Form()] = True,
    principal: Principal = Depends(admin),
    db: Session = Depends(session),
):
    try:
        metadata = UploadMetadata(
            title=title,
            version=version,
            visibility=visibility,
            equipment_code=equipment_code or None,
            current=current,
        )
    except ValidationError as exc:
        raise HTTPException(422, "Invalid document metadata") from exc
    if metadata.equipment_code and not db.get(Equipment, (principal.tenant, metadata.equipment_code)):
        raise HTTPException(422, "The selected equipment does not exist in this workspace")
    limit = cfg.max_upload_mb * 1024 * 1024
    if file.size and file.size > limit:
        raise HTTPException(413, "The PDF exceeds the configured size limit")
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, "The PDF exceeds the configured size limit")
    if not data.startswith(b"%PDF-") or file.content_type not in {
        "application/pdf",
        "application/octet-stream",
    }:
        raise HTTPException(415, "Only PDF uploads are supported")
    enforce_workspace_quota(db, principal.tenant, len(data))
    document_id = uuid()
    key = f"{principal.tenant}/{document_id}.pdf"
    doc = Document(
        id=document_id,
        tenant=principal.tenant,
        title=metadata.title,
        title_key=metadata.title.casefold()[:160],
        version=metadata.version,
        visibility=metadata.visibility,
        equipment_code=metadata.equipment_code,
        current=False,
        requested_current=metadata.current,
        sha256=sha256(data).hexdigest(),
        object_key=key,
        storage_bytes=len(data),
    )
    db.add(doc)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "This file or document version already exists in this workspace") from exc
    try:
        objects().put_object(Bucket=cfg.s3_bucket, Key=key, Body=data, ContentType="application/pdf")
    except Exception as exc:
        db.rollback()
        raise HTTPException(503, "Document storage is unavailable") from exc
    audit(db, principal, "document.upload", doc.id)
    db.commit()
    enqueue(doc)
    return summary(doc)


@router.get("/{document_id}/pages/{page}")
def source_page(
    document_id: str, page: int, principal: Principal = Depends(actor), db: Session = Depends(session)
):
    doc = lookup(db, principal, document_id)
    record = db.get(Page, (doc.id, page)) if doc.status == "ready" and 1 <= page <= 2_147_483_647 else None
    if record is None:
        raise HTTPException(404, "Page not found")
    return {
        "document_id": doc.id,
        "title": doc.title,
        "version": doc.version,
        "page": page,
        "text": record.text,
    }


class PDFDownload(StreamingResponse):
    def __init__(self, source: StreamingBody, document_id: str, content_length: int | None):
        self.source = source
        headers = {
            "Content-Disposition": f'attachment; filename="{document_id}.pdf"',
            "Cache-Control": "no-store",
        }
        if content_length is not None:
            headers["Content-Length"] = str(content_length)
        super().__init__(
            source.iter_chunks(chunk_size=64 * 1024), media_type="application/pdf", headers=headers
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.source.close()


@router.get("/{document_id}/file")
def download(document_id: str, principal: Principal = Depends(actor), db: Session = Depends(session)):
    doc = lookup(db, principal, document_id)
    if doc.status != "ready":
        raise HTTPException(409, "Document is not available until validation completes")
    try:
        stored = objects().get_object(Bucket=cfg.s3_bucket, Key=doc.object_key)
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(503, "Document storage is unavailable") from exc
    return PDFDownload(stored["Body"], doc.id, stored.get("ContentLength"))


@router.post("/{document_id}/reindex", status_code=202)
def reindex(document_id: str, principal: Principal = Depends(admin), db: Session = Depends(session)):
    enforce_workspace_quota(db, principal.tenant)
    doc = db.scalar(visible_documents(principal).where(Document.id == document_id).with_for_update())
    if doc is None:
        raise HTTPException(404, "Document not found")
    if doc.status in {"queued", "processing"}:
        raise HTTPException(409, "Document indexing is already in progress")
    old_index = doc.index_id
    doc.index_id = uuid()
    doc.job_touched_at = func.now()
    doc.status, doc.progress, doc.error = "queued", 0, None
    audit(db, principal, "document.reindex", doc.id)
    db.commit()
    enqueue(doc)
    try:
        purge_index.delay(principal.tenant, old_index)
    except Exception as exc:
        logger.error("index_cleanup_queue_error id=%s error_type=%s", document_id, type(exc).__name__)
    return summary(doc)


@router.delete("/{document_id}", status_code=204)
def remove(document_id: str, principal: Principal = Depends(admin), db: Session = Depends(session)):
    doc = db.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.tenant == principal.tenant,
        )
        .with_for_update()
    )
    if doc is None:
        raise HTTPException(404, "Document not found")
    if doc.status != "deleting":
        doc.status = "deleting"
        doc.job_touched_at = func.now()
        audit(db, principal, "document.delete", doc.id)
    db.commit()
    try:
        purge_document.delay(doc.id)
    except Exception as exc:
        raise HTTPException(503, "Document is hidden; retry deletion when the queue is available") from exc
    return Response(status_code=204)
