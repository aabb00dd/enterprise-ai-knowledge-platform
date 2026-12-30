# Retrieval and answer evaluation

## Coursework baseline

The project builds on the retrieval and evaluation design of the BTH DV2658 Hybrid RAG assistant by Abdalrahman Mohammed and Casper Aborres. The coursework ranked PyMuPDF page chunks with BM25 and BGE embeddings in FAISS, fused the two rankings, and evaluated retrieval separately from generation and citations. Its benchmark used 40 questions, including 36 answerable and four unanswerable. The coursework README reports fact Recall@5 of 93.8% for BM25 and 90.0% for dense retrieval. The archived answerable-case CSV independently reproduces hybrid fact Recall@5 of **97.41%** overall and **94.44%** for the six cross-lecture questions, Hit@5 of **100%**, and citation accuracy of **77.78%**. The report's figure for correct abstention, 3 of 4, requires the original unanswered cases or caches to replay. The lecture corpus, recorded generation inputs and judge and rater files were unavailable here. [Original coursework and archived results](https://github.com/aabb00dd/BTH-Engineering-Coursework/tree/f998735e5a53d10a903cf1e5637bc769e56f6fa8/Python/generative-ai/hybrid-rag)

The enterprise benchmark changes the corpus, language profiles, rank labels and serving path. Its scores cannot be read as improvements or regressions against the coursework numbers. The fixture and benchmark implementation is original and uses no course material.

## Study design

The experiment uses 45 searchable, synthetic industrial PDFs and ten synthetic equipment records. Current manuals, archived revisions, private audit memos and deliberately contradictory policy passages are included. Each question defines a role, status, reference answer, canonical PDF title and version with physical page number, and phrase checks where applicable. Permission cases label forbidden pages and the synthetic reference text that would indicate disclosure. [Corpus](../evaluation/fixtures/corpus.json) · [Development questions](../evaluation/data/dev.jsonl) · [Held-out questions](../evaluation/data/heldout.jsonl)

| Category | Development | Held-out | Total |
| --- | ---: | ---: | ---: |
| Direct factual | 28 | 12 | 40 |
| Multi-document | 21 | 9 | 30 |
| Numerical | 14 | 6 | 20 |
| Insufficient information | 19 | 6 | 25 |
| Swedish | 19 | 6 | 25 |
| Conflicting or outdated documentation | 9 | 6 | 15 |
| Access permissions | 9 | 6 | 15 |
| **Total** | **119** | **51** | **170** |

The held-out split uses M-246, M-309 and M-347. None of these assets appear in development questions. The system indexes all ten assets so rankings include distractors from across the fleet. Use development questions only for tuning. Use held-out scores to measure the selected system and disclose any changes based on held-out results.

The same query set runs against BM25, dense retrieval, hybrid rank fusion, hybrid reranking, hybrid query rewriting and the agent strategy. Calls go through the running web API as an administrator or employee. The runner sends the question without the expected equipment, answer or sources to reproduce the ordinary retrieval path. Each answer runs in a fresh conversation. The runner warms each strategy on a development query and rotates strategy order between cases. Requests can benefit from the application's normal query-vector cache.

## Reproduction

Start the local app with demo sign-in enabled and set `REQUESTS_PER_MINUTE=2000` on a disposable evaluation instance. Use its actual base URL. Seed all ten assets for comparable results. Model downloads and indexing can make the first run slower.

```sh
uv run --locked python -m evaluation.seed --url http://localhost:3000
uv run --locked python -m unittest discover -s evaluation/tests -v
uv run --locked python -m evaluation.benchmark --url http://localhost:3000 --split heldout --chat \
  --output .local/reproduced-legacy.json
uv run --locked python -m evaluation.plot
```

The seed command needs PyMuPDF and HTTPX, which the backend environment provides. Install Matplotlib in that environment to render the chart. The benchmark writes a JSON summary and per-case JSONL, including the answer, source page labels, and evidence excerpts. Running with `--strategy` or `--sample` selects a diagnostic subset. The CLI requires a distinct output path and protects the published baseline.

