"""Seed synthetic PDFs and maintenance records through the authenticated API."""

import argparse
import json
import time

import httpx
import pymupdf

from evaluation.suites import ROOT, WORKSPACES, verify_stress_manifest, workspace_for

DEFAULT_URL = "http://127.0.0.1:3000"


def authenticate(client, role, workspace="forge"):
    response = client.post("/api/auth/demo", json={"role": role, "workspace": workspace})
    response.raise_for_status()
    return response


def make_pdf(title, pages):
    """Render searchable, deterministic PDFs with physical page boundaries."""
    with pymupdf.open() as pdf:
        pdf.set_metadata({"title": title, "author": "Synthetic industrial demo fixtures"})
        for number, content in enumerate(pages, 1):
            page = pdf.new_page(width=595, height=842)
            page.insert_text(
                (55, 55), "SYNTHETIC INDUSTRIAL DOCUMENTATION", fontsize=9, color=(0.16, 0.32, 0.35)
            )
            page.insert_text((55, 90), title, fontsize=15, color=(0.08, 0.15, 0.17))
            result = page.insert_textbox(
                pymupdf.Rect(55, 128, 540, 770), content, fontname="helv", fontsize=12
            )
            if result < 0:
                raise ValueError(f"Content overflows page {number} of {title}")
            page.insert_text(
                (55, 800), f"Synthetic fixture | Page {number}", fontsize=9, color=(0.16, 0.32, 0.35)
            )
        return pdf.tobytes(no_new_id=True, deflate=True)


def post(client, path, **kwargs):
    response = client.post(path, **kwargs)
    if response.is_error:
        raise RuntimeError(f"POST {path} returned {response.status_code}: {response.text[:350]}")
    return response


def get(client, path):
    response = client.get(path)
    response.raise_for_status()
    return response.json()


def seed(client, corpus, *, timeout=900, equipment_codes=None, workspace="forge"):
    authenticate(client, "admin", workspace)
    selected = set(equipment_codes or [entry["code"] for entry in corpus["equipment"]])
    current_equipment = {entry["code"] for entry in get(client, "/api/equipment")}
    for item in corpus["equipment"]:
        code = item["code"]
        if code not in selected:
            continue
        if code not in current_equipment:
            attrs = {key: item[key] for key in ("code", "name", "description")}
            post(client, "/api/equipment", json={**attrs, "confirmed": True})
        path = f"/api/equipment/{code}/maintenance"
        existing = {(entry["serviced_on"], entry["description"]) for entry in get(client, path)}
        for item_record in item["maintenance"]:
            key = (item_record["serviced_on"], item_record["description"])
            if key not in existing:
                post(client, path, json={**item_record, "confirmed": True})

    docs = [doc for doc in corpus["documents"] if doc["equipment_code"] in selected]
    # Upload archived revisions first so active-revision transitions also work on clean stores.
    docs.sort(key=lambda doc: (doc["title"], doc["current"], doc["version"]))
    known = {(entry["title"], entry["version"]): entry for entry in get(client, "/api/documents")}
    expected = {(doc["title"], doc["version"]) for doc in docs}
    uploaded = 0
    for doc in docs:
        key = (doc["title"], doc["version"])
        if key in known:
            continue
        payload = {field: doc[field] for field in ("title", "version", "visibility", "equipment_code")}
        payload["current"] = str(doc["current"]).lower()
        filename = f"{doc['equipment_code']}-{doc['version']}.pdf"
        pdf = make_pdf(doc["title"], doc["pages"])
        post(client, "/api/documents", data=payload, files={"file": (filename, pdf, "application/pdf")})
        uploaded += 1
    print(f"Uploaded {uploaded} PDFs. Waiting for {len(expected)} documents to finish indexing.", flush=True)

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        all_docs = {(entry["title"], entry["version"]): entry for entry in get(client, "/api/documents")}
        ready = 0
        for key in sorted(expected):
            entry = all_docs.get(key)
            if not entry:
                continue
            if entry["status"] in {"failed", "error"}:
                raise RuntimeError(f"Indexing failed for {key}: {entry.get('error', '')}")
            ready += entry["status"] in {"ready", "indexed"}
        if ready == len(expected):
            print(f"Indexed {ready} documents for {len(selected)} assets.", flush=True)
            return all_docs
        time.sleep(2)
    raise TimeoutError(f"Indexing still incomplete after {timeout} seconds ({ready}/{len(expected)}).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--suite", choices=("legacy", "stress"), default="legacy")
    parser.add_argument(
        "--workspace", choices=WORKSPACES, help="Defaults to forge for legacy and harbor for stress."
    )
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--equipment", action="append", help="Limit seeding to an asset. Can be repeated.")
    args = parser.parse_args()
    if args.suite == "stress":
        verify_stress_manifest()
    filename = "stress-corpus.json" if args.suite == "stress" else "corpus.json"
    corpus = json.loads((ROOT / "fixtures" / filename).read_text())
    if args.equipment:
        unknown = set(args.equipment) - {item["code"] for item in corpus["equipment"]}
        if unknown:
            parser.error(f"Unknown equipment: {', '.join(sorted(unknown))}")
    with httpx.Client(base_url=args.url.rstrip("/"), timeout=30) as client:
        seed(
            client,
            corpus,
            timeout=args.timeout,
            equipment_codes=args.equipment,
            workspace=workspace_for(args.suite, args.workspace),
        )


if __name__ == "__main__":
    main()
