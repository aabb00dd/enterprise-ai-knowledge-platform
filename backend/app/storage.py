import re
from functools import lru_cache

import boto3
import pymupdf
from botocore.config import Config
from qdrant_client import QdrantClient, models

from .config import settings

cfg = settings()
VECTOR_COLLECTION = "industrial_pages"
VECTOR_SIZE = 384
UNSAFE_PDF = re.compile(r"/(?:JavaScript|JS|Launch|RichMedia|EmbeddedFile|OpenAction|SubmitForm)\b")


class UnsafeDocument(ValueError):
    pass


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
                vectors_config=models.VectorParams(size=VECTOR_SIZE, distance=models.Distance.COSINE),
            )
        except Exception:
            if not client.collection_exists(VECTOR_COLLECTION):
                raise
    for field in ("tenant", "index_id", "document_id"):
        client.create_payload_index(VECTOR_COLLECTION, field, models.PayloadSchemaType.KEYWORD, wait=True)


def validate_pdf(data: bytes) -> list[tuple[int, str]]:
    if not data.startswith(b"%PDF-"):
        raise UnsafeDocument("A PDF file is required")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if document.needs_pass or not 1 <= document.page_count <= cfg.max_pdf_pages:
                raise UnsafeDocument("The PDF is encrypted, empty or exceeds the page limit")
            if document.embfile_count() or document.xref_length() > 25_000:
                raise UnsafeDocument("Embedded files and unusually complex PDFs are blocked")
            for xref in range(1, document.xref_length()):
                if UNSAFE_PDF.search(document.xref_object(xref, compressed=True)):
                    raise UnsafeDocument("Active PDF content is blocked")
            pages = [(page.number + 1, page.get_text(sort=True).strip()[:40_000]) for page in document]
    except (RuntimeError, ValueError, TypeError) as exc:
        if isinstance(exc, UnsafeDocument):
            raise
        raise UnsafeDocument("The PDF could not be parsed") from exc
    return pages


def extract_pages(data: bytes, filename: str) -> list[tuple[int, str]]:
    pages = validate_pdf(data)
    if cfg.processor == "docling":
        from io import BytesIO

        from docling.datamodel.base_models import DocumentStream, InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        converter = DocumentConverter(
            allowed_formats=[InputFormat.PDF],
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=PdfPipelineOptions())},
        )
        result = converter.convert(DocumentStream(name=filename, stream=BytesIO(data)))
        pages = [
            (number, result.document.export_to_markdown(page_no=number).strip()[:40_000])
            for number, _ in pages
        ]
    if not any(text for _, text in pages):
        raise UnsafeDocument("No readable page text was found")
    return pages


def delete_vectors(tenant: str, *, document_id: str | None = None, index_id: str | None = None) -> None:
    if (document_id is None) == (index_id is None):
        raise ValueError("Select exactly one document or index generation")
    client = vectors()
    if not client.collection_exists(VECTOR_COLLECTION):
        return
    other = ("document_id", document_id) if document_id is not None else ("index_id", index_id)
    client.delete(
        VECTOR_COLLECTION,
        points_selector=models.FilterSelector(
            filter=models.Filter(
                must=[
                    models.FieldCondition(key="tenant", match=models.MatchValue(value=tenant)),
                    models.FieldCondition(key=other[0], match=models.MatchValue(value=other[1])),
                ]
            )
        ),
        wait=True,
    )
