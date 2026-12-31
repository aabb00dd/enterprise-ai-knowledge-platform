"""Seed pinned US federal manuals as native and scanned evaluation PDFs."""

import argparse
import hashlib
import json
import time

import httpx
import pymupdf

from evaluation.seed import DEFAULT_URL, authenticate, get, post
from evaluation.suites import ROOT, verify_quality_manifest

SOURCES = {
    "osha": (
        "https://www.osha.gov/sites/default/files/publications/osha3120.pdf",
        "3ea7380fa10860417ed30720eaf8beb7a85d106e3dafb97b880001df6552767b",
    ),
    "niosh": (
        "https://www.cdc.gov/niosh/docs/2009-113/pdfs/2009-113.pdf",
        "c5d468367a37d3659aa7ca42689e0559621d9f559fe5a6df5a4c4f73f13ef4de",
    ),
}
DOCUMENTS = (
    ("osha", "OSHA 3120 Energy Control Procedures", "2002", (13, 14), False, "workspace"),
    ("osha", "OSHA 3120 Inspection Requirements Scan", "2002", (12,), True, "workspace"),
    ("niosh", "NIOSH 2009–113 Student Manual Tables", "2009", (15, 28), False, "workspace"),
)


def fetch(originals, name):
    url, digest = SOURCES[name]
    path = originals / f"{name}.pdf"
    if path.exists():
        data = path.read_bytes()
    else:
        response = httpx.get(url, timeout=30, follow_redirects=True)
        response.raise_for_status()
        data = response.content
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Pinned source changed: {url}")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return data


def excerpts(data, source_pages, scanned):
    with pymupdf.open(stream=data, filetype="pdf") as original, pymupdf.open() as pdf:
        for number in source_pages:
            index = number - 1
            if scanned:
                source = original[index]
                raster = source.get_pixmap(dpi=180, colorspace=pymupdf.csGRAY, alpha=False, annots=False)
                page = pdf.new_page(width=source.rect.width, height=source.rect.height)
                page.insert_image(page.rect, pixmap=raster)
            else:
                pdf.insert_pdf(
                    original, from_page=index, to_page=index, links=False, annots=False, widgets=False
                )
        return pdf.tobytes(garbage=4, deflate=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--originals", type=type(ROOT), default=ROOT.parent / ".local" / "public-manuals")
    parser.add_argument("--quality", action="store_true", help="Add the frozen quality evaluation excerpts.")
    args = parser.parse_args()
    docs = DOCUMENTS
    if args.quality:
        verify_quality_manifest()
        fixture = json.loads((ROOT / "fixtures/manuals-quality-corpus.json").read_text())
        docs += tuple((*entry, False, "workspace") for entry in fixture)
    sources = {name: fetch(args.originals, name) for name in SOURCES}
    expected = {(title, version) for _, title, version, *_ in docs}
    with httpx.Client(base_url=args.url.rstrip("/"), timeout=60) as client:
        authenticate(client, "admin", "public")
        existing = {(entry["title"], entry["version"]) for entry in get(client, "/api/documents")}
        for name, title, version, source_pages, scanned, visibility in docs:
            if (title, version) not in existing:
                data = excerpts(sources[name], source_pages, scanned)
                post(
                    client,
                    "/api/documents",
                    data={"title": title, "version": version, "visibility": visibility},
                    files={"file": (f"{name}-excerpt.pdf", data, "application/pdf")},
                )
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            relevant = [
                entry
                for entry in get(client, "/api/documents")
                if (entry["title"], entry["version"]) in expected
            ]
            if any(row["status"] == "failed" for row in relevant):
                raise RuntimeError([row.get("error") for row in relevant if row["status"] == "failed"])
            if len(relevant) == len(expected) and all(row["status"] == "ready" for row in relevant):
                print(f"Indexed {len(relevant)} pinned public manual excerpts in their own workspace.")
                return
            time.sleep(2)
        raise TimeoutError("Public manuals did not complete indexing")


if __name__ == "__main__":
    main()
