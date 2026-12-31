# syntax=docker/dockerfile:1

FROM node:22-bookworm-slim AS frontend
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.9 AS uv

FROM python:3.12-slim-bookworm AS application
RUN apt-get update \
    && apt-get install -y --no-install-recommends libseccomp2 tesseract-ocr tesseract-ocr-eng tesseract-ocr-swe \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONPATH="/app/backend:/app" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    HF_HOME=/models
WORKDIR /app
COPY pyproject.toml uv.lock ./
ARG INCLUDE_DOCLING=false
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ "$INCLUDE_DOCLING" = true ]; then \
        uv sync --locked --no-dev --extra observability --extra docling; \
    else \
        uv sync --locked --no-dev --extra observability; \
    fi
RUN groupadd --system --gid 10001 knowledge \
    && useradd --system --gid knowledge --uid 10001 --create-home knowledge \
    && install -d -o knowledge -g knowledge /models
COPY --chown=knowledge:knowledge backend/ /app/backend/
COPY --chown=knowledge:knowledge evaluation/ /app/evaluation/
COPY --from=frontend --chown=knowledge:knowledge /ui/dist/ /app/backend/static/
USER knowledge
WORKDIR /app/backend
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
