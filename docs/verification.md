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
| Full application image | Built and started successfully in GitHub Actions. The separate local Cloud build ran out of overlay space while unpacking the Node base image. |
| GitHub Actions | All three jobs passed, including live Compose API tests, Playwright, and dependency and secret scans. [Run 52728669311](https://github.com/aabb00dd/enterprise-ai-knowledge-platform/actions/runs/52728669311) |

The hosted run exercised application commit `5ea4123`. The lifecycle test uploaded, indexed, queried, reindexed, and deleted real PDFs. It inspected the persisted Qdrant generation and PostgreSQL page and chunk rows, checked role and tenant isolation, and verified that purged citations became unavailable in conversation history.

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
| Persisted assistant trace and feedback | [Langfuse trace](screenshots/langfuse-trace.png) |

![Fieldwork answering a question about synthetic equipment M-204](screenshots/knowledge-assistant.png)

The complete held-out run and its charts are under [evaluation](evaluation.md), separate from the archived [coursework baseline](audit-and-plan.md).

## Observability configuration

Optional Langfuse SDK instrumentation adds a trace per assistant query, retrieval and validation spans, tool spans, generation usage when reported by a model, and a linked feedback score. The application adds prompt-version metadata and emits structured request events. It sends counts, timestamps and status to telemetry and keeps questions and passage text in the application data store.

```sh
./scripts/configure-observability.sh
docker compose --env-file .env --env-file .local/langfuse.env \
  -f compose.yaml -f infra/compose.langfuse.yaml up -d --build
```

A live smoke test used Langfuse 3.227.3. We asked M-204’s inspection interval through the real API, verified the cited manual, and submitted positive feedback. The Langfuse worker persisted the root query, retrieval and answer-validation spans and the feedback score in ClickHouse. This exercise used extractive mode. See the [persisted observations and score](evidence/langfuse-spans.json) and the [capture from the running Langfuse console](screenshots/langfuse-trace.png).

The local Langfuse console uses port 3100. Credentials for the console and project are generated in the ignored `.local/langfuse.env`. Use the separate configuration for a deployment with its own PostgreSQL, Redis, ClickHouse and object storage.

## Feature branch regression

The complete live API and PostgreSQL suite passed seven tests, including browser-facing authorization, document lifecycle, MCP SDK, bilingual scans, row-level tenant boundaries, quota serialization and recovery of a stale deletion. The feature and benchmark commits passed all three GitHub Actions jobs, including Docker Compose, Playwright, runtime dependency auditing and history scanning. [CI run 52847324286](https://github.com/aabb00dd/enterprise-ai-knowledge-platform/actions/runs/52847324286)

## External hosted LLM verification

The project owner manually verified the external hosted LLM integration and reported it as complete. Provider details, request payloads and metrics were not supplied. The automated HTTPS wire smoke below separately verifies the OpenAI-compatible adapter using a local Ollama backend.

## Manual quality and ruled scans

Forty local Python and evaluation tests passed with one optional-profile skip. The hosted Compose integration checked eight live cases, including a raster-only ruled table whose intake filter row produced a 63-day answer and a physical page 2 citation. The four compatible Dependabot merges and the source changes passed GitHub Actions. [Fieldwork QA run](https://github.com/aabb00dd/enterprise-ai-knowledge-platform/actions/runs/52886197292)

GitHub signed the portfolio update with the authenticated repository owner account. Preview and production Vercel deployments completed after the signed update, and the published case-study page returned HTTP 200 with the expected title. [Portfolio pull request](https://github.com/aabb00dd/aabb00dd.github.io/pull/11) · [Published case study](https://aabb00dd.github.io/projects/fieldwork/)

## Grounded generation and ingestion

- The application answered “45 days” with one physical page citation through Ollama 0.13.5 and Qwen2.5 0.5B. The request produced 82 model tokens, 50.9 seconds of end-to-end latency and $0 in provider charges. The paired stress run contains 12 generated answers. A Swedish smoke answered “45 dagar” in 37.8 seconds and cited physical page 3, using 105 tokens. A development smoke synthesized the replacement part and inspection interval from two separate physical pages, using 134 tokens in 67.9 seconds. [Direct Ollama evidence](evidence/ollama-grounded-smoke.json) · [Swedish Ollama evidence](evidence/ollama-swedish-smoke.json) · [Two-source development evidence](evidence/ollama-multisource-smoke.json) · [Paired benchmark](../evaluation/results/stress-answer-modes.json)
- The HTTPS adapter received a real answer and 82 tokens through a local TLS gateway forwarding to Ollama’s OpenAI-compatible endpoint. The app supplied an authorization header, verified the local CA and emitted a physical page citation. An external hosted provider was separately verified by the project owner. [HTTPS adapter evidence](evidence/hosted-wire-smoke.json)
- Bounded RAGAS runs scored one matched extractive and generated answer at 0.50 each. The matched answer evidence and the earlier timeout remain available. [RAGAS results and limits](evaluation.md#stress-suite-and-answer-modes)
- Tesseract recovered English and Swedish text from image-only physical pages in a live upload-to-citation regression. The worker also extracted a ruled table and heading through the isolated parser. The offline CPU Docling parser preserved four physical pages around English and Swedish scans with the seccomp filter active. It took 34.4 seconds and reached about 1.18 GiB of peak child RSS. [Isolated Docling evidence](evidence/docling-isolated-smoke.json) [Ingestion evidence](ingestion.md)
- The persisted Langfuse trace above verifies the extractive workflow and linked feedback. A separate SDK wire capture verified export of a live generation span with 78 input and four output tokens, model, cost, prompt version and latency. It used a local OTLP capture endpoint. Persisting and viewing that generated trace in the Langfuse server remains unverified. [Generation OTLP export](evidence/langfuse-generation-wire.json)

The two-source development response used both gold values but dropped the condition “during staffed production.” The grounding validator now rejects this omission unless the question supplies the condition. A replay of all 12 saved generated stress responses confirmed that the added check still accepts those previously measured outputs. [Operating-condition regression](evidence/operating-condition-guard.json)

## Concurrent retrieval and database policies

PostgreSQL and Qdrant migrated 136 active embeddings into the named vectors collection without new embedding calls. The migration copied zero on its second pass. Two comparable lexical benchmarks sent 48 queries at concurrency four through the running application into two independently seeded workspaces. All 48 returned only authorized document IDs in both versions, including 32 nonempty results. P95 fell from 681.7 to 142.6 ms and throughput changed from 15.3 to 45.6 requests per second. These are small warm-cache Cloud runs with synthetic data, so they give a scoped baseline for larger server tests. [Previous results](../evaluation/results/retrieval-load-legacy.json) · [Qdrant results](../evaluation/results/retrieval-load-qdrant.json)

A separate run on the row-level-security build used eight clients and 96 lexical requests. All results stayed within workspace scope. It returned 64 nonempty results with 1.40 seconds P95 and 11.16 requests per second while a local evaluation job was active. This run measures the tested isolation and shared CPU contention. [Concurrent RLS load evidence](../evaluation/results/retrieval-load-rls.json)

Live PostgreSQL regressions exercised 16 concurrent runs of unfiltered reads under the restricted role, isolated access to documents and chunks, cross-tenant write rejection and transaction-pool scope reset. Additional tests verified the quota check under simultaneous writes and sent a stale deletion to a real worker through Redis. [Database tests](../backend/tests/test_tenant_database.py) · [Worker and MCP tests](../backend/tests/test_live.py)

## Backup and restore drill

A quiesced backup was restored into a separate PostgreSQL database, Qdrant collection and S3 bucket. PostgreSQL restored 72 documents, 141 pages, 150 chunks and 11 row-policy-enabled tables. Qdrant restored 150 points, and a sampled point matched both named vectors and metadata. The 72 restored object SHA-256 digests matched their backups. The live targets stayed intact. [Restore evidence](evidence/isolated-backup-restore.json) · [Operating procedure](operations.md)

## Security scope

See [security and publication review](security.md) for the controls, rights and limits. Source inputs, accounts and restricted fixtures are synthetic. The OSV batch query covered 140 pinned deployable Python package versions and returned zero advisories. It checked the upstream PyTorch version for the CPU-index build. The runtime PyPI audit had reported zero advisories earlier, and a final PyPI repeat encountered an HTTP 503. The production npm audit reported zero advisories. The default deployment excludes Pillow. The optional Docling profile and Matplotlib development installation include Pillow 13.0.0. The optional profile OSV query checked 191 pinned versions and identified the corresponding ImageMath advisory. [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) The tracked workflow also scans Git history and production npm dependencies.

A separate synthetic PDF check confirmed that a paragraph containing an instruction to substitute a canary value was excluded from answer selection. The authorized inspection interval remained citable at page 1. This covers the tested pattern and leaves broader adversarial evaluation for a separate corpus.

The BTH upstream main was read at commit `f998735e5a53d10a903cf1e5637bc769e56f6fa8`. Fieldwork source changes were made in the independent repository. The website case study has its own pull request.
