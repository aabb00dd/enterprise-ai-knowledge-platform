# Release notes

## Recommended version

Recommend **0.2.0** as the next minor pre-1.0 release. The project currently declares version `0.1.0` in `pyproject.toml`; this recommendation does not itself change the package version or announce a published release.

## Changes in this release preparation

- Standardized the README sections and added direct testing, deployment-scope, and known-limitations guidance while retaining its measured results and architecture information.
- Added the 2026 `aabb00dd` copyright notice to the AGPL license file without changing the AGPL terms or removing third-party attribution.
- Added this release checklist. No application code, dependencies, or runtime behavior changed.

## Verification

Run the existing checks from the repository root:

```sh
uv sync --locked
uv run --no-sync pytest -m "not integration"
uv run --no-sync ruff check backend evaluation
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run build
./scripts/configure-local.sh --demo
docker compose config --quiet
docker compose up -d --build --wait --wait-timeout 360
export API_BASE_URL=http://localhost:3000
curl --fail --retry 5 --retry-connrefused "$API_BASE_URL/healthz"
curl --fail "$API_BASE_URL/readyz"
curl --fail http://localhost:8180/realms/knowledge/.well-known/openid-configuration
uv run --no-sync pytest -m integration
uv run --no-sync python -m evaluation.seed --url "$API_BASE_URL" --equipment M-204
npm --prefix frontend ci
(cd frontend && npx playwright install --with-deps chromium)
npm --prefix frontend run e2e
docker compose down --volumes
```

For this release-preparation change, all four frontend unit tests passed and the frontend TypeScript/production build succeeded. Python tests, Ruff, and live integration checks were not run in this checkout because `uv`, pytest, and Ruff are unavailable. The current pull-request Actions run requires action and has no jobs; run the full CI workflow successfully before publishing.

## Known limitations

- Evaluation results use small synthetic/public datasets and do not demonstrate generalization to real operational corpora. Domain review is required for high-consequence use.
- Local CPU generation can be slow and fall back to extractive responses; published quality results apply only to the documented datasets and models.
- The PDF parser is bounded but shares the worker filesystem identity. Arbitrary external uploads require further worker isolation and an approved malware-analysis service.
- The optional Docling and development profiles include an upstream Pillow advisory with no patched version; the default deployment excludes Pillow.
- Docker Compose is for local/demo use. Production identity, transport security, service isolation, secrets, and backup operations remain the deployer's responsibility.

See [README.md](README.md), [security and publication review](docs/security.md), [runtime verification](docs/verification.md), [operations](docs/operations.md), and [ingestion](docs/ingestion.md) for scope and details.