## Frozen stress suite

The stress suite adds 24 independently authored synthetic questions and 24 PDFs. Its eight development questions and 16 held-out questions use disjoint equipment families. Similar equipment identifiers, overlapping terms on irrelevant pages, competing document revisions, conflicting current evidence, and nearby part numbers make page-level ranking harder. Access cases include paired role checks on an identical question. Adversarial cases check whether synthetic instructions from a prompt or document escape into the answer. The suite also covers ambiguous questions, calculations, multi-document work, and original Swedish queries. [Corpus](../evaluation/fixtures/stress-corpus.json) · [Frozen fixture manifest](../evaluation/data/stress-manifest.json)

Use the isolated Harbor demo workspace for this suite and leave the Forge workspace for the legacy corpus. The stress manifest is checked before seeding and benchmarking. Authoring preceded the measured run, and the evaluation builder retained the stress questions and judgments separately from implementation work. The questions become visible with the published experiment for reproducibility. Future tuning requires a new held-out split.

```sh
uv run --locked python -m evaluation.seed --suite stress
uv run --locked python -m evaluation.benchmark --suite stress --split heldout --chat \
  --answer-mode extractive --output .local/stress-extractive.json
uv run --locked python -m evaluation.benchmark --suite stress --split heldout --chat \
  --answer-mode generative --expect-generation ollama --output .local/stress-generative.json
uv run --locked python -m evaluation.compare_modes \
  --extractive .local/stress-extractive.json --generative .local/stress-generative.json \
  --output .local/stress-paired.json --chart .local/stress-paired.png
```

Set `GENERATION_MODE=ollama` and enable demo sign-in on the local evaluation instance for the generative run. The same application instance can serve both requests. For a smaller predeclared comparison, add `--sample 8 --stratify` to both runs. That selection takes one case per category before selecting additional examples. Compare the same cases across modes and keep a sampled comparison labeled as such. Cache-hit counts, served modes, and generation outcomes are recorded alongside prompt and output token counts. A generative request that falls back to extraction or gets an insufficient-evidence response is visible in the outcomes.

### Metric definitions

- **Recall@K, precision@K, MRR@K and NDCG@K** use the first K ranked pages with duplicate page IDs collapsed and binary relevance against annotated sources. The precision denominator is K. Cases without authorized gold evidence are excluded from these four averages.
- **Citation accuracy and recall** compare emitted citations against gold page/version labels. An expected citation left out of the answer lowers recall. A missing citation list gets zero accuracy when the case has expected sources.
- **Verbatim citation support** compares each explicitly cited extractive statement with the text returned for the indicated citation. Computed result lines have their own check. This measures exact excerpt support for the evaluated statements. RAGAS supplies a separate semantic faithfulness assessment when the judge runs.
- **Answer correctness** requires the expected status and all annotated phrase groups, with any permitted spelling or format within a group accepted. Forbidden disclosure fails the case. This is a deterministic check on required facts, so it can miss unrelated errors and penalize some valid paraphrases.
- **Calculation accuracy** requires the calculator tool and the expected value in the leading result line. This distinguishes a computed value from one found elsewhere in the explanation.
- **Refusal accuracy** measures appropriate `insufficient` results on unanswerable or restricted cases. **Conflict accuracy** requires the conflict status, both values and both current source citations.
- **Permission enforcement** checks retrieved sources, citations and answer text for restricted evidence when acting as an employee. The administrator control cases require retrieval under the permitted role and an answered status. It complements authorization tests that check direct API access.
- **Mean and p95 latency** report server-side retrieval duration if the API provides it, search HTTP round-trip, and complete answer stream duration. For the agent, retrieval duration covers document search and HTTP round-trip includes tool execution. Measurement is sequential in one environment. Cold startup, embedding model downloads and ingestion are outside that duration.
- **Tokens and cost** come from the API when the selected generator supplies them. A missing metric is represented as `null`. Extractive mode incurs no model generation charge and has no model generation token counts.

