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


@pytest.fixture
def scanned_table_pdf():
    with pymupdf.open() as original, pymupdf.open() as pdf:
        page = original.new_page(width=600, height=300)
        page.insert_text((32, 54), "Maintenance intervals", fontsize=19)
        for x in (30, 250, 510):
            page.draw_line((x, 84), (x, 242), width=1.5)
        for y in (84, 132, 186, 242):
            page.draw_line((30, y), (510, y), width=1.5)
        for y, part, interval in (
            (115, "Part", "Interval"),
            (168, "Intake filter", "63 days"),
            (222, "Drive belt", "1000 hours"),
        ):
            page.insert_text((45, y), part, fontsize=18)
            page.insert_text((272, y), interval, fontsize=18)
        pdf.new_page(width=600, height=300).insert_text((28, 55), "Equipment manual", fontsize=17)
        scan = pdf.new_page(width=600, height=300)
        scan.insert_image(
            scan.rect, pixmap=page.get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
        )
        return pdf.tobytes(deflate=True)
