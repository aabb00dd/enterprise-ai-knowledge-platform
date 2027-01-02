# Fieldwork

Fieldwork is an industrial documentation assistant. It helps teams retrieve maintenance instructions, compare revisions, look up service history, and verify an answer against its source page.

A synthetic equipment fleet includes service manuals, shift handbooks, conflicting policies, archived revisions and restricted memos. The demo can answer “What maintenance is recommended for machine M-204, when was it last serviced, and which documentation supports the recommendation?” The answer combines accessible passages with the equipment maintenance register.

## Installation and local demo

Use Docker Compose v2 and a Linux amd64 runtime. The first run downloads container images and the open embedding models. The default answer mode uses local extractive selection and requires no API key or subscription.

```sh
./scripts/configure-local.sh --demo
docker compose up -d --build --wait
docker compose exec api python -m evaluation.seed --url http://127.0.0.1:8000
```

Open [the workspace](http://localhost:3000) and choose a synthetic employee or administrator. [OpenAPI](http://localhost:3000/docs), [liveness](http://localhost:3000/healthz) and [readiness](http://localhost:3000/readyz) share the app origin. OIDC registration and sign-in use the bundled Keycloak realm independently of demo identities. The generated `.env` has the local endpoint and private credentials. Default Compose ports for backing services are loopback-only.

For an OIDC-only local workspace, omit `--demo` when generating a new configuration or set `ENABLE_DEMO_AUTH=false` before starting the API. Use Keycloak's printed local URL and the generated credentials in your private `.env` to manage the realm. A production identity provider must supply signed workspace and role claims and register the exact callback URI.

To enable genuine Ollama synthesis on the same machine, start and pull the chosen model, set `GENERATION_MODE=ollama`, and recreate the API. The hosted option requires an HTTPS OpenAI-compatible endpoint, a model identifier, and an API key in private configuration.

```sh
docker compose --profile ollama up -d ollama
docker compose exec ollama ollama pull qwen2.5:1.5b
# Set GENERATION_MODE=ollama in .env
docker compose up -d --force-recreate api
```

Select Extractive or Generative in the assistant. The server validates generated text against authorized evidence and can serve an extractive answer if synthesis is unavailable or rejected. See [runtime verification](docs/verification.md), [OCR and optional Docling setup](docs/ingestion.md), and [backup and recovery](docs/operations.md).

## Main functionality

- Upload, version, reindex and delete PDFs with background progress, visibility rules and page citations.
- Retrieve through Qdrant sparse vectors with BM25-style term weighting, multilingual dense vectors, rank fusion, query expansion and cross-encoder reranking.
- Ask bilingual questions, inspect cited page text, compare versions, and see insufficient-evidence or conflict results.
- Run a bounded LangGraph workflow for evidence search, validated arithmetic, authorized equipment and maintenance lookup, and a downloadable report.
- Use role-based workspace and document permissions across the conversation history, API and read-only MCP tools.
- Review audit activity, answer feedback and the measured retrieval comparison from the frontend.

### Technology stack

| Layer | Components |
| --- | --- |
| Web | React, TypeScript, Tailwind CSS, Vite |
| API and identity | FastAPI, OpenAPI, Authlib OIDC, Keycloak, Redis sessions |
| Persistence | PostgreSQL, Alembic, Qdrant, SeaweedFS S3 |
| Ingestion and retrieval | Celery, Redis, PyMuPDF, Tesseract, optional Docling, Sentence Transformers, Qdrant sparse retrieval, reciprocal rank fusion, cross-encoder |
| Assistant | LangGraph, extractive evidence, grounded Ollama synthesis and an HTTPS hosted adapter |
| Evaluation and operations | Held-out benchmark, optional RAGAS and Langfuse, pytest, Vitest, Playwright, Docker Compose, GitHub Actions |

### Architecture

```mermaid
flowchart LR
  UI["React workspace"] --> API["FastAPI and MCP"]
  API --> PG["PostgreSQL"]
  API --> Q["Qdrant"]
  API --> S3["S3-compatible storage"]
  API --> ID["OIDC and Redis sessions"]
  API --> REDIS["Redis task broker"]
  REDIS --> WORKER["Celery PDF and embedding worker"]
  WORKER --> S3
  WORKER --> PG
  WORKER --> Q
```

Detailed retrieval, agent, data and authentication diagrams are in [architecture](docs/architecture.md). Publication scope and mitigations are in [security](docs/security.md). [MCP integration](docs/mcp.md) includes a client example.

## Verified results

The benchmark uses 170 labeled synthetic questions, including a 51-question held-out split with equipment absent from the development set. The suite measures ranking, evidence citations, response quality and latency, refusals and permission outcomes along six retrieval paths. See [evaluation](docs/evaluation.md) for reproduction and results, and [verification](docs/verification.md) for tests and runtime evidence.

The original Fieldwork run measured 306 extractive responses across six strategies. The newer stress suite measured 96 extractive responses across 16 harder held-out questions and 48 paired generation requests across eight questions. Extractive Recall@5 ranged from 95% to 100%, while answer correctness ranged from 50% to 56%. The generation trial served 12 genuine Ollama answers and recorded the extractive outcomes for the other requests. A bounded RAGAS sample scored one generated answer at 0.50 faithfulness. [Evaluation, measured artifacts and limitations](docs/evaluation.md)

In a 48-request, four-client run across two workspaces, lexical search P95 was 143 ms with Qdrant sparse vectors and 682 ms with the previous per-query BM25 construction. All responses stayed within their authorized workspace. [Concurrent load measurements](docs/verification.md)

The manual quality follow-up raised correctness from 20% to 40% when replaying the original hybrid page ranks. On a fresh 12-question holdout, extractive correctness remained 5/12 and generation-request correctness improved from 4/12 to 5/12. Genuine generation on the small CPU model fell from 2/12 to 1/12. The ruled-table OCR path preserves cell boundaries and page citations. [Follow-up benchmarks and RAGAS rubrics](docs/evaluation.md#manual-answer-quality-follow-up)

![Fieldwork answering a maintenance question with page references](docs/screenshots/knowledge-assistant.png)

The archived BTH results used university course slides and a different grading method. They are reported separately in [the coursework audit](docs/audit-and-plan.md).

## Testing

From the repository root, install the locked Python and frontend dependencies, then run the same unit, lint and build checks used by CI:

```sh
uv sync --locked
uv run --no-sync pytest -m "not integration"
uv run --no-sync ruff check backend evaluation
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run build
```

The live API, database, and browser checks require Docker Compose and are described in [the CI workflow](.github/workflows/ci.yml) and [runtime verification](docs/verification.md).

## Deployment

Docker Compose is provided for local and demonstration use; this repository does not include a production deployment manifest. A production operator must configure a trusted OIDC provider, HTTPS origins, private service networking and secrets, and suitable worker isolation. Review [security boundaries](docs/security.md) and [backup and recovery](docs/operations.md) before exposing an installation.

## Known limitations

- Published evaluation results use small, public synthetic fixtures and do not establish generalization to operational industrial data. Independent domain review and testing on the intended corpus are necessary, especially for high-consequence answers.
- Local CPU generation can be slow and may fall back to extractive answers. The measured generation acceptance and correctness results are limited to the documented models and test sets.
- PDF parsing runs in a bounded subprocess but shares the worker's filesystem identity. Deployments accepting arbitrary external uploads need additional worker isolation and an organization-approved malware analysis service.
- The optional Docling and development profiles include an upstream Pillow advisory with no patched version; the default deployment excludes Pillow. See the [advisory scope](docs/ingestion.md#pillow-advisory-scope).

See [release notes](RELEASE_NOTES.md) for the published release, source version-alignment history, and verification checklist.

## Attribution

Fieldwork is copyright © 2026 aabb00dd and released under [AGPL-3.0-or-later](LICENSE), consistent with the default PyMuPDF distribution. The retrieval project adapts the reciprocal rank fusion routine from BTH DV2658 Project 2520 by Abdalrahman Mohammed and Casper Aborres. The original MIT notice is preserved in [LICENSES/BTH-MIT.txt](LICENSES/BTH-MIT.txt). See [NOTICE](NOTICE), [the source coursework](https://github.com/aabb00dd/BTH-Engineering-Coursework/tree/f998735e5a53d10a903cf1e5637bc769e56f6fa8/Python/generative-ai/hybrid-rag) and [CONTRIBUTING.md](CONTRIBUTING.md).
