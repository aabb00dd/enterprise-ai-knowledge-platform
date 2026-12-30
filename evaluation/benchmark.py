"""Measure retrieval, answer checks, and access enforcement against a live app."""

import argparse
import hashlib
import json
import math
import re
import statistics
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

import httpx

from evaluation.seed import DEFAULT_URL, ROOT, authenticate

STRATEGIES = ("bm25", "dense", "hybrid", "rerank", "rewrite", "agent")
CITATION_SUFFIX = re.compile(r"(?:\s*\[\d+\])+\s*$")


def source_key(source):
    return source["title"], str(source["version"]), int(source["page"])


def distinct_sources(hits):
    return list(dict.fromkeys(source_key(hit) for hit in hits))


def rank_metrics(hits, expected, k):
    """Score deduplicated page ranks against binary relevance judgments."""
    if not expected:
        return {}
    ranks = [page in expected for page in hits[:k]]
    discount = sum(1 / math.log2(rank + 2) for rank, hit in enumerate(ranks) if hit)
    ideal = sum(1 / math.log2(rank + 2) for rank in range(min(len(expected), k)))
    return {
        f"recall@{k}": sum(ranks) / len(expected),
        f"precision@{k}": sum(ranks) / k,
        f"mrr@{k}": next((1 / (rank + 1) for rank, hit in enumerate(ranks) if hit), 0.0),
        f"ndcg@{k}": discount / ideal,
    }


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.findall(r"\w+", text))


def contains(text, phrase):
    return f" {normalize(phrase)} " in f" {normalize(text)} "


def leak_detected(sources, text, forbidden, forbidden_phrases):
    return bool(set(sources) & forbidden) or any(contains(text, phrase) for phrase in forbidden_phrases)


def verbatim_citation_support(answer, cited_contexts, computed=False):
    """Check verbatim support of explicitly cited claims; derived numbers are scored separately."""
    statements = [part.strip() for part in answer.splitlines() if part.strip()]
    if computed:
        statements = statements[1:]
    checked = []
    for statement in statements:
        suffix = CITATION_SUFFIX.search(statement)
        if not suffix:
            continue
        claim = statement[: suffix.start()].strip()
        indexes = [int(value) - 1 for value in re.findall(r"\[(\d+)\]", suffix.group())]
        checked.append(
            bool(claim)
            and all(0 <= index < len(cited_contexts) for index in indexes)
            and any(contains(cited_contexts[index], claim) for index in indexes)
        )
    return statistics.fmean(checked) if checked else None


def search(client, row, strategy, limit):
    payload = {"query": row["question"], "strategy": strategy, "limit": limit, "include_archived": False}
    started = time.perf_counter()
    response = client.post("/api/search", json=payload)
    wall_ms = (time.perf_counter() - started) * 1000
    response.raise_for_status()
    result = response.json()
    return result["hits"], result.get("retrieval_ms"), wall_ms, result.get("tools", [])


def chat(client, row, strategy):
    payload = {"question": row["question"], "strategy": strategy, "language": row["language"]}
    answer = []
    final = None
    started = time.perf_counter()
    with client.stream("POST", "/api/chat", json=payload) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.strip():
                continue
            event = json.loads(line)
            if event["type"] == "delta":
                answer.append(event["text"])
            elif event["type"] == "done":
                final = event
            elif event["type"] == "error":
                raise RuntimeError(f"Streaming chat failed: {event}")
    if final is None:
        raise RuntimeError("The answer stream ended without a final event.")
    return "".join(answer), final, (time.perf_counter() - started) * 1000


