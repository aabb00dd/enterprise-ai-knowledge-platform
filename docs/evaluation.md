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

## Stress suite and answer modes

The 170-question suite and its 51-question held-out baseline remain unchanged. The separate stress suite adds 24 questions across 24 PDFs and nine equipment families. Eight questions are for development and 16 are held out. The published manifest freezes corpus and question digests. Development and held-out equipment families are disjoint. The labels are available for reproduction, so this is a frozen public test split. A future blind release should have a third party retain its labels.

The stress cases include competing equipment codes, similar documents, ambiguous wording, Swedish questions, multi-document and numerical reasoning, outdated and conflicting manuals, unauthorized access and injected document instructions. No retrieval or prompt tuning used the held-out results below.

```sh
uv run --no-sync python -m evaluation.seed --suite stress
uv run --no-sync python -m evaluation.benchmark --suite stress --split heldout --chat \
  --answer-mode extractive --output evaluation/results/stress-extractive.json
uv run --no-sync python -m evaluation.benchmark --suite stress --split heldout --chat \
  --answer-mode generative --expect-generation ollama --sample 8 --stratify \
  --checkpoint .local/stress-generative-checkpoint.json \
  --output evaluation/results/stress-generative-sample.json
uv run --no-sync python -m evaluation.compare_modes \
  --extractive evaluation/results/stress-extractive.json \
  --generative evaluation/results/stress-generative-sample.json \
  --output evaluation/results/stress-answer-modes.json
```

| Strategy | Recall@5 | MRR@5 | NDCG@5 | Answer correctness | Citation accuracy | Refusal accuracy | Answer P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qdrant sparse (`bm25`) | 100% | 1.00 | 0.985 | 50.0% | 60% | 50% | 638 ms |
| Dense | 100% | 0.90 | 0.928 | 50.0% | 60% | 50% | 1,165 ms |
| Hybrid | 100% | 0.95 | 0.969 | 50.0% | 60% | 50% | 1,132 ms |
| Rerank | 95% | 1.00 | 0.961 | 56.3% | 60% | 66.7% | 10,319 ms |
| Rewrite | 100% | 0.95 | 0.969 | 50.0% | 60% | 50% | 1,769 ms |
| Agent | 95% | 1.00 | 0.961 | 56.3% | 60% | 66.7% | 10,237 ms |

These are 96 live extractive runs across 16 questions. All strategies passed the sampled permission and injection checks. Citation accuracy compares cited pages with labeled relevant pages, and the published answer checks use fixture-specific required phrases. The high recall and lower answer scores show where better passage selection and refusals matter. This synthetic stress suite does not establish accuracy on unseen equipment or malicious inputs. [Extractive aggregates](../evaluation/results/stress-extractive.json) · [Per-case evidence](../evaluation/results/stress-extractive-cases.jsonl)

The eight-question matched subset produced 48 explicit generation requests. Twelve returned genuine Ollama synthesis, 26 used the deterministic path, and ten used the extractive answer after validation rejected synthesis. Each strategy generated two of eight answers. Paired correctness was 37.5% for sparse, dense, hybrid and rewrite, and 50% for rerank and agent in both requested modes. Paired citation accuracy was 40% for every strategy. Generation-request P95 ranged from 2.1 to 35.8 seconds and varies with cross-strategy cache reuse. The five recorded provider calls used 491 tokens in total, including two rejected outputs. Cached outputs and deterministic paths incur no new model request. Local provider charges for the recorded calls were $0. Electricity and machine cost were outside the measurement. [Paired metrics](../evaluation/results/stress-answer-modes.json) · [Generative aggregates](../evaluation/results/stress-generative-sample.json)

![Measured correctness, P95 latency, and model usage in the paired stress run](screenshots/stress-answer-modes.png)

