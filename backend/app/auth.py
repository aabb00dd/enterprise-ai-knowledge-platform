import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from time import time

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from httpx import HTTPError
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.responses import RedirectResponse

from .config import settings
from .db import Audit, Membership, SessionLocal, User, Workspace, scope_request, session
from .schemas import DemoInput

cfg = settings()
redis = Redis.from_url(cfg.redis_url, decode_responses=True, socket_timeout=3)
router = APIRouter(prefix="/auth", tags=["authentication"])
oauth = OAuth()
SESSION_SECONDS = 8 * 60 * 60
WORKSPACE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{43}")
MEMBERSHIP_ROLES = frozenset({"admin", "employee"})


@dataclass(frozen=True)
class Principal:
    subject: str
    tenant: str
    role: str
    name: str

    @property
    def admin(self) -> bool:
        return self.role == "admin"


if cfg.oidc_issuer:
    issuer = cfg.oidc_issuer.rstrip("/")
    oidc_kwargs = {"scope": "openid profile", "code_challenge_method": "S256", "timeout": 12}
    if not cfg.oidc_client_secret:
        oidc_kwargs["token_endpoint_auth_method"] = "none"
    discovery = {"server_metadata_url": f"{issuer}/.well-known/openid-configuration"}
    if cfg.oidc_backchannel:
        private = cfg.oidc_backchannel.rstrip("/")
        discovery = {
            "issuer": issuer,
            "authorize_url": f"{issuer}/protocol/openid-connect/auth",
            "access_token_url": f"{private}/protocol/openid-connect/token",
            "jwks_uri": f"{private}/protocol/openid-connect/certs",
            "id_token_signing_alg_values_supported": ["RS256"],
        }
    oauth.register(
        "provider",
        client_id=cfg.oidc_client_id,
        client_secret=cfg.oidc_client_secret.get_secret_value() if cfg.oidc_client_secret else None,
        client_kwargs=oidc_kwargs,
        **discovery,
    )


def audit(db: Session, actor: Principal, action: str, target: str) -> None:
    db.add(Audit(tenant=actor.tenant, subject=actor.subject, action=action, target=target))


def rate_limit(key: str, limit: int) -> None:
    bucket = sha256(f"{key}:{int(time()) // 60}".encode()).hexdigest()
    try:
        with redis.pipeline() as pipe:
            count, _ = pipe.incr(f"rate:{bucket}").expire(f"rate:{bucket}", 70).execute()
    except RedisError as exc:
        raise HTTPException(503, "Session or rate-limit service unavailable") from exc
    if count > limit:
        raise HTTPException(429, "Rate limit exceeded", headers={"Retry-After": "60"})


def resolve_session(token: str | None, db: Session) -> Principal | None:
    if not isinstance(token, str) or not SESSION_ID.fullmatch(token):
        return None
    key = f"session:{token}"
    data = redis.get(key)
    if not isinstance(data, str):
        return None
    fields = data.split("|")
    if len(fields) != 3:
        return None
    subject, tenant, granted_role = fields
    if not subject or not WORKSPACE_ID.fullmatch(tenant) or granted_role not in MEMBERSHIP_ROLES:
        return None
    member = db.get(Membership, (subject, tenant))
    if not member or member.role != granted_role:
        redis.delete(key)
        return None
    user = db.get(User, subject)
    if not user:
        return None
    return Principal(subject, tenant, granted_role, user.name)


def bind_principal(db: Session, principal: Principal) -> None:
    scope_request(db, tenant=principal.tenant, subject=principal.subject, role=principal.role)


def actor(request: Request, db: Session = Depends(session)) -> Principal:
    try:
        principal = resolve_session(request.session.get("sid"), db)
    except RedisError as exc:
        raise HTTPException(503, "Session service unavailable") from exc
    if principal is None:
        raise HTTPException(401, "Sign in to continue")
    bind_principal(db, principal)
    rate_limit(f"user:{principal.tenant}:{principal.subject}", cfg.requests_per_minute)
    return principal


def admin(principal: Principal = Depends(actor)) -> Principal:
    if not principal.admin:
        raise HTTPException(403, "Administrator access is required")
    return principal


def establish(request: Request, principal: Principal, expires_at: int | None = None) -> None:
    previous = request.session.get("sid")
    token = secrets.token_urlsafe(32)
    if expires_at is not None and expires_at <= time():
        raise HTTPException(401, "OpenID Connect sign-in failed")
    expiry = {"ex": SESSION_SECONDS} if expires_at is None else {"exat": expires_at}
    try:
        with redis.pipeline() as pipe:
            pipe.set(
                f"session:{token}",
                f"{principal.subject}|{principal.tenant}|{principal.role}",
                **expiry,
            )
            if isinstance(previous, str) and SESSION_ID.fullmatch(previous):
                pipe.delete(f"session:{previous}")
            pipe.execute()
    except RedisError as exc:
        raise HTTPException(503, "Session service unavailable") from exc
    request.session.clear()
    request.session["sid"] = token


