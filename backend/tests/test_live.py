import asyncio
import json
import os
import time
from uuid import uuid4

import httpx
import pytest
from app.db import Chunk, Document, Page, SessionLocal
from app.storage import VECTOR_COLLECTION, vectors
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from evaluation.seed import make_pdf

pytestmark = pytest.mark.integration
BASE_URL = os.environ.get("API_BASE_URL")


@pytest.fixture
def live():
    if not BASE_URL:
        pytest.skip("Set API_BASE_URL to run tests against live dependencies")
    clients = {
        tag: httpx.Client(base_url=BASE_URL, timeout=100)
        for tag in ("admin", "employee", "neighbor", "anonymous")
    }
    yield clients
    for client in clients.values():
        client.close()


def login(client, role, workspace="forge"):
    response = client.post("/api/auth/demo", json={"role": role, "workspace": workspace})
    response.raise_for_status()
    assert response.json()["tenant"] == f"demo-{workspace}"
    assert response.json()["role"] == role


def wait_document(client, doc_id, target="ready"):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        response = client.get("/api/documents")
        response.raise_for_status()
        doc = next((doc for doc in response.json() if doc["id"] == doc_id), None)
        if target == "absent" and doc is None:
            return
        if doc and doc["status"] == target:
            return doc
        if doc and doc["status"] == "failed":
            pytest.fail(f"Document processing failed: {doc['error']}")
        time.sleep(0.7)
    pytest.fail(f"Document {doc_id} did not reach {target}")


def upload(client, title, version, pdf, *, visibility="workspace", code=None):
    metadata = {"title": title, "version": version, "visibility": visibility}
    if code:
        metadata["equipment_code"] = code
    return client.post(
        "/api/documents", data=metadata, files={"file": ("sample.pdf", pdf, "application/pdf")}
    )


def chat(client, question, strategy="hybrid", *, answer_mode=None):
    response = client.post(
        "/api/chat", json={"question": question, "strategy": strategy, "answer_mode": answer_mode}
    )
    response.raise_for_status()
    events = [json.loads(line) for line in response.iter_lines()]
    assert events[0]["type"] == "meta"
    assert events[-1]["type"] == "done", events
    return (
        events[0]["conversation_id"],
        "".join(event["text"] for event in events if event["type"] == "delta"),
        events[-1],
    )


def test_health_and_origin_boundaries(live):
    anonymous = live["anonymous"]
    assert anonymous.get("/healthz").json()["status"] == "ok"
    assert all(check == "ok" for check in anonymous.get("/readyz").json()["checks"].values())
    assert anonymous.get("/api/me").status_code == 401
    assert anonymous.get("/api/documents").status_code == 401
    assert (
        anonymous.post(
            "/api/auth/demo",
            json={"role": "admin"},
            headers={"origin": "https://other.invalid"},
        ).status_code
        == 403
    )
    assert anonymous.post("/api/mcp/token").status_code == 401
    assert (
        anonymous.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 401
    )


