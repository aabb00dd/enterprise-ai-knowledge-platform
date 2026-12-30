# Verification

The verification environment uses Python 3.12 and Node.js 24. It runs PostgreSQL and Redis from Compose and Qdrant 1.16.2, SeaweedFS 4.59, and Keycloak 26.4.7 as local services. Uvicorn and Celery use the project's locked Python environment. The two Sentence Transformers models use the pinned revisions in the application configuration. The seeded dataset, generated PDF bytes, indexed data and account fixtures are synthetic.

## Results

| Check | Result |
| --- | --- |
| Python unit and evaluation tests | 11 passed |
| Live API, PostgreSQL, Qdrant, S3 and Celery | Health/origin and lifecycle tests passed |
| Authenticated MCP SDK | Typed output and logout revocation passed after a targeted correction |
| Vitest and Vite | Four tests passed and the production build succeeded |
| Playwright with Chromium | Six passed, including live Keycloak registration |
| Compose and GitHub workflow | Compose configurations and workflow lint passed. PostgreSQL and Redis containers passed health checks. |
| Full application image | The daemon ran out of overlay space while unpacking the Node base image. Full Compose startup remains unverified here. |
| GitHub Actions | Workflow prepared. A hosted run requires publication. |

The lifecycle test uploaded, indexed, queried, reindexed, and deleted real PDFs. It inspected the persisted Qdrant generation and PostgreSQL page and chunk rows, checked role and tenant isolation, and verified that purged citations became unavailable in conversation history.

## Reproduce the checks

```sh
uv run --no-sync pytest -m 'not integration'
API_BASE_URL=http://localhost:3000 uv run --no-sync pytest -m integration
npm --prefix frontend test
npm --prefix frontend run build
PLAYWRIGHT_BASE_URL=http://localhost:3000 npm --prefix frontend run e2e
docker compose config --quiet
```

The pytest integration suite inspects PostgreSQL and Qdrant after a real upload and background index. It checks user, document and workspace scope through API calls. The browser suite uses the same real app and tests source pages, document versions, mobile navigation, agent output, a confirmed delete, and OIDC registration. Run the synthetic seeder before browser tests.

## Application evidence

| View | Evidence |
| --- | --- |
| Maintenance question with two sources | [Assistant](screenshots/knowledge-assistant.png) |
| Verified physical page and source version | [Citation panel](screenshots/page-citation.png) |
| Current and archived document versions | [Document library](screenshots/document-library.png) |
| Equipment service history at 390 px | [Mobile workspace](screenshots/mobile-equipment.png) |
| Measured held-out results in the app | [Retrieval dashboard](screenshots/retrieval-evaluation.png) |

![Fieldwork answering a question about synthetic equipment M-204](screenshots/knowledge-assistant.png)

The complete held-out run and its charts are under [evaluation](evaluation.md), separate from the archived [coursework baseline](audit-and-plan.md).

## Observability configuration

Optional Langfuse SDK instrumentation adds a trace per assistant query, retrieval and validation spans, tool spans, generation usage when reported by a model, and a linked feedback score. The application adds prompt-version metadata and emits structured request events. It sends counts, timestamps and status to telemetry and keeps questions and passage text in the application data store.

```sh
./scripts/configure-observability.sh
docker compose --env-file .env --env-file .local/langfuse.env \
  -f compose.yaml -f infra/compose.langfuse.yaml up -d --build
```

The local Langfuse console uses port 3100. Credentials for the console and project are generated in the ignored `.local/langfuse.env`. Use the separate configuration for a deployment with its own PostgreSQL, Redis, ClickHouse and object storage.

## Security scope

See [security and publication review](security.md) for the controls, rights and limits. Source inputs, accounts and restricted fixtures are synthetic. The OSV batch query covered 140 pinned deployable Python package versions and returned zero advisories. It checked the upstream PyTorch version for the CPU-index build. The runtime PyPI audit had reported zero advisories earlier, and a final PyPI repeat encountered an HTTP 503. The production npm audit reported zero advisories. The Matplotlib development installation included Pillow 13.0.0, with advisory CVE-2026-137940. The deployed dependency set excludes both Matplotlib and Pillow. The tracked workflow also scans Git history and production npm dependencies.

The BTH upstream main was read at commit `f998735e5a53d10a903cf1e5637bc769e56f6fa8`. All work and commits were made in the independent repository.
