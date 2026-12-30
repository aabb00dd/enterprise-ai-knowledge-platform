# Architecture

Fieldwork is an industrial documentation assistant. The web application and OpenAPI endpoints share one FastAPI origin. The application stores documents, retrieves authorized passages, and uses those passages to answer questions with verifiable page references.

```mermaid
flowchart LR
  UI["React workspace"] --> API["FastAPI API"]
  CLIENT["MCP client"] --> API
  API --> IDP["OpenID Connect provider"]
  API --> REDIS["Redis sessions and rate limits"]
  API --> PG["PostgreSQL control plane"]
  API --> S3["S3-compatible PDF storage"]
  API --> BROKER["Celery broker on Redis"]
  BROKER --> WORKER["Ingestion worker"]
  WORKER --> S3
  WORKER --> PG
  WORKER --> QDRANT["Qdrant"]
  API --> QDRANT
  API -. optional .-> GEN["Ollama or hosted model"]
  API -. optional .-> TRACE["Langfuse"]
```

## Document lifecycle

An administrator uploads a PDF within the configured request and page limits. PostgreSQL uniqueness constraints identify identical files and duplicate versions per workspace. The API assigns object names and sends the document ID and indexing generation to the background worker.

The worker scans PDF structure, extracts physical pages, creates overlapping word windows, and embeds them with a pinned multilingual Sentence Transformers model. Docling can be selected for layout-aware conversion. The worker publishes rows and vectors behind an indexing generation. A search can discover the generation only after its document is marked ready. Reindexing creates a new generation and schedules cleanup of the previous vector generation. Deletion hides the document before retrying physical cleanup in S3, Qdrant, and PostgreSQL. Archived versions can be viewed or compared by authorized users and are omitted from ordinary chat retrieval.

```mermaid
stateDiagram-v2
  [*] --> Queued
  Queued --> Processing
  Processing --> Ready
  Processing --> Failed
  Failed --> Queued: retry
  Ready --> Queued: reindex
  Queued --> Deleting
  Processing --> Deleting
  Ready --> Deleting
  Failed --> Deleting
  Deleting --> [*]: purge
```

## Retrieval and answer construction

```mermaid
flowchart TD
  Q["Question and authenticated membership"] --> S["Authorized ready document generations in PostgreSQL"]
  S --> B["BM25 over authorized chunks"]
  S --> D["Qdrant filtered by workspace and generation"]
  B --> R["Reciprocal rank fusion"]
  D --> R
  R --> C["Optional multilingual cross-encoder"]
  C --> P["Parent page lookup and citation validation"]
  P --> A["Answer, evidence warning, or refusal"]
```

Sparse retrieval uses BM25 over an authorized working set because the benchmark is deliberately small. Dense retrieval passes workspace and allowed generation filters to Qdrant before vector scoring. The application resolves returned IDs against the same authorized PostgreSQL chunks. Strategies include reciprocal rank fusion, controlled English and Swedish query expansion, and cross-encoder reranking. Candidates collapse to physical page locations before answer construction. Configuration controls chunk length and overlap. Models are downloaded by revision in safetensors format. [Embedding model](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) · [Cross-encoder](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1)

The default mode selects and quotes relevant evidence. Local Ollama and optional OpenAI-compatible hosting can select evidence indices. An output validator checks indices and overlap with the deterministic coverage gate. The server alone renders excerpts and assigns citation numbers. Arithmetic uses validated decimal operands from retrieved evidence. Conflict detection compares normalized numeric assertions across current sources and explicitly reports disagreements. The browser receives NDJSON after answer validation and can open the citation's physical page through an independently authorized endpoint.

## Agent execution

```mermaid
flowchart LR
  START["Start"] --> IDENTIFY["Identify optional equipment code"]
  IDENTIFY --> RETRIEVE["Retrieve authorized pages"]
  RETRIEVE --> TOOLS["Look up equipment and service records"]
  TOOLS --> OPS["Optional version comparison or structured report"]
  OPS --> VERIFY["Validate evidence and compute supported arithmetic"]
  VERIFY --> ANSWER["Return cited response and tool results"]
```

LangGraph uses a finite acyclic graph with a recursion limit. Tool inputs use typed schemas, each lookup receives the same principal, and model output cannot call tools or change the workflow. The app combines the actual maintenance register with document citations for last-service questions and flags divergent dates when detected. Administrative equipment and maintenance writes are separate endpoints with explicit confirmation.

## Relational data

```mermaid
erDiagram
  WORKSPACE ||--o{ MEMBERSHIP : controls
  USER ||--o{ MEMBERSHIP : belongs
  WORKSPACE ||--o{ DOCUMENT : owns
  DOCUMENT ||--o{ PAGE : contains
  DOCUMENT ||--o{ CHUNK : indexes
  WORKSPACE ||--o{ EQUIPMENT : owns
  EQUIPMENT ||--o{ MAINTENANCE : records
  WORKSPACE ||--o{ CONVERSATION : scopes
  USER ||--o{ CONVERSATION : starts
  CONVERSATION ||--o{ MESSAGE : contains
  MESSAGE ||--o{ FEEDBACK : receives
  WORKSPACE ||--o{ AUDIT : records
```

PostgreSQL is the source of truth for workspace and document permissions. Qdrant stores embeddings and routing metadata. PDF bytes stay in object storage. Redis backs revocable sessions, short-lived MCP grants, fixed-window rate-limit buckets, the task broker and temporary trace links. Audit events record application actions without serializing source passages.

## Design decisions

| Decision | Operational effect |
| --- | --- |
| Allow-list active document generations from PostgreSQL | A vector from an old or inaccessible generation cannot become a citation. |
| Preserve parent pages | Page numbers map to the source file even when individual chunks overlap. |
| Select evidence with a bounded schema | Model responses cannot supply a citation ID, raw answer, URL, or write instruction. |
| Separate API, broker and worker | Requests can show progress while CPU-heavy extraction and indexing run independently. |
| Report all confidence and evaluation measures by strategy | Retrieval quality, citation quality and answer coverage can be inspected separately. |

Production deployment would need quotas, upload sandboxing, application and database monitoring, backup and recovery exercises, claim lifecycle integration and actual corpus validation. The bundled Compose environment targets a single-node local demonstration.
