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
  S --> B["Qdrant sparse vectors with indexed filters"]
  S --> D["Qdrant filtered by workspace and generation"]
  B --> R["Reciprocal rank fusion"]
  D --> R
  R --> C["Optional multilingual cross-encoder"]
  C --> P["Parent page lookup and citation validation"]
  P --> A["Answer, evidence warning, or refusal"]
```

Qdrant stores named dense and sparse vectors and keyword indexes for workspace, document ID, index generation, visibility and equipment metadata. The `bm25` API strategy retains its original name and uses a BM25-style term-frequency and length normalization. Corpus-wide inverse document frequency is omitted to avoid scores that depend on other workspaces. The migration reuses existing dense vectors and fills missing vectors in batches. PostgreSQL supplies authorized active generations on each request. Qdrant receives tenant and generation filters before scoring, and PostgreSQL resolves only the bounded returned candidates under row-level policies. The 15-second ranking cache includes the workspace, access category and authorized generations. Candidates collapse to physical page locations before answer construction. [Ingestion and chunking](ingestion.md)

Extractive mode quotes selected evidence. Generative mode supplies the selected excerpts to Ollama or an HTTPS OpenAI-compatible endpoint for synthesis. The validator checks evidence coverage, numeric quantities, equipment identifiers, operating qualifiers and incompatibilities before publication. The server assigns citation numbers and rechecks session and document authority before provider use and again before committing the answer. Arithmetic uses validated decimal operands. Conflict detection reports comparable disagreements across current sources. The browser receives NDJSON after answer validation and can open the citation's physical page through an independently authorized endpoint.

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
