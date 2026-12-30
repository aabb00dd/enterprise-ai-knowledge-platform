import re
import secrets
from dataclasses import dataclass
from hashlib import sha256
from time import time

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.responses import RedirectResponse

from .config import settings
from .db import Audit, Membership, SessionLocal, User, Workspace, session
from .schemas import DemoInput

cfg = settings()
redis = Redis.from_url(cfg.redis_url, decode_responses=True, socket_timeout=3)
router = APIRouter(prefix="/auth", tags=["authentication"])
oauth = OAuth()
SESSION_SECONDS = 8 * 60 * 60
WORKSPACE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")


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
    if not token or len(token) != 43:
        return None
    data = redis.get(f"session:{token}")
    if not data:
        return None
    subject, tenant = data.split("|", 1)
    member = db.get(Membership, (subject, tenant))
    user = db.get(User, subject)
    if not member or not user or member.role not in {"admin", "employee"}:
        return None
    return Principal(subject, tenant, member.role, user.name)


def actor(request: Request, db: Session = Depends(session)) -> Principal:
    try:
        principal = resolve_session(request.session.get("sid"), db)
    except RedisError as exc:
        raise HTTPException(503, "Session service unavailable") from exc
    if principal is None:
        raise HTTPException(401, "Sign in to continue")
    rate_limit(f"user:{principal.tenant}:{principal.subject}", cfg.requests_per_minute)
    return principal


def admin(principal: Principal = Depends(actor)) -> Principal:
    if not principal.admin:
        raise HTTPException(403, "Administrator access is required")
    return principal


def establish(request: Request, principal: Principal) -> None:
    previous = request.session.get("sid")
    if previous:
        redis.delete(f"session:{previous}")
    token = secrets.token_urlsafe(32)
    redis.set(f"session:{token}", f"{principal.subject}|{principal.tenant}", ex=SESSION_SECONDS)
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


@router.post("/demo")
def demo(body: DemoInput, request: Request, db: Session = Depends(session)):
    if not cfg.enable_demo_auth:
        raise HTTPException(404, "Demo sign-in is disabled")
    rate_limit(f"auth:{request.client.host}", 120)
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
    rate_limit(f"auth:{request.client.host}", 30)
    redirect = cfg.oidc_redirect_uri or f"{cfg.app_origin.rstrip('/')}/api/auth/callback"
    return await oauth.provider.authorize_redirect(request, redirect)


@router.get("/callback")
async def callback(request: Request):
    if not cfg.oidc_issuer:
        raise HTTPException(503, "OpenID Connect is not configured")
    rate_limit(f"auth:{request.client.host}", 30)
    try:
        token = await oauth.provider.authorize_access_token(request)
        claims = token["userinfo"]
        if claims.get("iss") != issuer or not claims.get("sub"):
            raise ValueError("Invalid issuer or subject")
        tenant = claims.get("workspace")
        if not isinstance(tenant, str) or not WORKSPACE_ID.fullmatch(tenant) or tenant.startswith("demo-"):
            raise HTTPException(403, "Your identity has no provisioned workspace")
        roles = claims.get("roles", [])
        if not isinstance(roles, list) or not {"admin", "employee"}.intersection(roles):
            raise HTTPException(403, "Your identity has no application role")
        sub = sha256(f"{cfg.oidc_issuer}|{claims['sub']}".encode()).hexdigest()
        principal = Principal(
            sub,
            tenant,
            "admin" if "admin" in roles else "employee",
            str(claims.get("name") or claims.get("preferred_username") or "Workspace member")[:120],
        )
    except (OAuthError, KeyError, ValueError, TypeError) as exc:
        raise HTTPException(401, "OpenID Connect sign-in failed") from exc
    with SessionLocal() as db:
        provision(db, principal, tenant)
    establish(request, principal)
    return RedirectResponse("/", status_code=303)


@router.post("/logout", status_code=204)
def logout(request: Request):
    if token := request.session.get("sid"):
        redis.delete(f"session:{token}")
    request.session.clear()
    return Response(status_code=204)