The local Qwen2.5 0.5B judge returned **0.50 RAGAS Faithfulness in both modes** on one matched question. The generated sample took 137.6 seconds and 266 judge tokens. The extractive sample took 204.7 seconds and 291 judge tokens. In a manual spot check both answers named the holding area in the cited passage. The limited judge result is a single-pair observation. The first legacy case reached its deadline. The two remaining unique generated answer and context pairs were attempted, and the same judge returned invalid structured verdicts for both. Those cases have no scores. Broad semantic faithfulness and answer relevancy still need a larger calibrated judge sample. [Generative judge result](../evaluation/results/ragas-generative-sample.json) · [Extractive judge result](../evaluation/results/ragas-extractive-sample.json) · [Selected answer and evidence](../evaluation/results/ragas-generative-input.jsonl) · [Timed-out attempt](evidence/ragas-initial-timeout.json) · [Additional judge attempts](../evaluation/results/ragas-additional-generated.json)


On the 12 matched executions in which both modes answered an answerable question, mean question-to-answer cosine similarity was 0.607 for extractive and 0.374 for generation requests. Mean reference-to-answer cosine was 0.555 and 0.696 respectively. This small-sample relevancy proxy uses the pinned multilingual retriever embeddings. It may reward repeated question wording and does not establish semantic entailment. [Similarity method and measured cases](../evaluation/results/stress-relevancy.json)

```sh
PYTHONPATH=backend uv run --no-sync python -m evaluation.relevancy \
  --extractive evaluation/results/stress-extractive.json \
  --generative evaluation/results/stress-generative-sample.json \
  --output evaluation/results/stress-relevancy.json
```

A two-source development smoke was reviewed separately from the held-out benchmark. It cited the correct supplier part and interval but lost one operating qualifier. The added qualifier check rejects the missing-condition response. The unmodified 12 generated stress outputs all passed validator replay. The recorded benchmark scores are preserved. [Development answer](evidence/ollama-multisource-smoke.json) · [Qualifier checks](evidence/operating-condition-guard.json)

### Public industrial manual excerpts