### Semantic faithfulness with RAGAS

The optional adapter runs RAGAS Faithfulness against the excerpts cited in completed answer streams. A local Ollama judge uses separate compact structured prompts to decompose the answer and check each claim against its cited evidence. RAGAS calculates the supported-claim ratio. The adapter validates verdict coverage, applies independent request, case and run budgets, and checkpoints per-case status and available token usage. Exact repeated question, answer and context triples reuse their prior successful judgment. [RAGAS Faithfulness](https://docs.ragas.io/en/v0.3.9/concepts/metrics/available_metrics/faithfulness/) · [Ollama integration](https://docs.langchain.com/oss/python/integrations/chat/ollama)

```sh
ollama pull qwen2.5:3b
uv run --extra ragas python -m evaluation.ragas_judge \
  --cases .local/stress-generative-cases.jsonl --answer-mode generative \
  --model qwen2.5:3b --threads 2 --limit 2 --case-timeout 120 --max-time 900 \
  --output .local/stress-generative-ragas.json
```

The judge assesses cited-excerpt support. It may penalize correct answers derived from structured equipment tools or arithmetic that are absent from the cited passages. Model-based faithfulness results should be read alongside the deterministic checks.


## Measured held-out results

The live stack served 306 retrieval and answer pairs for 51 held-out questions, with each question run against all six strategies. The evaluation used extractive mode, current-document filtering, multilingual embeddings and a CPU cross-encoder.

| Strategy | Recall@5 | Precision@5 | MRR@5 | NDCG@5 | Answer correctness | Citation accuracy | Mean retrieval ms | Mean end-to-end ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 | 1.000 | 0.257 | 1.000 | 1.000 | 100.0% | 100.0% | 7.2 | 73.2 |
| Dense | 1.000 | 0.257 | 0.764 | 0.827 | 94.1% | 100.0% | 49.8 | 85.2 |
| Hybrid | 1.000 | 0.257 | 0.976 | 0.977 | 100.0% | 100.0% | 32.6 | 112.6 |
| Hybrid and reranking | 1.000 | 0.257 | 0.940 | 0.945 | 100.0% | 100.0% | 902.8 | 822.7 |
| Hybrid and query expansion | 1.000 | 0.257 | 0.976 | 0.979 | 100.0% | 100.0% | 26.9 | 74.1 |
| LangGraph-assisted | 1.000 | 0.257 | 0.964 | 0.962 | 100.0% | 100.0% | 840.1 | 869.8 |

Refusal, conflict and permission cases passed on all six paths. The verbatim support check passed for measured cited claims. This check compares quoted statements with their excerpts. It does not grade semantic faithfulness or unsupported claims outside those statements. Generation token counts and model cost are null because extractive mode calls no generator. RAGAS semantic faithfulness is not represented in this run.

BM25 returned the relevant page first more consistently on this narrow fixture corpus. Dense retrieval found all gold pages within five results, but three answers missed required checks. Exact equipment codes and compact repeated vocabulary help lexical ranking. The cross-encoder and agent added CPU latency without improving correctness here. The agent additionally queried structured equipment and maintenance data. Mean search times and mean answer-stream times are separate measurements.

[Machine-readable summary](../evaluation/results/benchmark.json) · [Per-case outputs](../evaluation/results/benchmark-cases.jsonl)

![Held-out retrieval quality and latency chart](../evaluation/results/retrieval-comparison.png)

## Limitations

The corpus is small and uses repeated document structures. The source set favors concise, searchable PDFs over noisy scans, tables and real operational terminology. Equivalent translations may be penalized when they differ from the preferred annotated page. Held-out equipment families have distinct records, but they share document styles and question templates with development assets. A sample of held-out fixtures was visible during integration design. The held-out run happened after the implementation was frozen, and its measured results were not used for tuning. An entirely sealed question set would give stronger evidence. The benchmark estimates behavior under this fixture design. An independent industrial test set and human review remain necessary for generalization claims.