def provision(db: Session, principal: Principal, name: str) -> None:
    db.execute(insert(Workspace).values(id=principal.tenant, name=name).on_conflict_do_nothing())
    user = insert(User).values(subject=principal.subject, name=principal.name)
    db.execute(user.on_conflict_do_update(index_elements=["subject"], set_={"name": user.excluded.name}))
    member = insert(Membership).values(
        subject=principal.subject, tenant=principal.tenant, role=principal.role
    )
    db.execute(
        member.on_conflict_do_update(
            index_elements=["subject", "tenant"], set_={"role": member.excluded.role}
        )
    )
    audit(db, principal, "auth.sign_in", principal.subject)
    db.commit()


def rate_limit_sign_in(request: Request, limit: int) -> None:
    client = request.client
    rate_limit(f"auth:{client.host if client else 'unknown'}", limit)


@router.post("/demo")
def demo(body: DemoInput, request: Request, db: Session = Depends(session)):
    if not cfg.enable_demo_auth:
        raise HTTPException(404, "Demo sign-in is disabled")
    rate_limit_sign_in(request, 120)
    tenant = f"demo-{body.workspace}"
    name = f"Demo {body.role.title()}"
    principal = Principal(f"{tenant}-{body.role}", tenant, body.role, name)
    provision(db, principal, f"{body.workspace.title()} Works")
    establish(request, principal)
    return principal


@router.get("/login")
async def login(request: Request):
    if not cfg.oidc_issuer:
        raise HTTPException(503, "OpenID Connect is not configured")
    await run_in_threadpool(rate_limit_sign_in, request, 30)
    redirect = cfg.oidc_redirect_uri or f"{cfg.app_origin.rstrip('/')}/api/auth/callback"
    try:
        return await oauth.provider.authorize_redirect(request, redirect)
    except HTTPError as exc:
        raise HTTPException(503, "OpenID Connect provider unavailable") from exc


def oidc_session_expiry(claim: object) -> int:
    if not isinstance(claim, (int, float)) or isinstance(claim, bool):
        raise ValueError("Invalid ID token expiration")
    if isinstance(claim, float) and not isfinite(claim):
        raise ValueError("Invalid ID token expiration")
    now = time()
    deadline = int(min(claim, now + SESSION_SECONDS))
    if deadline <= now:
        raise ValueError("ID token has expired")
    return deadline


def finish_oidc_sign_in(request: Request, principal: Principal, expires_at: int) -> None:
    with SessionLocal() as db:
        provision(db, principal, principal.tenant)
    establish(request, principal, expires_at)


@router.get("/callback")
async def callback(request: Request):
    if not cfg.oidc_issuer:
        raise HTTPException(503, "OpenID Connect is not configured")
    await run_in_threadpool(rate_limit_sign_in, request, 30)
    try:
        token = await oauth.provider.authorize_access_token(request)
        if not isinstance(token.get("id_token"), str) or not token["id_token"]:
            raise ValueError("Missing ID token")
        claims = token["userinfo"]
        if not isinstance(claims, Mapping):
            raise ValueError("Invalid ID token claims")
        subject = claims.get("sub")
        if claims.get("iss") != issuer or not isinstance(subject, str) or not subject:
            raise ValueError("Invalid issuer or subject")
        expires_at = oidc_session_expiry(claims.get("exp"))
        tenant = claims.get("workspace")
        if not isinstance(tenant, str) or not WORKSPACE_ID.fullmatch(tenant) or tenant.startswith("demo-"):
            raise HTTPException(403, "Your identity has no provisioned workspace")
        roles = claims.get("roles", [])
        if not isinstance(roles, list) or not MEMBERSHIP_ROLES.intersection(roles):
            raise HTTPException(403, "Your identity has no application role")
        sub = sha256(f"{cfg.oidc_issuer}|{subject}".encode()).hexdigest()
        principal = Principal(
            sub,
            tenant,
            "admin" if "admin" in roles else "employee",
            str(claims.get("name") or claims.get("preferred_username") or "Workspace member")[:120],
        )
    except HTTPError as exc:
        raise HTTPException(503, "OpenID Connect provider unavailable") from exc
    except (OAuthError, KeyError, ValueError, TypeError) as exc:
        raise HTTPException(401, "OpenID Connect sign-in failed") from exc
    await run_in_threadpool(finish_oidc_sign_in, request, principal, expires_at)
    return RedirectResponse("/", status_code=303)


@router.post("/logout", status_code=204)
def logout(request: Request):
    token = request.session.get("sid")
    if isinstance(token, str) and SESSION_ID.fullmatch(token):
        try:
            redis.delete(f"session:{token}")
        except RedisError as exc:
            raise HTTPException(503, "Session service unavailable") from exc
    request.session.clear()
    return Response(status_code=204)
