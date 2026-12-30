# PDF ingestion and optical character recognition

The worker validates each uploaded PDF before indexing. PyMuPDF extracts selectable text. Image-only pages and pages with a short text overlay over a dominant image use local Tesseract recognition. Mixed documents preserve their original physical page numbers throughout extraction, retrieval and citations. When recognition and a short selectable text overlay differ, both are retained.

The Compose image includes Tesseract and the English and Swedish language packs. On a Debian or Ubuntu host running the worker outside Compose, install the same packages.

```sh
sudo apt-get install tesseract-ocr tesseract-ocr-eng tesseract-ocr-swe
tesseract --list-langs
```

Set `OCR_LANGUAGES` to a plus-separated list of installed language packs. The worker defaults to `eng+swe`. Host-local installs can point `TESSDATA_PREFIX` at a directory containing those trained data files. `OCR_ENABLED=false` selects native PDF text only. `OCR_MAX_PAGES` defaults to 60 scanned pages per upload.

OCR rasterizes a bounded grayscale page and sends it to the Tesseract executable through a pipe. The subprocess has a 15-second page timeout and a 120-second document budget. The worker checks source image geometry before rasterization and limits the rendered image to six million pixels and a 4,096-pixel edge. A scan that exceeds the processing budget fails with a message so the operator can split it and reindex. The recognizer receives just the locale, a thread limit and the optional trained-data path in its environment.

## Optional Docling layout extraction

Set `INCLUDE_DOCLING=true` when building the Compose image and `PROCESSOR=docling` in the worker environment. The optional profile reuses a CPU layout converter between jobs. It invokes Docling on selectable-text pages and routes scanned pages through the same bounded Tesseract path as the default profile. It maps Docling page positions back to physical source pages, including after scanned pages are omitted from the layout pass. Docling can download public layout and table weights on first use. Its local artifacts can be reused with the same model cache and `HF_HUB_OFFLINE=1`.

```sh
uv sync --locked --extra docling
TEST_DOCLING=1 uv run --no-sync pytest -q backend/tests/test_pdf_ocr.py -k docling_layout
```

A real four-page PDF smoke test checked two native pages around English and Swedish image-only scans and exercised both engines. It used the cached CPU Docling models and measured 40.6 seconds in the verification environment. [Recorded mixed-page smoke evidence](evidence/docling-ocr-smoke.json)

The live API regression passed against a running Fieldwork stack in 30.60 seconds. It uploaded a PDF with English and Swedish scan pages, waited for indexing, checked the authenticated source pages, retrieved a cited answer for physical page 2 and deleted the document. To reproduce it, start Compose in demo mode and run the regression.

```sh
API_BASE_URL=http://localhost:3000 uv run --no-sync pytest -q backend/tests/test_live.py -k scanned_pdf
```

## Pillow advisory scope

The standard deployed profile uses PyMuPDF and the Tesseract executable without Pillow. Pillow remains a transitive dependency of the optional Docling profile and the development plotting environment. The upstream advisory lists affected versions through 13.0.0 and lists no fixed release, and PyPI listed 13.0.0 as the latest release during review. The advisory affects the ImageMath integer arithmetic interface. Fieldwork exposes PDF ingestion and routes image-only pages through Tesseract even when Docling is enabled. The reviewed PDF path contains no ImageMath expression evaluation and the live mixed-page Docling run left that module unloaded. The dependency advisory remains open for the optional installation. [Upstream advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)
