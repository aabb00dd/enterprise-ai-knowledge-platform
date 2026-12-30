import os
import re
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from io import BytesIO
from math import isfinite, sqrt
from time import monotonic

import boto3
import pymupdf
from botocore.config import Config
from qdrant_client import QdrantClient, models

from .config import settings

cfg = settings()
LEGACY_VECTOR_COLLECTION = "industrial_pages"
VECTOR_COLLECTION = "industrial_pages_v2"
VECTOR_SIZE = 384
PAGE_TEXT_LIMIT = 40_000
OCR_PAGE_TIMEOUT_SECONDS = 15
OCR_DOCUMENT_TIMEOUT_SECONDS = 120
OCR_MAX_PIXELS = 6_000_000
OCR_MAX_EDGE = 4096
MAX_PAGE_IMAGE_PIXELS = 64_000_000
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


@contextmanager
def _validated_pdf(data: bytes) -> Iterator[pymupdf.Document]:
    if not data.startswith(b"%PDF-"):
        raise UnsafeDocument("A PDF file is required")
    if len(data) > cfg.max_upload_mb * 1024 * 1024:
        raise UnsafeDocument("The PDF exceeds the configured size limit")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if document.needs_pass or not 1 <= document.page_count <= cfg.max_pdf_pages:
                raise UnsafeDocument("The PDF is encrypted, empty or exceeds the page limit")
            if document.embfile_count() or document.xref_length() > 25_000:
                raise UnsafeDocument("Embedded files and unusually complex PDFs are blocked")
            for xref in range(1, document.xref_length()):
                if UNSAFE_PDF.search(document.xref_object(xref, compressed=True)):
                    raise UnsafeDocument("Active PDF content is blocked")
            yield document
    except (RuntimeError, ValueError, TypeError) as exc:
        if isinstance(exc, UnsafeDocument):
            raise
        raise UnsafeDocument("The PDF could not be parsed") from exc


def _page_text(text: str) -> str:
    return text.replace("\x00", "").strip()[:PAGE_TEXT_LIMIT]


def validate_pdf(data: bytes) -> list[tuple[int, str]]:
    with _validated_pdf(data) as document:
        return [(page.number + 1, _page_text(page.get_text(sort=True))) for page in document]


def _looks_scanned(page: pymupdf.Page, native_text: str) -> bool:
    if len(native_text) >= 32 and cfg.processor != "docling":
        return False
    images = page.get_image_info()
    if sum(image["width"] * image["height"] for image in images) > MAX_PAGE_IMAGE_PIXELS:
        raise UnsafeDocument("A PDF page exceeds the raster image size limit")
    if len(native_text) >= 32:
        return False
    area = page.rect.get_area()
    return any(
        not native_text or (pymupdf.Rect(image["bbox"]) & page.rect).get_area() >= 0.35 * area
        for image in images
    )


def _rasterize_ocr_page(page: pymupdf.Page) -> bytes:
    width, height = page.rect.width, page.rect.height
    if not all(isfinite(size) and size > 0 for size in (width, height)):
        raise UnsafeDocument("The PDF contains an invalid page size")
    # Leave room for device-pixel rounding at either edge.
    scale = min(
        180 / 72,
        sqrt((OCR_MAX_PIXELS - 2 * OCR_MAX_EDGE) / (width * height)),
        (OCR_MAX_EDGE - 2) / max(width, height),
    )
    return page.get_pixmap(
        matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY, alpha=False, annots=False
    ).tobytes("png")