The supplemental suite runs in a separate workspace and uses checksum-pinned US government material. The downloader strips links and annotations when copying selected pages. The OSHA inspection page is rasterized before upload so the worker must use OCR. Text, tables and citations retain the page number within the uploaded excerpt. The original source pages are listed below. The NIOSH publication states that it is in the public domain. The OSHA booklet is a US Department of Labor publication authored by the federal agency. Reproduction here is limited to excerpts fetched from the publishers. [OSHA 3120](https://www.osha.gov/sites/default/files/publications/osha3120.pdf) · [NIOSH 2009–113](https://www.cdc.gov/niosh/docs/2009-113/pdfs/2009-113.pdf)

| Excerpt | Source PDF pages |
| --- | --- |
| OSHA energy control procedures | 13–14 |
| OSHA inspection requirements scan | 12 |
| NIOSH student manual tables | 15, 28 |

```sh
uv run --no-sync python -m evaluation.public_manuals
uv run --no-sync python -m evaluation.benchmark --suite manuals --split heldout --chat \
  --answer-mode extractive --output evaluation/results/manuals-extractive.json
```

The supplemental run executed **30 extractive answers** across five held-out questions and six strategies. Every strategy reached 100% Recall@5, 20% fixture correctness and 25% citation accuracy. The answer path frequently failed to use the retrieved manual evidence, especially across documents and for paraphrased or Swedish formulations. The small public corpus is a reproducible quality check. [Public manual aggregates](../evaluation/results/manuals-extractive.json) · [Per-case evidence](../evaluation/results/manuals-extractive-cases.jsonl)

## Manual answer quality follow-up

The new [manuals-quality manifest](../evaluation/data/manuals-quality-manifest.json) froze five development questions and 12 held-out questions before passage-selection changes. The labeled pages are disjoint between splits. Both revisions queried the same seven pinned public manual excerpts and used the same `hybrid` route and Qwen2.5 0.5B model. Earlier held-out results were excluded from development. The archived 20% public-manual result remains in its original section.

| Measure on the fresh holdout | Before | After |
| --- | ---: | ---: |
| Extractive correctness | 5/12 | 5/12 |
| Generative-request correctness, including fallback | 4/12 | 5/12 |
| Validated genuine generation | 2/12 | 1/12 |
| Hybrid Recall@5 | 100% | 100% |
| Citation accuracy | 40% | 40% |
| Refusal accuracy on two negative cases | 100% | 100% |
| Generative request P95 | 44.6 s | 90.2 s |

The first candidate improved the development scores from 3/5 to 5/5. Its conciser answers improved the judged fixture result for generation requests, while the actual generation acceptance rate and latency regressed with this small CPU model. A separate [five-case historical replay](../evaluation/results/manuals-quality-historical-replay.json) reused the exact saved hybrid page ranks and raised extractive correctness from 1/5 to 2/5. This is a fixed-retrieval diagnostic on the older split. [Fresh extractive results](../evaluation/results/manuals-quality-final-extractive.json) · [Fresh generation results](../evaluation/results/manuals-quality-final-generative.json)

```sh
uv run --no-sync python -m evaluation.public_manuals --quality
uv run --no-sync python -m evaluation.benchmark --suite manuals-quality --strategy hybrid \
  --split heldout --chat --answer-mode extractive --output .local/manuals-quality-extractive.json
uv run --no-sync python -m evaluation.benchmark --suite manuals-quality --strategy hybrid \
  --split heldout --chat --answer-mode generative --expect-generation ollama \
  --checkpoint .local/manuals-quality-generation-checkpoint.json --output .local/manuals-quality-generation.json
PYTHONPATH=backend uv run --no-sync python -m evaluation.replay_public_manuals \
  --output .local/manuals-quality-historical-replay.json
```

### RAGAS rubric results

RAGAS 0.3.9 ran three explicitly defined rubrics on 12 answer executions from the six held-out questions both modes answered. Seven distinct responses passed a literal citation-span check and five repetitions reused its result. Both requested modes scored 1.000 on that evidence measure and 0.500 on labeled correctness. Mean multilingual question-to-answer cosine was 0.595 for extractive mode and 0.557 for generation requests. The latter includes extractive fallbacks. These measures establish citation support and lexical fixture correctness on the paired subset. They do not measure unrestricted semantic entailment or general relevance.

The initial all-LLM rubric did not calibrate reliably. The larger local judge timed out on one calibration example and gave partial correctness to a contradicted answer on the other. The reported run uses reproducible label and embedding rubrics. Its faithfulness rubric has an optional structured local entailment path for nonverbatim answers. No entailment judge was needed for the evaluated subset. Keep these scores separate from the earlier standard RAGAS Faithfulness estimate. [Rubric results](../evaluation/results/manuals-quality-ragas.json) · [Local judge calibration](evidence/ragas-judge-calibration.json)

```sh
PYTHONPATH=backend uv run --no-sync python -m evaluation.relevancy \
  --extractive evaluation/results/manuals-quality-final-extractive.json \
  --generative evaluation/results/manuals-quality-final-generative.json \
  --output .local/manuals-quality-relevancy.json
uv run --extra ragas python -m evaluation.ragas_rubric \
  --cases evaluation/results/manuals-quality-final-extractive-cases.jsonl \
  --cases evaluation/results/manuals-quality-final-generative-cases.jsonl \
  --relevancy .local/manuals-quality-relevancy.json \
  --output .local/manuals-quality-ragas.json
```

### Local model coverage probe

A separate six-question holdout compared Qwen2.5 0.5B and 1.5B at the same timeout and context budget. Both runs retrieved the labeled pages within five results. The evidence gate declined all five answerable paraphrases and appropriately declined the unsupported question. Neither run sent a provider request, so this probe identifies an answer-selection bottleneck. It yields no performance comparison between model weights. [Probe manifest](../evaluation/data/manuals-model-manifest.json) · [0.5B run](../evaluation/results/manuals-model-0.5b.json) · [1.5B run](../evaluation/results/manuals-model-1.5b.json)
