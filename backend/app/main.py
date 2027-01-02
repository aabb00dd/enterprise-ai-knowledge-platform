import json
import logging
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware
from starlette.staticfiles import StaticFiles

from . import auth, chat, documents, equipment
from .agent import run_agent
from .auth import Principal, actor, admin
from .config import ROOT, settings
from .db import Audit, Document, Equipment, SessionLocal, session
from .mcp_server import mcp_app
from .mcp_server import router as mcp_router
from .retrieval import retrieve
from .schemas import SearchInput
from .storage import objects, vectors

cfg = settings()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp_app.router.lifespan_context(mcp_app):
        yield


app = FastAPI(
    title="Industrial Knowledge Platform",
    version="0.2.0",
    docs_url="/docs",
    redoc_url=None,
    lifespan=lifespan,
)
secret = cfg.session_secret.get_secret_value()
if len(secret) < 32:
    raise RuntimeError("SESSION_SECRET must contain at least 32 characters")
app.add_middleware(
    SessionMiddleware,
    secret_key=secret,
    session_cookie="knowledge_session",
    same_site="lax",
    max_age=auth.SESSION_SECONDS,
    https_only=cfg.cookie_secure,
)


class RequestBodyLimit:
    """Apply limits to received bytes before form parsing or JSON decoding."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or not scope["path"].startswith("/api/")
            or scope["method"] not in {"POST", "PUT", "DELETE", "PATCH"}
        ):
            await self.app(scope, receive, send)
            return
        lengths = [value for name, value in scope["headers"] if name == b"content-length"]
        if len(lengths) > 1 or (lengths and (len(lengths[0]) > 12 or not lengths[0].isdigit())):
            await JSONResponse({"detail": "Invalid Content-Length"}, status_code=400)(scope, receive, send)
            return
        cap = cfg.max_upload_mb * 1024 * 1024 + 128 * 1024 if scope["path"] == "/api/documents" else 65536
        if lengths and int(lengths[0]) > cap:
            await JSONResponse({"detail": "Request exceeds the configured size limit"}, status_code=413)(
                scope, receive, send
            )
            return
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > cap:
                    raise HTTPException(413, "Request exceeds the configured size limit")
            return message

        await self.app(scope, limited_receive, send)


app.add_middleware(RequestBodyLimit)


@app.middleware("http")
async def request_boundary(request: Request, call_next):
    start = perf_counter()
    if request.url.path.startswith("/api/") and request.method in {"POST", "PUT", "DELETE", "PATCH"}:
        origin = request.headers.get("origin")
        allowed = {cfg.app_origin.rstrip("/")}
        if cfg.enable_demo_auth:
            allowed.update({"http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:5173"})
        if origin and origin not in allowed:
            return JSONResponse({"detail": "Request origin is not allowed"}, status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Cross-site writes are blocked"}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    if not request.url.path.startswith(("/docs", "/openapi")):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
    route = request.scope.get("route")
    logger.info(
        "http_request method=%s route=%s status=%s latency_ms=%.1f",
        request.method,
        getattr(route, "path", "unmatched"),
        response.status_code,
        (perf_counter() - start) * 1000,
    )
    return response


@app.get("/healthz", tags=["health"])
def health():
    return {"status": "ok"}


@app.get("/readyz", tags=["health"])
def readiness():
    checks = {}
    for component, check in (
        ("postgres", _database_ready),
        ("redis", lambda: auth.redis.ping()),
        ("qdrant", lambda: vectors().get_collections()),
        ("object_storage", lambda: objects().head_bucket(Bucket=cfg.s3_bucket)),
    ):
        try:
            check()
            checks[component] = "ok"
        except Exception as exc:
            logger.warning("readiness_error component=%s type=%s", component, type(exc).__name__)
            checks[component] = "unavailable"
    ready = all(value == "ok" for value in checks.values())
    return JSONResponse(
        {"status": "ready" if ready else "unavailable", "checks": checks}, status_code=200 if ready else 503
    )


def _database_ready() -> None:
    with SessionLocal() as db:
        db.execute(text("SELECT 1 FROM workspaces LIMIT 1"))


api = APIRouter(prefix="/api")
api.include_router(auth.router)
api.include_router(documents.router)
api.include_router(equipment.router)
api.include_router(chat.router)
api.include_router(mcp_router)


@api.get("/config")
def public_config():
    return {
        "demo_enabled": cfg.enable_demo_auth,
        "oidc_enabled": bool(cfg.oidc_issuer),
        "generation_mode": cfg.generation_mode,
        "generation_modes": ["extractive", "generative"]
        if cfg.generation_mode != "extractive"
        else ["extractive"],
    }


@api.get("/me")
def profile(principal: Principal = Depends(actor)):
    return principal


@api.post("/search", tags=["retrieval"])
def search(body: SearchInput, principal: Principal = Depends(actor), db: Session = Depends(session)):
    tools = []
    if body.strategy == "agent":
        result = run_agent(db, principal, body.query, body.limit, body.include_archived, body.equipment_code)
        hits, latency, tools = result["hits"], result["retrieval_ms"], result["tools"]
    else:
        hits, latency = retrieve(db, principal, body)
    return {"hits": [asdict(hit) for hit in hits], "retrieval_ms": round(latency, 3), "tools": tools}


@api.get("/admin/stats", tags=["administration"])
def stats(principal: Principal = Depends(admin), db: Session = Depends(session)):
    tenant = principal.tenant
    documents_by_status = dict(
        db.execute(
            select(Document.status, func.count())
            .where(Document.tenant == tenant, Document.status != "deleting")
            .group_by(Document.status)
        ).all()
    )

    def count(model) -> int:
        return db.scalar(select(func.count()).select_from(model).where(model.tenant == tenant)) or 0

    activity = db.execute(text("SELECT * FROM public.fieldwork_workspace_assistant_counts()")).one()
    events = db.scalars(
        select(Audit).where(Audit.tenant == tenant).order_by(Audit.created_at.desc()).limit(30)
    )
    return {
        "documents": sum(documents_by_status.values()),
        "ready": documents_by_status.get("ready", 0),
        "processing": documents_by_status.get("processing", 0) + documents_by_status.get("queued", 0),
        "failed": documents_by_status.get("failed", 0),
        "equipment": count(Equipment),
        "conversations": activity.conversations,
        "feedback": activity.feedback,
        "audit": [{"action": event.action, "created_at": event.created_at} for event in events],
    }


@api.get("/evaluation", tags=["evaluation"])
def evaluation(_: Principal = Depends(actor)):
    try:
        return json.loads(cfg.evaluation_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"available": False, "strategies": {}, "detail": "No benchmark artifact has been generated."}


app.include_router(api)
app.mount("/mcp", mcp_app)
ui = cfg.ui_dist or next(
    (path for path in (ROOT / "backend/static", ROOT / "frontend/dist") if (path / "index.html").is_file()),
    ROOT / "frontend/dist",
)
if (ui / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=ui / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    if path == "api" or path.startswith("api/") or path.startswith(".") or path.startswith("mcp"):
        raise HTTPException(404, "Route not found")
    if "." in path and "/" not in path:
        asset = ui / Path(path).name
        if asset.is_file():
            return FileResponse(asset)
        raise HTTPException(404, "Asset not found")
    if (ui / "index.html").is_file():
        return FileResponse(ui / "index.html", headers={"Cache-Control": "no-cache"})
    return {"service": "Industrial Knowledge Platform", "documentation": "/docs"}