def _ocr_pdf_pages(document: pymupdf.Document, page_numbers: list[int]) -> dict[int, str]:
    if not page_numbers or not cfg.ocr_enabled:
        return {}
    if len(page_numbers) > cfg.ocr_max_pages:
        raise UnsafeDocument("The PDF exceeds the scan OCR page limit. Split it into smaller files.")

    executable = shutil.which("tesseract")
    if not executable:
        raise UnsafeDocument("Scanned pages require Tesseract on the indexing worker.")
    environment = {"LC_ALL": "C.UTF-8", "OMP_THREAD_LIMIT": str(cfg.inference_threads)}
    if tessdata := os.environ.get("TESSDATA_PREFIX"):
        environment["TESSDATA_PREFIX"] = tessdata
    try:
        installed = (
            subprocess.run(
                [executable, "--list-langs"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=True,
                env=environment,
            )
            .stdout.decode("utf-8", errors="replace")
            .splitlines()
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise UnsafeDocument("The indexing worker could not read Tesseract language data.") from exc
    if not set(cfg.ocr_languages.split("+")).issubset(line.strip() for line in installed):
        raise UnsafeDocument("Install the Tesseract language data selected by OCR_LANGUAGES and reindex.")

    deadline = monotonic() + OCR_DOCUMENT_TIMEOUT_SECONDS
    recognized = {}
    for number in page_numbers:
        raster = _rasterize_ocr_page(document[number])
        timeout = min(OCR_PAGE_TIMEOUT_SECONDS, deadline - monotonic())
        if timeout <= 0:
            raise UnsafeDocument(
                "Scan recognition exceeded its time limit. Split the PDF into smaller files."
            )
        try:
            result = subprocess.run(
                [executable, "stdin", "stdout", "-l", cfg.ocr_languages],
                input=raster,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=True,
                env=environment,
            )
        except subprocess.TimeoutExpired as exc:
            raise UnsafeDocument("Scan recognition timed out. Use a clearer scan or split the PDF.") from exc
        except (OSError, subprocess.CalledProcessError) as exc:
            raise UnsafeDocument("Scan recognition failed on the indexing worker.") from exc
        recognized[number] = _page_text(result.stdout.decode("utf-8", errors="replace"))
    return recognized


@lru_cache(maxsize=1)
def _docling_converter():
    try:
        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption
    except ImportError as exc:
        raise UnsafeDocument("The indexing worker is missing the optional Docling profile.") from exc

    options = PdfPipelineOptions(
        do_ocr=False,
        document_timeout=100,
        accelerator_options=AcceleratorOptions(
            device=AcceleratorDevice.CPU, num_threads=cfg.inference_threads
        ),
    )
    return DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
    )


def _docling_text(data: bytes, filename: str, physical_pages: list[int]) -> dict[int, str]:
    converter = _docling_converter()
    from docling.datamodel.base_models import ConversionStatus, DocumentStream

    result = converter.convert(
        DocumentStream(name=filename, stream=BytesIO(data)),
        raises_on_error=False,
        max_num_pages=cfg.max_pdf_pages,
        max_file_size=cfg.max_upload_mb * 1024 * 1024,
    )
    if result.status not in {ConversionStatus.SUCCESS, ConversionStatus.PARTIAL_SUCCESS}:
        raise UnsafeDocument("Docling layout conversion failed. Check the worker configuration and reindex.")
    return {
        physical: _page_text(result.document.export_to_markdown(page_no=ordinal))
        for ordinal, physical in enumerate(physical_pages, start=1)
    }


def extract_pages(data: bytes, filename: str) -> list[tuple[int, str]]:
    layout_data: bytes | None = None
    layout_pages: list[int] = []
    with _validated_pdf(data) as document:
        native = [_page_text(page.get_text(sort=True)) for page in document]
        scanned = [number for number, text in enumerate(native) if _looks_scanned(document[number], text)]
        recognized = _ocr_pdf_pages(document, scanned)
        if cfg.processor == "docling":
            scanned_set = set(scanned)
            layout_pages = [
                number for number, text in enumerate(native) if text and number not in scanned_set
            ]
            if layout_pages:
                # Translate Docling's output ordinals back to physical page numbers after this selection.
                if len(layout_pages) == len(native):
                    layout_data = data
                else:
                    document.select(layout_pages)
                    layout_data = document.tobytes(garbage=4, deflate=True)

    layout = _docling_text(layout_data, filename, layout_pages) if layout_data else {}
    for number, text in recognized.items():
        native_text = native[number]
        if (
            text
            and native_text
            and " ".join(native_text.casefold().split()) not in " ".join(text.casefold().split())
        ):
            recognized[number] = _page_text(f"{native_text}\n\n{text}")
    pages = [
        (number + 1, recognized.get(number) or layout.get(number) or text)
        for number, text in enumerate(native)
    ]
    if not any(text for _, text in pages):
        raise UnsafeDocument("No readable page text was found")
    return pages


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
    for collection in (VECTOR_COLLECTION, LEGACY_VECTOR_COLLECTION):
        if client.collection_exists(collection):
            client.delete(collection, points_selector=selector, wait=True)