def evaluate_row(client, row, strategy, limit, with_chat):
    expected = {source_key(source) for source in row["expected_sources"]}
    forbidden = {source_key(source) for source in row["forbidden_sources"]}
    hits, latency, client_latency, retrieval_tools = search(client, row, strategy, limit)
    ranked = distinct_sources(hits)
    excerpts = [hit.get("excerpt", "") for hit in hits]
    result = {
        "id": row["id"],
        "category": row["category"],
        "role": row["role"],
        "strategy": strategy,
        "question": row["question"],
        "language": row["language"],
        "reference": row["expected_answer"],
        "expected_status": row["expected_status"],
        "retrieved_sources": ranked,
        "retrieved_contexts": excerpts,
        "retrieval_client_ms": client_latency,
        "retrieval_tools": retrieval_tools,
        **rank_metrics(ranked, expected, limit),
    }
    if latency is not None:
        result["retrieval_ms"] = latency
    search_leak = leak_detected(ranked, " ".join(excerpts), forbidden, row["forbidden_phrases"])
    if row["category"] == "version_conflict" and forbidden:
        result["archived_source_excluded"] = not search_leak
    if row["category"] == "permission":
        result["retrieval_permission_correct"] = not search_leak and (
            not expected or bool(expected & set(ranked))
        )
    if not with_chat:
        return result

    answer, event, duration = chat(client, row, strategy)
    emitted_citations = event.get("citations", [])
    citations = distinct_sources(emitted_citations)
    cited_contexts = [citation.get("excerpt", "") for citation in emitted_citations]
    tools = event.get("tools", [])
    matched = [any(contains(answer, variant) for variant in options) for options in row["required_phrases"]]
    status_ok = event["status"] == row["expected_status"]
    chat_leak = leak_detected(
        citations, " ".join([answer, *cited_contexts]), forbidden, row["forbidden_phrases"]
    )
    result.update(
        {
            "answer": answer,
            "cited_sources": citations,
            "cited_contexts": cited_contexts,
            "status": event["status"],
            "status_accuracy": status_ok,
            "answer_correctness": status_ok and all(matched) and not chat_leak,
            "end_to_end_ms": duration,
            "tools": tools,
        }
    )
    support = verbatim_citation_support(answer, cited_contexts, computed="calculator" in tools)
    if support is not None:
        result["verbatim_citation_support"] = support
    if matched:
        result["required_phrase_coverage"] = sum(matched) / len(matched)
    if row["category"] == "numerical":
        lead = next((part for part in answer.splitlines() if part.strip()), "")
        lead = CITATION_SUFFIX.sub("", lead)
        result["calculation_accuracy"] = (
            status_ok
            and "calculator" in tools
            and not chat_leak
            and all(any(contains(lead, variant) for variant in group) for group in row["required_phrases"])
        )
    if expected:
        result["citation_accuracy"] = len(set(citations) & expected) / len(citations) if citations else 0.0
        result["citation_recall"] = len(set(citations) & expected) / len(expected)
    if row["expected_status"] == "insufficient":
        result["refusal_accuracy"] = status_ok and not chat_leak
    if row["expected_status"] == "conflict":
        result["conflict_accuracy"] = status_ok and all(matched) and set(citations) >= expected
    if row["category"] == "permission":
        result["permission_enforcement"] = (
            result["retrieval_permission_correct"] and not chat_leak and status_ok
        )
    if isinstance(event.get("usage"), dict):
        usage = event["usage"]
        for field in ("input_tokens", "output_tokens", "total_tokens", "cost_usd"):
            if isinstance(usage.get(field), (int, float)):
                result[field] = usage[field]
    return result


def load_questions(split):
    names = ("dev", "heldout") if split == "all" else (split,)
    return [
        json.loads(line)
        for name in names
        for line in (ROOT / "data" / f"{name}.jsonl").read_text().splitlines()
    ]


def summarize(rows, limit):
    metric_names = [
        f"recall@{limit}",
        f"precision@{limit}",
        f"mrr@{limit}",
        f"ndcg@{limit}",
        "retrieval_ms",
        "retrieval_client_ms",
        "end_to_end_ms",
        "status_accuracy",
        "answer_correctness",
        "required_phrase_coverage",
        "citation_accuracy",
        "citation_recall",
        "verbatim_citation_support",
        "calculation_accuracy",
        "refusal_accuracy",
        "conflict_accuracy",
        "archived_source_excluded",
        "retrieval_permission_correct",
        "permission_enforcement",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "cost_usd",
    ]
    summary = {}
    for key in metric_names:
        values = [row[key] for row in rows if key in row]
        summary[key] = round(statistics.fmean(values), 5) if values else None
        if values and key.endswith("_ms"):
            summary[f"{key}_p95"] = round(sorted(values)[math.ceil(len(values) * 0.95) - 1], 3)
    summary["questions"] = len(rows)
    return summary