def test_real_document_lifecycle_qdrant_assistant_and_tenant_permissions(live):
    admin, employee, neighbor = (live[key] for key in ("admin", "employee", "neighbor"))
    login(admin, "admin")
    login(employee, "employee")
    login(neighbor, "admin", "harbor")
    code = "QA-" + str(uuid4().int % 10**8).zfill(8)
    title = f"Synthetic QA maintenance manual {code}"
    tag = f"REF-{uuid4().hex[:8].upper()}"
    assert (
        employee.post("/api/equipment", json={"code": code, "name": title, "confirmed": True}).status_code
        == 403
    )
    assert (
        admin.post("/api/equipment", json={"code": code, "name": title, "confirmed": True}).status_code == 201
    )
    assert (
        admin.post(
            f"/api/equipment/{code}/maintenance",
            json={
                "serviced_on": "2026-03-07",
                "description": "Completed intake inspection.",
                "confirmed": True,
            },
        ).status_code
        == 201
    )
    assert upload(admin, title, "0.0", b"plain text", code=code).status_code == 415
    pdf = make_pdf(title, [f"{code} has a standard filter inspection interval of 26 days."])
    assert upload(employee, title, "1.0", pdf, code=code).status_code == 403
    response = upload(admin, title, "1.0", pdf, code=code)
    assert response.status_code == 201, response.text
    first = response.json()["id"]
    restricted = None
    newer = None
    try:
        assert wait_document(admin, first)["progress"] == 100
        assert upload(admin, title, "duplicate", pdf, code=code).status_code == 409
        restricted_text = f"The internal review reference for {code} is {tag}."
        restricted_pdf = make_pdf(f"{title} - Restricted", [restricted_text])
        response = upload(
            admin, f"{title} - Restricted", "1.0", restricted_pdf, visibility="admin", code=code
        )
        response.raise_for_status()
        restricted = response.json()["id"]
        wait_document(admin, restricted)
        assert employee.get(f"/api/documents/{restricted}/pages/1").status_code == 404
        assert neighbor.get(f"/api/documents/{first}/file").status_code == 404
        assert (
            employee.get(f"/api/documents/{first}/file")
            .headers["content-disposition"]
            .startswith("attachment")
        )
        assert employee.get(f"/api/documents/{first}/pages/1").json()["text"].find("26 days") >= 0
        assert employee.get("/api/admin/stats").status_code == 403

        question = f"What is the standard filter inspection interval for {code}?"
        for name in ("bm25", "dense", "hybrid", "rerank", "rewrite", "agent"):
            result = employee.post("/api/search", json={"query": question, "strategy": name})
            result.raise_for_status()
            ids = {hit["document_id"] for hit in result.json()["hits"]}
            assert first in ids
            assert restricted not in ids
        assert not neighbor.post("/api/search", json={"query": question}).json()["hits"]
        assert neighbor.get(f"/api/equipment/{code}").status_code == 404

        conversation_id, text, done = chat(employee, question, "agent")
        assert "26 days" in text
        assert done["status"] == "answered"
        assert done["citations"][0]["document_id"] == first and done["citations"][0]["page"] == 1
        assert "document_search" in done["tools"]
        assert neighbor.get(f"/api/conversations/{conversation_id}").status_code == 404
        assert (
            employee.post("/api/feedback", json={"message_id": done["message_id"], "rating": 1}).status_code
            == 204
        )
        _, refused, denied = chat(employee, f"What is the internal review reference for {code}?")
        assert denied["status"] == "insufficient" and tag not in refused and not denied["citations"]

        response = upload(
            admin,
            title,
            "2.0",
            make_pdf(title, [f"{code} has a standard filter inspection interval of 36 days."]),
            code=code,
        )
        response.raise_for_status()
        newer = response.json()["id"]
        wait_document(admin, newer)
        assert not next(doc for doc in admin.get("/api/documents").json() if doc["id"] == first)["current"]
        result = employee.post("/api/documents/compare", json={"first": first, "second": newer})
        assert any("36 days" in line for line in result.json()["changes"])
        assert (
            neighbor.post("/api/documents/compare", json={"first": first, "second": newer}).status_code == 404
        )
        assert admin.post(f"/api/documents/{newer}/reindex").status_code == 202
        wait_document(admin, newer)
        with SessionLocal() as db:
            assert db.get(Page, (newer, 1)) is not None
            doc = db.get(Document, newer)
            points, _ = vectors().scroll(VECTOR_COLLECTION, with_payload=True, limit=200)
            assert any(point.payload.get("index_id") == doc.index_id for point in points)
            assert db.query(Chunk).filter_by(document_id=newer).count() >= 1
    finally:
        for doc_id in (first, restricted, newer):
            if doc_id:
                assert admin.delete(f"/api/documents/{doc_id}").status_code in {204, 404}
                wait_document(admin, doc_id, "absent")
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        with SessionLocal() as db:
            if db.get(Document, first) is None:
                break
        time.sleep(0.5)
    else:
        pytest.fail("Document metadata and PDF purge did not finish")
    assert employee.get(f"/api/documents/{first}/pages/1").status_code == 404
    assert "26 days" not in employee.get(f"/api/conversations/{conversation_id}").text


