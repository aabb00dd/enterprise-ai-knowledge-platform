# Coursework audit and delivery plan

Reviewed BTH DV2658 Project 2520 at commit `f998735e5a53d10a903cf1e5637bc769e56f6fa8` in a read-only checkout. The project is credited to Abdalrahman Mohammed and Casper Aborres. The repository's reuse notes qualify the scope of its MIT license. The repository owner confirmed permission to republish adapted team code. The new project preserves the original notice and project credits and excludes the course report, lecture PDFs, coursework questions, cached outputs, and model weights.

The original pipeline extracts slide-level text with PyMuPDF, segments it with an overlapping token window, retrieves with BM25 and BGE/FAISS, combines results with weighted reciprocal rank fusion, and checks Phi-3 citations against the retrieved slide labels. The reusable material is the ranking routine, tokenization and evaluation approach. Slide identifiers become tenant-scoped document version IDs and page numbers. PostgreSQL holds control-plane state, and Qdrant replaces the local FAISS index. The app builds citations against server-owned records. The notebook keeps documents, indexes and answers in process or on disk. It has no tenant permissions, ingestion queue, lifecycle controls, or web API.

The archived comparison lists fact Recall@5 of 93.8% BM25, 90.0% dense, and 97.4% hybrid on 36 answerable questions. The archived per-question CSV can verify hybrid metrics without the source slides. Re-executing the original retrieval and generation requires six course PDFs and the original rater/judge artifacts, which the public checkout excludes. The coursework measured its own corpus and hardware, so its figures are historical context for the synthetic benchmark.

| Phase | Acceptance criteria |
| --- | --- |
| Data and retrieval | Run migrations and storage services. Upload an original PDF, index it in the background, and retrieve tenant-filtered pages through sparse, dense, and hybrid search. Reindex and delete it through the API. |
| Identity and workflows | Verify OIDC or isolated demo identity, role enforcement, document permissions, a bounded LangGraph workflow, source preview, and insufficient-evidence handling. |
| Application | Run React and API together. Complete upload, indexing, questioning, citations, feedback and deletion in the browser. |
| Evaluation and publication | Run frozen held-out questions, archive measured results and authentic screenshots, review dependencies and repository content, and publish fresh history after the review. |

Sources of API compatibility: [Qdrant Query API](https://qdrant.tech/documentation/concepts/search/), [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api), [Authlib Starlette client](https://docs.authlib.org/en/latest/client/starlette.html), [Sentence Transformers](https://sbert.net/docs/sentence_transformer/usage/usage.html), [Celery tasks](https://docs.celeryq.dev/en/stable/userguide/tasks.html), [SQLAlchemy transactions](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html).
