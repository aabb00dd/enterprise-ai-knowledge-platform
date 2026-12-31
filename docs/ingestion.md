# PDF ingestion and optical character recognition

The worker sends each upload to a short-lived Linux parser process before indexing. The parser inherits an allowlist of settings, receives the PDF through a pipe, denies socket creation with seccomp and applies memory, CPU, file and wall-clock limits. PyMuPDF extracts selectable text, infers headings from typography and preserves supported ruled tables as grouped rows. Chunking keeps section headings and repeats table headers when a table spans chunks. Image-only pages and pages with a short text overlay over a dominant image use local Tesseract recognition. Mixed documents preserve their original physical page numbers throughout extraction, retrieval and citations. When recognition and a short selectable text overlay differ, both are retained.

The Compose image includes Tesseract and the English and Swedish language packs. On a Debian or Ubuntu host running the worker outside Compose, install the same packages.

```sh
sudo apt-get install libseccomp2 tesseract-ocr tesseract-ocr-eng tesseract-ocr-swe
tesseract --list-langs
```

Set `OCR_LANGUAGES` to a plus-separated list of installed language packs. The worker defaults to `eng+swe`. Host-local installs can point `TESSDATA_PREFIX` at a directory containing those trained data files. `OCR_ENABLED=false` selects native PDF text only. `OCR_MAX_PAGES` defaults to 60 scanned pages per upload.

OCR rasterizes a bounded grayscale page and sends it to the Tesseract executable through a pipe. The subprocess has a 15-second page timeout and a 120-second document budget. The worker checks source image geometry before rasterization and limits the rendered image to six million pixels and a 4,096-pixel edge. A scan that exceeds the processing budget fails with a message so the operator can split it and reindex. The recognizer receives just the locale, a thread limit and the optional trained-data path in its environment.

## Optional Docling layout extraction

Set `INCLUDE_DOCLING=true` when building the Compose image and `PROCESSOR=docling` for the worker. Warm the layout dependencies in the model volume before starting the offline parser.

```sh
docker compose build worker
docker compose run --rm --no-deps worker docling-tools models download -o /models/docling-artifacts
# Set DOCLING_ARTIFACTS_PATH=/models/docling-artifacts in .env
docker compose up -d --force-recreate worker
```

The parser invokes the CPU Docling layout converter on selectable-text pages and routes scanned pages through Tesseract. It maps Docling page positions back to physical source pages. Scanned pages provide OCR text and physical citations. Visual-language interpretation and general scanned table reconstruction remain outside the verified scope.

A four-page PDF smoke test ran the offline, seccomp-filtered CPU Docling parser on two native pages around English and Swedish image-only scans. All physical page mappings survived and the run took 34.4 seconds. The parser reached about 1.18 GiB of peak child RSS. [Isolated parser evidence](evidence/docling-isolated-smoke.json) · [Earlier direct mixed-page run](evidence/docling-ocr-smoke.json)

The live API regression passed against a running Fieldwork stack in 30.60 seconds. It uploaded a PDF with English and Swedish scan pages, waited for indexing, checked the authenticated source pages, retrieved a cited answer for physical page 2 and deleted the document. To reproduce it, start Compose in demo mode and run the regression.

```sh
API_BASE_URL=http://localhost:3000 uv run --no-sync pytest -q backend/tests/test_live.py -k scanned_pdf
```

## Pillow advisory scope

The standard deployed profile uses PyMuPDF and the Tesseract executable without Pillow. Pillow remains a transitive dependency of the optional Docling profile and the development plotting environment. The upstream advisory lists affected versions through 13.0.0 and lists no fixed release, and PyPI listed 13.0.0 as the latest release during review. The advisory affects the ImageMath integer arithmetic interface. Fieldwork exposes PDF ingestion and routes image-only pages through Tesseract even when Docling is enabled. The reviewed PDF path contains no ImageMath expression evaluation and the live mixed-page Docling run left that module unloaded. The dependency advisory remains open for the optional installation. [Upstream advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)

## Ruled tables on scanned pages

The offline PDF parser detects intersecting horizontal and vertical rules in bounded monochrome rasters. It removes the recognized rules before a single Tesseract OCR pass, maps words back to their cell coordinates, and preserves column labels and row boundaries. When the rule geometry or OCR content is ambiguous the parser retains plain recognized text. The live integration regression uploads a raster-only maintenance table and verifies the row-specific 63-day value and citation to physical page 2. Unruled tables, merged cells, rotated scans and heavily degraded lines are outside the verified scope.