def test_mcp_sdk_tool_calls_and_logout_revocation(live):
    employee = live["employee"]
    login(employee, "employee")
    credential = employee.post("/api/mcp/token")
    credential.raise_for_status()
    headers = {"Authorization": f"Bearer {credential.json()['access_token']}"}

    async def verify_tools():
        async with (
            httpx.AsyncClient(headers=headers, timeout=90) as http,
            streamable_http_client(f"{BASE_URL}/mcp/", http_client=http) as (read, write, _),
            ClientSession(read, write) as mcp,
        ):
            await mcp.initialize()
            tools = await mcp.list_tools()
            assert {tool.name for tool in tools.tools} == {
                "document_search",
                "equipment_lookup",
                "maintenance_history",
                "document_comparison",
            }
            response = await mcp.call_tool("equipment_lookup", {"code": "ZZ-9999"})
            assert not response.isError
            assert response.structuredContent == {"equipment": None}

    asyncio.run(verify_tools())
    assert employee.post("/api/auth/logout").status_code == 204
    assert employee.get("/api/me").status_code == 401
    response = employee.post(
        "/mcp/", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    assert response.status_code == 401


def test_scanned_pdf_is_indexed_and_cited_at_its_physical_page(live, make_scanned_pdf):
    admin, employee = live["admin"], live["employee"]
    login(admin, "admin")
    login(employee, "employee")
    code = "SC-" + str(uuid4().int % 10**8).zfill(8)
    title = f"Synthetic scan verification {code}"
    equipment = admin.post("/api/equipment", json={"code": code, "name": title, "confirmed": True})
    equipment.raise_for_status()
    pdf = make_scanned_pdf(
        f"Native cover for {code}",
        f"{code} has a standard filter inspection interval of 63 days.",
        "Filterkontroll ska utföras var fjärde vecka.",
    )
    response = upload(admin, title, "1.0", pdf, code=code)
    response.raise_for_status()
    record = response.json()["id"]
    try:
        assert wait_document(admin, record)["progress"] == 100
        scan = employee.get(f"/api/documents/{record}/pages/2")
        scan.raise_for_status()
        assert "63 days" in scan.json()["text"]
        swedish = employee.get(f"/api/documents/{record}/pages/3")
        swedish.raise_for_status()
        assert "fjärde vecka" in swedish.json()["text"].casefold()
        _, text, done = chat(
            employee,
            f"What is the standard filter inspection interval for {code}?",
            "bm25",
            answer_mode="extractive",
        )
        assert "63 days" in text
        assert any(c["document_id"] == record and c["page"] == 2 for c in done["citations"])
    finally:
        assert admin.delete(f"/api/documents/{record}").status_code in {204, 404}
        wait_document(admin, record, "absent")


def test_worker_recovers_a_stale_deletion(live):
    from datetime import UTC, datetime, timedelta

    from app.worker import recover_stale

    login(live["admin"], "admin")
    doc_id = str(uuid4())
    with SessionLocal.begin() as store:
        store.add(
            Document(
                id=doc_id,
                tenant="demo-forge",
                title="Stale deletion fixture",
                title_key=doc_id,
                version="1",
                visibility="workspace",
                status="deleting",
                sha256=doc_id,
                object_key=f"demo-forge/{doc_id}.pdf",
                job_touched_at=datetime.now(UTC) - timedelta(minutes=21),
            )
        )
    try:
        assert recover_stale() >= 1
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            with SessionLocal() as store:
                if store.get(Document, doc_id) is None:
                    return
            time.sleep(0.5)
        pytest.fail("Worker did not process the recovered deletion")
    finally:
        with SessionLocal.begin() as store:
            doc = store.get(Document, doc_id)
            if doc:
                store.delete(doc)


def test_scanned_table_answers_from_the_corresponding_row(live, scanned_table_pdf):
    admin, employee = live["admin"], live["employee"]
    login(admin, "admin")
    login(employee, "employee")
    code = "ST-" + str(uuid4().int % 10**8).zfill(8)
    title = f"Synthetic table verification {code}"
    admin.post("/api/equipment", json={"code": code, "name": title, "confirmed": True}).raise_for_status()
    response = upload(admin, title, "1.0", scanned_table_pdf, code=code)
    response.raise_for_status()
    record = response.json()["id"]
    try:
        wait_document(admin, record)
        page = employee.get(f"/api/documents/{record}/pages/2")
        page.raise_for_status()
        assert "| Intake filter | 63 days |" in page.json()["text"]
        assert "| Drive belt | 1000 hours |" in page.json()["text"]
        _, answer, done = chat(
            employee, f"What is the intake filter interval on {code}?", "bm25", answer_mode="extractive"
        )
        assert "63 days" in answer and "1000 hours" not in answer
        assert any(c["document_id"] == record and c["page"] == 2 for c in done["citations"])
    finally:
        assert admin.delete(f"/api/documents/{record}").status_code in {204, 404}
        wait_document(admin, record, "absent")
