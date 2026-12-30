# Portfolio material

## CV project

**Fieldwork · Industrial Knowledge Assistant**

- Built a FastAPI and React workspace for equipment manuals and maintenance records, with asynchronous English and Swedish OCR, versioning and physical-page citations.
- Migrated lexical and multilingual dense retrieval to Qdrant, reducing P95 lexical search from 682 to 143 ms in a 48-request concurrent test.
- Verified PostgreSQL row-level tenant isolation and read-only MCP tools, and ran bilingual evidence retrieval with LangGraph and cited Ollama synthesis.
- Tested the upload-to-answer journey against PostgreSQL, Redis, Celery, Qdrant and S3-compatible storage, with automated API and browser checks.

## LinkedIn project description

I built Fieldwork, an industrial knowledge assistant for searching equipment manuals and maintenance records. A user can ask about a machine, check its documented maintenance recommendations against the latest service record, and open the exact pages behind the answer.

The stack uses FastAPI, React, PostgreSQL and Qdrant. The retrieval evaluation compares six approaches on a 170-question English and Swedish synthetic dataset with a separate held-out split. Fieldwork enforces database row-level and document permissions before retrieval and read-only agent tools. A separate stress benchmark compares the extractive and local Ollama paths and exposes evidence and language limitations. The repository includes reproducible fixtures, evaluation scripts, automated tests and screenshots from the running app.

## Case study

### Operational problem

Industrial support teams often split equipment information across manual revisions, shift handbooks and maintenance registers. A useful assistant must identify the applicable revision, preserve traceability to physical pages, and stay within the permissions of the person asking. The demo uses a fictional fleet to reproduce these constraints without exposing company or university material.

### Implementation

I adapted reciprocal rank fusion from the BTH coursework project I coauthored with Casper Aborres. The independent platform replaces the coursework's in-process index with Qdrant and a PostgreSQL metadata layer. Celery processes PDFs asynchronously, and the React interface exposes indexing status, current and archived revisions, and evidence inspection. A bounded LangGraph workflow retrieves authorized passages and equipment records. The answer layer quotes source evidence or requests local Ollama synthesis. The server validates the output and assigns page citations.

### Verification

The verification joins infrastructure, retrieval and user experience. It exercises an actual PDF upload and vector index, compares versions, checks direct and retrieval permissions, verifies references in a live conversation and tests revocation of a separate MCP credential on sign-out. The original held-out suite measured 306 streams. A harder suite measured 96 extractive responses and 48 paired generation requests across six strategies. The paired run served 12 genuine Ollama answers and exposed limits in answer correctness and citation coverage despite high retrieval recall. See the [measured evaluation](evaluation.md), [test results](verification.md) and [application screenshots](screenshots/).

### Next engineering step

The supplemental public corpus includes an OSHA scan and NIOSH table pages. A larger externally labeled industrial corpus and domain reviewers are needed to measure evidence coverage and semantic grounding across more equipment and document formats.

## Demonstrated skills

- Python API development with FastAPI, Pydantic, SQLAlchemy and Alembic.
- React and TypeScript application development with Tailwind CSS.
- PDF ingestion with PyMuPDF, asynchronous processing with Celery and Redis, and object storage with an S3-compatible API.
- Sparse, dense and hybrid retrieval, multilingual embeddings, Qdrant filtering, cross-encoder reranking and page-level grounding.
- LangGraph workflow design, typed tools, MCP and deterministic calculations.
- OIDC registration, role-based document access, tenant isolation and audit logging.
- Reproducible retrieval benchmarking and end-to-end testing with pytest, Vitest and Playwright.
- Langfuse instrumentation with persisted retrieval spans and linked feedback.
