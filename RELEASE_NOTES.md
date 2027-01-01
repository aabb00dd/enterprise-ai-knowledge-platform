# Fieldwork v0.2.0 — release notes

## Release scope

Fieldwork v0.2.0 is a **pre-1.0 portfolio/demo release** of the enterprise AI knowledge platform. It is not a claim of production readiness for high-consequence industrial operations.

This release formalizes the existing validated implementation, aligns the backend and frontend versions, and records the known limitations. No new application functionality or dependency upgrades are included in this release commit.

## Included capabilities

- Multilingual English/Swedish document ingestion and hybrid retrieval with Qdrant.
- Page-level evidence citations, extractive fallbacks, and optional grounded LLM generation.
- LangGraph workflow orchestration and read-only MCP tools.
- OIDC/Keycloak authentication, tenant-aware authorization, and PostgreSQL row-level security.
- Asynchronous document processing via Celery/Redis, S3-compatible storage, and PDF/OCR workflows.
- React/TypeScript frontend, Docker Compose demo environment, monitoring hooks, and evaluation tooling.
- Automated Python, frontend, integration, Playwright, dependency and secret-scan checks.

## Version changes

- Python project: `pyproject.toml` → `0.2.0`.
- Frontend: `frontend/package.json` → `0.2.0`.
- Lockfile metadata: `uv.lock` and `frontend/package-lock.json` synchronized without changing third-party dependency versions.

## Verification

The preceding main-branch commit (`f127ee4`) passed all CI jobs on December 31, 2026: [successful CI run](https://github.com/aabb00dd/enterprise-ai-knowledge-platform/actions/runs/53002106787). That run is **not** a substitute for validating the final v0.2.0 commit.

Before publishing this release, confirm the release commit passes all jobs of [GitHub Actions CI](https://github.com/aabb00dd/enterprise-ai-knowledge-platform/actions/workflows/ci.yml), including:
- Python unit and evaluation tests, frontend unit tests and TypeScript production build.
- Docker Compose startup, API/OIDC readiness, live integration tests and Playwright workflows.
- Secret scanning and Python/Node dependency audits.

The release tag must point to the exact verified commit on `main`, not to an unmerged PR branch.

## Known limitations

- Retrieval and answer-quality results are based on small synthetic/public test datasets; they do not prove generalization to real industrial data. Human review is required for high-consequence use.
- CPU LLM generation may be slow or fall back to extractive answers; grounded answer correctness and genuine generation coverage have documented limitations.
- The PDF parsing worker shares its filesystem identity with other worker operations. Accepting arbitrary untrusted uploads requires stronger isolation and approved malware analysis.
- Optional Docling/development profiles have a documented upstream Pillow advisory; default-profile exclusions must not be interpreted as a complete platform security guarantee.
- Docker Compose is a demo/local setup, not a fully hardened production deployment. Production operators must establish identity, TLS, isolation, secret management, backups and recovery policies.

## Documentation

See [README](README.md), [evaluation](docs/evaluation.md), [runtime verification](docs/verification.md), [security](docs/security.md), and [operations](docs/operations.md). 
