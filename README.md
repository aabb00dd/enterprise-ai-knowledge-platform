# Fieldwork

Fieldwork is an industrial documentation assistant. It helps teams retrieve maintenance instructions, compare revisions, look up service history, and verify an answer against its source page.

A synthetic equipment fleet includes service manuals, shift handbooks, conflicting policies, archived revisions and restricted memos. The demo can answer “What maintenance is recommended for machine M-204, when was it last serviced, and which documentation supports the recommendation?” The answer combines accessible passages with the equipment maintenance register.

## Run locally

Use Docker Compose v2 and a Linux amd64 runtime. The first run downloads container images and the open embedding models. The default answer mode uses local extractive selection and requires no API key or subscription.

```sh
./scripts/configure-local.sh --demo
docker compose up -d --build --wait
docker compose exec api python -m evaluation.seed --url http://127.0.0.1:8000
```

Open [the workspace](http://localhost:3000) and choose a synthetic employee or administrator. [OpenAPI](http://localhost:3000/docs), [liveness](http://localhost:3000/healthz) and [readiness](http://localhost:3000/readyz) share the app origin. OIDC registration and sign-in use the bundled Keycloak realm independently of demo identities. The generated `.env` has the local endpoint and private credentials. Default Compose ports for backing services are loopback-only.

For an OIDC-only local workspace, omit `--demo` when generating a new configuration or set `ENABLE_DEMO_AUTH=false` before starting the API. Use Keycloak's printed local URL and the generated credentials in your private `.env` to manage the realm. A production identity provider must supply signed workspace and role claims and register the exact callback URI.

To run Ollama selection on the same machine, start and pull the chosen model, set `GENERATION_MODE=ollama`, and recreate the API. The hosted option requires an HTTPS OpenAI-compatible endpoint, a model identifier, and an API key in private configuration.

```sh
docker compose --profile ollama up -d ollama
docker compose exec ollama ollama pull qwen2.5:1.5b
# Set GENERATION_MODE=ollama in .env
docker compose up -d --force-recreate api
```

For local observability, see [verification and configuration](docs/verification.md). [OCR and document ingestion details](docs/ingestion.md). For optional Docling conversion, set `INCLUDE_DOCLING=true` and `PROCESSOR=docling` in the private environment and rebuild.

## Capabilities

- Upload, version, reindex and delete PDFs with background progress, visibility rules and page citations.
- Retrieve through BM25, multilingual dense vectors, rank fusion, query expansion and cross-encoder reranking.
- Ask bilingual questions, inspect cited page text, compare versions, and see insufficient-evidence or conflict results.
- Run a bounded LangGraph workflow for evidence search, validated arithmetic, authorized equipment and maintenance lookup, and a downloadable report.
- Use role-based workspace and document permissions across the conversation history, API and read-only MCP tools.
- Review audit activity, answer feedback and the measured retrieval comparison from the frontend.

| Layer | Components |
| --- | --- |
| Web | React, TypeScript, Tailwind CSS, Vite |
| API and identity | FastAPI, OpenAPI, Authlib OIDC, Keycloak, Redis sessions |
| Persistence | PostgreSQL, Alembic, Qdrant, SeaweedFS S3 |
| Ingestion and retrieval | Celery, Redis, PyMuPDF, optional Docling, Sentence Transformers, BM25, reciprocal rank fusion, cross-encoder |
| Assistant | LangGraph, extractive selection, optional Ollama and hosted model selection |
| Evaluation and operations | Held-out benchmark, optional RAGAS and Langfuse, pytest, Vitest, Playwright, Docker Compose, GitHub Actions |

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

## Evaluation and evidence

The benchmark uses 170 labeled synthetic questions, including a 51-question held-out split with equipment absent from the development set. The suite measures ranking, evidence citations, response quality and latency, refusals and permission outcomes along six retrieval paths. See [evaluation](docs/evaluation.md) for reproduction and results, and [verification](docs/verification.md) for tests and runtime evidence.

The held-out run measured 306 responses. All six strategies reached 100% Recall@5. BM25 and hybrid reached 100% on the fixture correctness checks, and dense retrieval reached 94.1%. Mean retrieval time was 7.2 ms for BM25, 32.6 ms for hybrid and 840.1 ms for the LangGraph path. These figures describe the synthetic fixture and the measured runtime.

![Fieldwork answering a maintenance question with page references](docs/screenshots/knowledge-assistant.png)

The archived BTH results used university course slides and a different grading method. They are reported separately in [the coursework audit](docs/audit-and-plan.md).

## Attribution

The retrieval project adapts the reciprocal rank fusion routine from BTH DV2658 Project 2520 by Abdalrahman Mohammed and Casper Aborres. The original MIT notice is preserved in [LICENSES/BTH-MIT.txt](LICENSES/BTH-MIT.txt). Fieldwork is released under [AGPL-3.0-or-later](LICENSE) to align with the default PyMuPDF distribution. See [NOTICE](NOTICE), [the source coursework](https://github.com/aabb00dd/BTH-Engineering-Coursework/tree/f998735e5a53d10a903cf1e5637bc769e56f6fa8/Python/generative-ai/hybrid-rag) and [CONTRIBUTING.md](CONTRIBUTING.md).
