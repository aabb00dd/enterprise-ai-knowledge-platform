# Portfolio material

## CV project

**Fieldwork · Industrial Knowledge Assistant**

- Built a FastAPI and React workspace for equipment manuals and maintenance records, with asynchronous PDF ingestion, document versioning and page-level citations.
- Implemented and evaluated BM25, multilingual Qdrant retrieval, reciprocal rank fusion, query expansion and cross-encoder reranking on a labeled English and Swedish synthetic corpus.
- Orchestrated authorized equipment and maintenance lookups in LangGraph and verified workspace isolation, document permissions and read-only MCP tools.
- Tested the upload-to-answer journey against PostgreSQL, Redis, Celery, Qdrant and S3-compatible storage, with automated API and browser checks.

## LinkedIn project description

I built Fieldwork, an industrial knowledge assistant for searching equipment manuals and maintenance records. A user can ask about a machine, check its documented maintenance recommendations against the latest service record, and open the exact pages behind the answer.

The stack uses FastAPI, React, PostgreSQL and Qdrant. The retrieval evaluation compares six approaches on a 170-question English and Swedish synthetic dataset with a separate held-out split. The application enforces workspace and document permissions before retrieving evidence or invoking read-only agent tools. The repository includes reproducible fixtures, evaluation scripts, automated tests and screenshots from the running app.

## Case study

### Operational problem

Industrial support teams often split equipment information across manual revisions, shift handbooks and maintenance registers. A useful assistant must identify the applicable revision, preserve traceability to physical pages, and stay within the permissions of the person asking. The demo uses a fictional fleet to reproduce these constraints without exposing company or university material.

### Implementation

I adapted reciprocal rank fusion from the BTH coursework project I coauthored with Casper Aborres. The independent platform replaces the coursework's in-process index with Qdrant and a PostgreSQL metadata layer. Celery processes PDFs asynchronously, and the React interface exposes indexing status, current and archived revisions, and evidence inspection. A bounded LangGraph workflow retrieves authorized passages and equipment records. The answer layer quotes source text and assigns citations on the server.

### Verification

The verification joins infrastructure, retrieval and user experience. It exercises an actual PDF upload and vector index, compares versions, checks direct and retrieval permissions, verifies references in a live conversation and tests revocation of a separate MCP credential on sign-out. The held-out benchmark measured 306 answer streams across six retrieval paths. All paths reached 100% Recall@5 on the synthetic corpus, with mean retrieval of 7.2 ms for BM25 and 32.6 ms for hybrid. See the [measured evaluation](evaluation.md), [test results](verification.md) and [application screenshots](screenshots/).

### Next engineering step

Evaluate the same workflow with a separately labeled industrial corpus and domain reviewers. Focus on ambiguous revisions, low-quality PDFs, multilingual wording and multi-document conditions where lexical matching is weak.

## Demonstrated skills

- Python API development with FastAPI, Pydantic, SQLAlchemy and Alembic.
- React and TypeScript application development with Tailwind CSS.
- PDF ingestion with PyMuPDF, asynchronous processing with Celery and Redis, and object storage with an S3-compatible API.
- Sparse, dense and hybrid retrieval, multilingual embeddings, Qdrant filtering, cross-encoder reranking and page-level grounding.
- LangGraph workflow design, typed tools, MCP and deterministic calculations.
- OIDC registration, role-based document access, tenant isolation and audit logging.
- Reproducible retrieval benchmarking and end-to-end testing with pytest, Vitest and Playwright.
- Langfuse instrumentation with persisted retrieval spans and linked feedback.
