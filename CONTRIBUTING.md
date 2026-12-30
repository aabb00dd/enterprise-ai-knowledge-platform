# Contributing

Use Python 3.12 and uv, Node.js 22, and Docker Compose v2 on a Linux amd64 runtime. Run `uv sync --locked` from the root and `npm ci` from `frontend/`. Set up local credentials with `./scripts/configure-local.sh --demo` for disposable synthetic tests.

```sh
uv run --no-sync pytest -m "not integration"
uv run --no-sync ruff check backend evaluation
npm --prefix frontend test
npm --prefix frontend run build
docker compose up -d --build --wait
API_BASE_URL=http://localhost:3000 uv run --no-sync pytest -m integration
uv run --no-sync python -m evaluation.seed --equipment M-204
npm --prefix frontend run e2e
```

Add new database changes as Alembic revisions. Keep authorization checks at the API boundary and before retrieval or tools. Extend the synthetic development split for tuning and keep measured held-out results tied to their dataset and configuration. Commit synthetic test data only. Report a suspected security issue through the repository's private reporting channel when available or contact the maintainer directly with a minimal description.