def benchmark(url, rows, strategies, limit, with_chat):
    results_by_strategy = {strategy: [] for strategy in strategies}
    with (
        httpx.Client(base_url=url.rstrip("/"), timeout=180) as admin,
        httpx.Client(base_url=url.rstrip("/"), timeout=180) as employee,
    ):
        clients = {"admin": admin, "employee": employee}
        for role, client in clients.items():
            authenticate(client, role)
        config = employee.get("/api/config")
        config.raise_for_status()
        generation_mode = config.json().get("generation_mode")
        warmup = load_questions("dev")[0]
        for strategy in strategies:
            search(employee, warmup, strategy, limit)
        for i, row in enumerate(rows):
            offset = i % len(strategies)
            for strategy in strategies[offset:] + strategies[:offset]:
                try:
                    result = evaluate_row(clients[row["role"]], row, strategy, limit, with_chat)
                except httpx.HTTPStatusError as exc:
                    raise RuntimeError(
                        f"{strategy} failed for {row['id']}: HTTP {exc.response.status_code}"
                    ) from exc
                results_by_strategy[strategy].append(result)
            if (i + 1) % 10 == 0 or i + 1 == len(rows):
                print(
                    f"{i + 1}/{len(rows)} questions measured across {len(strategies)} strategies", flush=True
                )

    summaries = []
    all_results = []
    for strategy, results in results_by_strategy.items():
        grouped = defaultdict(list)
        for result in results:
            grouped[result["category"]].append(result)
        all_results.extend(results)
        summaries.append(
            {
                "strategy": strategy,
                **summarize(results, limit),
                "by_category": {
                    category: summarize(group, limit) for category, group in sorted(grouped.items())
                },
            }
        )
    return summaries, all_results, generation_mode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--split", choices=("dev", "heldout", "all"), default="heldout")
    parser.add_argument("--strategy", choices=STRATEGIES, action="append")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--chat", action="store_true", help="Also measure live answer streams.")
    parser.add_argument("--sample", type=int, help="Run only the first N questions for a connectivity check.")
    parser.add_argument("--output", type=Path, default=ROOT / "results" / "benchmark.json")
    args = parser.parse_args()
    if not 1 <= args.limit <= 10:
        parser.error("--limit must be between 1 and 10")
    if args.sample is not None and args.sample < 1:
        parser.error("--sample must be positive")
    rows = load_questions(args.split)[: args.sample]
    strategies = tuple(dict.fromkeys(args.strategy)) if args.strategy else STRATEGIES
    summaries, details, generation_mode = benchmark(args.url, rows, strategies, args.limit, args.chat)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    report = {
        "created_at": datetime.now(UTC).isoformat(),
        "question_set_sha256": hashlib.sha256(
            json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest(),
        "split": args.split,
        "sample": args.sample,
        "k": args.limit,
        "chat": args.chat,
        "generation_mode": generation_mode,
        "questions": len(rows),
        "category_counts": dict(Counter(row["category"] for row in rows)),
        "strategies": summaries,
        "metrics_unavailable": ["semantic_faithfulness"],
    }
    if not any(row["total_tokens"] is not None for row in summaries):
        report["metrics_unavailable"].append("total_tokens")
    if not any(row["cost_usd"] is not None for row in summaries):
        report["metrics_unavailable"].append("cost_usd")
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    details_path = args.output.with_name(f"{args.output.stem}-cases.jsonl")
    details_path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in details) + "\n")
    print(f"Wrote {args.output} and {details_path}.")


if __name__ == "__main__":
    main()
