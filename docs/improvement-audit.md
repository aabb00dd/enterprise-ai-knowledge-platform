# Fieldwork improvement audit

The published baseline is commit `2cea4f2` and GitHub Actions run 52728669311. The original BTH upstream stays at `f998735e5a53d10a903cf1e5637bc769e56f6fa8`. Historical benchmark results and screenshots remain available.

| Priority | Work | Verified evidence | Remaining work |
| --- | --- | --- | --- |
| P0 | Database row security and session authority | Scoped PostgreSQL transactions, concurrent policy tests, quota serialization and existing MCP revocation tests | Upstream OIDC role changes require synchronization or another sign-in |
| P0 | Upload isolation and lifecycle | Bounded networkless parser subprocess, physical-page OCR, linked table cells, and stale deletion through Redis and the worker | Dedicated filesystem isolation and managed malware analysis for arbitrary external uploads |
| P0 | Deployment dependencies | Default dependency closure excludes Pillow. CI audits production Python/npm dependencies and history | Optional Docling and development Pillow advisory awaits upstream patch |
| P1 | Genuine grounded Ollama and hosted protocol | Genuine cited local and two-source responses, 12 generated stress responses, HTTPS wire test, owner-reported manual external hosted verification, and Langfuse generation-span export | Automated external hosted-provider measurement, broader validation and persistence of a generated trace in the Langfuse console |
| P1 | Evaluation | Frozen stress split, public industrial PDFs, six strategies, paired mode benchmark and one matched case scored in RAGAS | Independent blind labels, larger semantic judge coverage, broader domain validation |
| P1 | Retrieval scalability and recovery | 136 migrated vectors with zero recomputation, scoped two-workspace load comparison, verified PostgreSQL/Qdrant/S3 restore | Production-sized corpora and sustained load |
| P1 | Document layout | Ruled table extraction from native and raster-only pages, physical citations, multilingual Tesseract, and CPU Docling evidence | Unruled or degraded table layouts and optional vision-language understanding |
| P2 | Portfolio | Updated CV, LinkedIn and portfolio copy with verified results, separate website pull request | Website deployment preview requires an author recognized by its Vercel project |

See the [verification record](verification.md), [evaluation protocol](evaluation.md), [security review](security.md) and [operating guide](operations.md).
