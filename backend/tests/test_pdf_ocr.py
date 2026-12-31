import os
import shutil
import sys

import pymupdf
import pytest
from app import pdf as storage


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


def test_isolated_native_parser_extracts_ruled_tables_and_headings():
    from app.pdf_process import parse_pdf

    with pymupdf.open() as document:
        page = document.new_page(width=400, height=260)
        page.insert_text((25, 30), "Scheduled maintenance", fontsize=18)
        page.insert_text((25, 55), "Follow the intervals in the maintenance table.", fontsize=10)
        for x in (25, 145, 265):
            page.draw_line((x, 80), (x, 150))
        for y in (80, 105, 130, 150):
            page.draw_line((25, y), (265, y))
        for y, part, interval in (
            (98, "Part", "Interval"),
            (123, "Intake filter", "63 days"),
            (146, "Drive belt", "1000 h"),
        ):
            page.insert_text((30, y), part, fontsize=9)
            page.insert_text((150, y), interval, fontsize=9)
        data = document.tobytes()
    [(number, text)] = parse_pdf(data)
    assert number == 1
    assert "## Scheduled maintenance" in text
    assert "| Intake filter | 63 days |" in text
    assert text.count("Intake filter") == 1
    with pytest.raises(storage.UnsafeDocument, match="A PDF file is required"):
        parse_pdf(b"not a PDF")


def test_parser_filter_discards_network_syscalls():
    import subprocess
    from pathlib import Path

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import socket; from app.pdf_process import deny_network; deny_network(); socket.socket()",
        ],
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
        capture_output=True,
        timeout=20,
        check=False,
    )
    assert result.returncode != 0 and b"PermissionError" in result.stderr


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="system Tesseract is required")
def test_scanned_ruled_table_preserves_adjacent_cells_on_physical_page(monkeypatch, scanned_table_pdf):
    from app.pdf_process import parse_pdf

    monkeypatch.setattr(storage.cfg, "ocr_languages", "eng")
    data = scanned_table_pdf
    assert storage.validate_pdf(data)[1] == (2, "")
    pages = dict(parse_pdf(data))
    assert "| Part | Interval |" in pages[2]
    assert "| Intake filter | 63 days |" in pages[2]
    assert "| Drive belt | 1000 hours |" in pages[2]
