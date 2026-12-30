import os
import shutil
import sys

import pymupdf
import pytest
from app import storage


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="system Tesseract is required")
def test_image_only_page_is_ocrd_at_its_physical_page_number(make_scanned_pdf, monkeypatch):
    monkeypatch.setattr(storage.cfg, "ocr_languages", "eng")
    pdf = make_scanned_pdf("Test cover", "The intake filter inspection interval is 63 days.")
    assert storage.validate_pdf(pdf) == [(1, "Test cover"), (2, "")]
    pages = storage.extract_pages(pdf, "synthetic.pdf")
    assert pages[0] == (1, "Test cover")
    assert pages[1][0] == 2 and "63 days" in pages[1][1]


def test_document_scan_budget_rejects_all_scan_work(make_scanned_pdf, monkeypatch):
    monkeypatch.setattr(storage.cfg, "ocr_max_pages", 1)
    pdf = make_scanned_pdf("Test cover", "First image.", "Second image.")
    with pytest.raises(storage.UnsafeDocument, match="OCR page limit"):
        storage.extract_pages(pdf, "synthetic.pdf")


def test_missing_ocr_backend_leaves_native_text_usable(make_scanned_pdf, monkeypatch):
    monkeypatch.setattr(storage.shutil, "which", lambda _binary: None)
    native = make_scanned_pdf("Text-only test cover")
    assert storage.extract_pages(native, "native.pdf") == [(1, "Text-only test cover")]
    pdf = make_scanned_pdf("Test cover", "Image only.")
    with pytest.raises(storage.UnsafeDocument, match="require Tesseract"):
        storage.extract_pages(pdf, "synthetic.pdf")


def test_raster_dimensions_are_checked_before_rasterization():
    class RasterPage:
        def get_image_info(self):
            return [{"width": 10_000, "height": 10_000}]

    with pytest.raises(storage.UnsafeDocument, match="raster image size limit"):
        storage._looks_scanned(RasterPage(), "")


@pytest.mark.skipif(os.environ.get("TEST_DOCLING") != "1", reason="opt-in CPU Docling profile test")
def test_docling_layout_and_tesseract_remap_mixed_pdf_pages(make_scanned_pdf, monkeypatch):
    monkeypatch.setattr(storage.cfg, "processor", "docling")
    monkeypatch.setattr(storage.cfg, "ocr_languages", "eng+swe")
    data = make_scanned_pdf(
        "Native cover from a synthetic manual",
        "The intake filter inspection interval is 63 days.",
        "Filterkontroll ska utföras var fjärde vecka.",
    )
    with pymupdf.open(stream=data, filetype="pdf") as document:
        page = document.new_page(width=600, height=240)
        page.insert_text((30, 55), "Native appendix after both scanned pages", fontsize=19)
        data = document.tobytes(deflate=True)
    assert storage.validate_pdf(data)[1:3] == [(2, ""), (3, "")]
    pages = dict(storage.extract_pages(data, "synthetic-mixed.pdf"))
    assert list(pages) == [1, 2, 3, 4]
    assert "Native cover" in pages[1] and "63 days" in pages[2]
    assert "fjärde vecka" in pages[3].casefold() and "Native appendix" in pages[4]
    assert storage._docling_converter().initialized_pipelines
    assert "PIL.ImageMath" not in sys.modules
