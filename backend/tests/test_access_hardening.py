import asyncio
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from app import auth, documents, mcp_server
from app.db import Membership, User
from app.schemas import EquipmentCode
from botocore.response import StreamingBody
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError
from redis.exceptions import ConnectionError
from starlette.requests import ClientDisconnect, Request


def signed_in_request(session_id=None):
    session = {"sid": session_id} if session_id else {}
    return Request({"type": "http", "session": session})


def test_existing_session_requires_sign_in_after_role_change(monkeypatch):
    principal = auth.Principal("member", "forge", "employee", "Workspace member")
    store = Mock()
    membership = SimpleNamespace(role="employee")
    user = SimpleNamespace(name="Workspace member")
    rows = {
        (Membership, ("member", "forge")): membership,
        (User, "member"): user,
    }
    store.get.side_effect = lambda table, key: rows.get((table, key))
    backend = MagicMock()
    pipeline = backend.pipeline.return_value.__enter__.return_value
    records = {}
    pipeline.set.side_effect = lambda key, value, *, ex: records.update({key: value})
    backend.get.side_effect = records.get
    backend.delete.side_effect = lambda key: records.pop(key, None)
    monkeypatch.setattr(auth, "redis", backend)
    request = signed_in_request()

    auth.establish(request, principal)
    token = request.session["sid"]
    assert auth.resolve_session(token, store) == principal
    pipeline.execute.assert_called_once()

    membership.role = "admin"
    assert auth.resolve_session(token, store) is None
    backend.delete.assert_called_once_with(f"session:{token}")
    membership.role = "employee"
    assert auth.resolve_session(token, store) is None


def test_old_session_records_require_sign_in(monkeypatch):
    backend = Mock()
    backend.get.return_value = "member|forge"
    monkeypatch.setattr(auth, "redis", backend)
    store = Mock()
    assert auth.resolve_session("R" * 43, store) is None
    store.get.assert_not_called()


def test_sign_in_rotates_existing_session_inside_the_transaction(monkeypatch):
    previous = "P" * 43
    backend = MagicMock()
    pipeline = backend.pipeline.return_value.__enter__.return_value
    monkeypatch.setattr(auth, "redis", backend)
    request = signed_in_request(previous)
    request.session["oidc_state"] = "previous state"
    principal = auth.Principal("member", "forge", "employee", "Workspace member")

    auth.establish(request, principal)
    token = request.session["sid"]
    assert request.session == {"sid": token}
    pipeline.set.assert_called_once_with(f"session:{token}", "member|forge|employee", ex=auth.SESSION_SECONDS)
    pipeline.delete.assert_called_once_with(f"session:{previous}")
    pipeline.execute.assert_called_once()


def test_oidc_session_uses_the_verified_token_deadline(monkeypatch):
    monkeypatch.setattr(auth, "time", lambda: 1_000.0)
    backend = MagicMock()
    pipeline = backend.pipeline.return_value.__enter__.return_value
    monkeypatch.setattr(auth, "redis", backend)
    request = signed_in_request()
    principal = auth.Principal("member", "forge", "employee", "Workspace member")

    deadline = auth.oidc_session_expiry(1_042)
    auth.establish(request, principal, deadline)

    pipeline.set.assert_called_once_with(
        f"session:{request.session['sid']}", "member|forge|employee", exat=1_042
    )
    assert auth.oidc_session_expiry(80_000) == 1_000 + auth.SESSION_SECONDS
    for rejected in (999, None, "1042", True, float("inf")):
        with pytest.raises(ValueError):
            auth.oidc_session_expiry(rejected)


def test_logout_changes_cookie_only_after_server_side_revocation(monkeypatch):
    token = "R" * 43
    session_request = signed_in_request(token)
    backend = Mock()
    backend.delete.side_effect = ConnectionError("temporary service failure")
    monkeypatch.setattr(auth, "redis", backend)

    with pytest.raises(HTTPException) as unavailable:
        auth.logout(session_request)

    assert unavailable.value.status_code == 503
    assert session_request.session["sid"] == token
    backend.delete.side_effect = None
    assert auth.logout(session_request).status_code == 204
    assert session_request.session == {}


def test_mcp_credential_uses_the_remaining_web_session_lifetime(monkeypatch):
    session_id = "R" * 43
    principal = auth.Principal("member", "forge", "employee", "Workspace member")
    backend = Mock()
    backend.ttl.return_value = 32
    store = MagicMock()
    monkeypatch.setattr(mcp_server, "redis", backend)
    monkeypatch.setattr(mcp_server, "SessionLocal", store)

    result = mcp_server.issue_token(signed_in_request(session_id), principal)

    assert result["expires_in"] == 32
    backend.set.assert_called_once_with(mcp_server.credential_key(result["access_token"]), session_id, ex=32)
    backend.ttl.return_value = -2
    with pytest.raises(HTTPException) as expired:
        mcp_server.issue_token(signed_in_request(session_id), principal)
    assert expired.value.status_code == 401
    assert backend.set.call_count == 1


def test_equipment_codes_share_the_same_canonical_format_across_clients():
    code = TypeAdapter(EquipmentCode)

    assert code.validate_python(" m-204 ") == "M-204"
    assert code.validate_python("M-204") == "M-204"
    with pytest.raises(ValidationError):
        code.validate_python("M_204")


def test_pdf_response_streams_attachment_and_closes_storage_body():
    class ObservedStorage(BytesIO):
        sizes = []

        def read(self, size=-1):
            self.sizes.append(size)
            assert 0 < size <= 64 * 1024
            return super().read(size)

    contents = b"%PDF-1.7 " + b" " * (130 * 1024)
    storage = ObservedStorage(contents)
    app = FastAPI()

    @app.get("/file")
    def download():
        return documents.PDFDownload(StreamingBody(storage, len(contents)), "synthetic", len(contents))

    with TestClient(app) as client:
        response = client.get("/file")

    assert response.content == contents
    assert response.headers["content-disposition"] == 'attachment; filename="synthetic.pdf"'
    assert response.headers["cache-control"] == "no-store"
    assert len(storage.sizes) >= 3
    assert storage.closed


def test_pdf_response_closes_storage_body_when_client_disconnects():
    storage = BytesIO(b"%PDF-1.7 synthetic")
    response = documents.PDFDownload(StreamingBody(storage, 18), "synthetic", 18)

    async def client_disconnected(_event):
        raise OSError("client disconnected")

    async def receive():
        return {"type": "http.disconnect"}

    with pytest.raises(ClientDisconnect):
        asyncio.run(response({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, client_disconnected))

    assert storage.closed


def test_enqueue_failure_does_not_replace_a_newer_generation(monkeypatch):
    document = SimpleNamespace(id="document", index_id="old", status="queued", error=None)
    store = Mock()
    store.refresh.side_effect = lambda row, **_: setattr(row, "index_id", "new")
    index = Mock()
    index.delay.side_effect = ConnectionError("temporary queue failure")
    monkeypatch.setattr(documents, "index_document", index)

    documents.enqueue(store, document)

    index.delay.assert_called_once_with("document", "old")
    assert document.status == "queued"
    assert document.error is None
    store.commit.assert_not_called()
