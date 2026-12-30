import logging
from contextlib import contextmanager
from functools import lru_cache

from .config import settings

logger = logging.getLogger(__name__)


@lru_cache
def client():
    cfg = settings()
    if not (cfg.langfuse_public_key and cfg.langfuse_secret_key):
        return None
    try:
        from langfuse import Langfuse

        return Langfuse(
            public_key=cfg.langfuse_public_key,
            secret_key=cfg.langfuse_secret_key.get_secret_value(),
            host=cfg.langfuse_host,
            timeout=5,
            flush_interval=2,
        )
    except Exception as exc:
        logger.warning("telemetry_init_error type=%s", type(exc).__name__)
        return None


@contextmanager
def observe(name: str, kind: str = "span", metadata: dict | None = None):
    sdk = client()
    if sdk is None:
        yield None
        return
    with sdk.start_as_current_observation(name=name, as_type=kind, metadata=metadata or {}) as span:
        yield span


def score(trace_id: str | None, name: str, value: float) -> None:
    sdk = client()
    if trace_id and sdk:
        try:
            sdk.create_score(trace_id=trace_id, name=name, value=value)
        except Exception as exc:
            logger.warning("score_error type=%s", type(exc).__name__)
