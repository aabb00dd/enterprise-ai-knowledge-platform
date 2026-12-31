"""Read-only Streamable HTTP tools backed by the application's access controls."""

import secrets
from contextlib import contextmanager
from datetime import date
from hashlib import sha256
from time import time
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool

from .agent import EquipmentToolInput, compare_versions, lookup_equipment, lookup_maintenance
from .auth import Principal, actor, audit, bind_principal, rate_limit, redis, resolve_session
from .config import settings
from .db import SessionLocal
from .equipment import load_equipment
from .retrieval import Hit, retrieve
from .schemas import ComparisonInput, EquipmentCode, Identifier, Question, SearchInput

cfg = settings()
router = APIRouter(prefix="/mcp", tags=["MCP"])
ACCESS_SECONDS = 900
SCOPE = "knowledge:read"
endpoint = f"{cfg.app_origin.rstrip('/')}/mcp/"


def credential_key(token: str) -> str:
    return f"mcp:{sha256(token.encode()).hexdigest()}"


def resolve_credential(token: str, store) -> Principal | None:
    if len(token) != 43:
        return None
    return resolve_session(redis.get(credential_key(token)), store)


class WorkspaceTokenVerifier:
    async def verify_token(self, token: str) -> AccessToken | None:
        def validate() -> AccessToken | None:
            with SessionLocal() as store:
                principal = resolve_credential(token, store)
                if principal is None:
                    return None
                ttl = redis.ttl(credential_key(token))
                if ttl <= 0:
                    return None
                return AccessToken(
                    token=token,
                    client_id="workspace-session",
                    scopes=[SCOPE],
                    subject=principal.subject,
                    expires_at=int(time()) + ttl,
                    resource=endpoint,
                )

        return await run_in_threadpool(validate)


@router.post("/token")
def issue_token(request: Request, principal: Principal = Depends(actor)):
    session_id = request.session["sid"]
    token = secrets.token_urlsafe(32)
    try:
        remaining = redis.ttl(f"session:{session_id}")
        if remaining <= 0:
            raise HTTPException(401, "Sign in to continue")
        expires_in = min(ACCESS_SECONDS, remaining)
        redis.set(credential_key(token), session_id, ex=expires_in)
    except RedisError as exc:
        raise HTTPException(503, "Session service unavailable") from exc
    with SessionLocal.begin() as store:
        bind_principal(store, principal)
        audit(store, principal, "mcp.credential_created", "session")
    return {"access_token": token, "token_type": "Bearer", "expires_in": expires_in, "endpoint": endpoint}


origin = cfg.app_origin.rstrip("/")
origin_url = urlsplit(origin)
allowed_hosts = [origin_url.netloc]
if origin_url.hostname in {"localhost", "127.0.0.1", "::1"}:
    allowed_hosts.extend(["localhost:*", "127.0.0.1:*", "[::1]:*"])
mcp = FastMCP(
    "Industrial Knowledge",
    instructions="Read only. Search and lookup tools use the signed-in member's company and document permissions.",
    stateless_http=True,
    json_response=True,
    streamable_http_path="/",
    max_request_body_size=32_768,
    token_verifier=WorkspaceTokenVerifier(),
    auth=AuthSettings(
        issuer_url=origin,
        required_scopes=[SCOPE],
        resource_server_url=None,
        validate_token_resource=False,
    ),
    transport_security=TransportSecuritySettings(
        allowed_hosts=allowed_hosts,
        allowed_origins=[origin],
    ),
)


@contextmanager
def tool_session():
    access = get_access_token()
    with SessionLocal() as store:
        principal = resolve_credential(access.token, store) if access else None
        if principal is None:
            raise PermissionError("MCP session expired or was revoked")
        rate_limit(f"user:{principal.tenant}:{principal.subject}", cfg.requests_per_minute)
        bind_principal(store, principal)
        yield store, principal


class SearchResult(BaseModel):
    hits: list[Hit]
    retrieval_ms: float


class EquipmentRecord(BaseModel):
    code: str
    name: str
    description: str


class EquipmentResult(BaseModel):
    equipment: EquipmentRecord | None


class MaintenanceRecord(BaseModel):
    id: str
    serviced_on: date
    description: str


class MaintenanceResult(BaseModel):
    equipment: str | None
    events: list[MaintenanceRecord]


class ComparisonResult(BaseModel):
    title: str
    first_version: str
    second_version: str
    changes: list[str]
    truncated: bool


@mcp.tool()
def document_search(query: Question, equipment_code: EquipmentCode | None = None) -> SearchResult:
    """Search authorized current document pages and return page-level references."""
    with tool_session() as (store, principal):
        args = SearchInput(query=query, equipment_code=equipment_code)
        hits, latency = retrieve(store, principal, args)
        return SearchResult(hits=hits, retrieval_ms=round(latency, 3))


@mcp.tool()
def equipment_lookup(code: EquipmentCode) -> EquipmentResult:
    """Find an equipment record within the current workspace."""
    with tool_session() as (store, principal):
        record = lookup_equipment(store, principal, EquipmentToolInput(code=code))
        return EquipmentResult(equipment=EquipmentRecord.model_validate(record) if record else None)


@mcp.tool()
def maintenance_history(code: EquipmentCode) -> MaintenanceResult:
    """Return up to ten recent maintenance events for authorized equipment."""
    with tool_session() as (store, principal):
        request = EquipmentToolInput(code=code)
        if load_equipment(store, principal, request.code) is None:
            return MaintenanceResult(equipment=None, events=[])
        events = [
            MaintenanceRecord.model_validate(row) for row in lookup_maintenance(store, principal, request)
        ]
        return MaintenanceResult(equipment=request.code, events=events)


@mcp.tool()
def document_comparison(first: Identifier, second: Identifier) -> ComparisonResult:
    """Compare two authorized revisions of the same document without modifying them."""
    with tool_session() as (store, principal):
        return ComparisonResult.model_validate(
            compare_versions(store, principal, ComparisonInput(first=first, second=second))
        )


mcp_app = mcp.streamable_http_app()
