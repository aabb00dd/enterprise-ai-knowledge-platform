import pymupdf
import pytest


@pytest.fixture
def make_scanned_pdf():
    def create(cover: str, *scanned_pages: str) -> bytes:
        with pymupdf.open() as pdf:
            pdf.new_page(width=600, height=240).insert_text((28, 50), cover, fontsize=18)
            for text in scanned_pages:
                with pymupdf.open() as original:
                    page = original.new_page(width=600, height=240)
                    assert page.insert_textbox(pymupdf.Rect(30, 42, 565, 190), text, fontsize=23) >= 0
                    raster = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
                    scan = pdf.new_page(width=600, height=240)
                    scan.insert_image(scan.rect, pixmap=raster)
            return pdf.tobytes(deflate=True)

    return create
