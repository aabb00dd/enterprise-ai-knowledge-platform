"""Measure concurrent live search and verify every result stays in its workspace."""

import argparse
import json
import statistics
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:3000")
    parser.add_argument("--strategy", default="bm25", choices=("bm25", "dense", "hybrid"))
    parser.add_argument("--requests", default=48, type=int)
    parser.add_argument("--concurrency", default=4, type=int)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.concurrency <= 24 or not max(2, args.concurrency) <= args.requests <= 1000:
        parser.error("Choose 1–24 clients and up to 1000 requests")
    queries = (
        "equipment maintenance inspection interval",
        "underhåll och servicejournal",
        "filter replacement",
    )
    with (
        httpx.Client(base_url=args.url, timeout=60) as forge,
        httpx.Client(base_url=args.url, timeout=60) as harbor,
    ):
        clients = (forge, harbor)
        allowed: list[set[str]] = []
        for workspace, client in zip(("forge", "harbor"), clients, strict=True):
            client.post(
                "/api/auth/demo", json={"role": "employee", "workspace": workspace}
            ).raise_for_status()
            docs = client.get("/api/documents")
            docs.raise_for_status()
            allowed.append({doc["id"] for doc in docs.json()})
        if any(not ids for ids in allowed) or allowed[0] & allowed[1]:
            raise RuntimeError("Seed separate demo workspaces before running the load test")

        def search(index):
            workspace = index % len(clients)
            started = perf_counter()
            response = clients[workspace].post(
                "/api/search", json={"query": queries[index % len(queries)], "strategy": args.strategy}
            )
            elapsed = (perf_counter() - started) * 1000
            response.raise_for_status()
            hits = response.json()["hits"]
            ids = {hit["document_id"] for hit in hits}
            if ids - allowed[workspace]:
                raise RuntimeError("A result escaped its authorized document scope")
            return elapsed, bool(hits)

        for index in range(len(clients) * len(queries)):
            search(index)
        started = perf_counter()
        with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
            results = list(executor.map(search, range(args.requests)))
        duration = perf_counter() - started
    latencies = sorted(timing for timing, _ in results)
    report = {
        "strategy": args.strategy,
        "requests": args.requests,
        "concurrency": args.concurrency,
        "workspaces": 2,
        "scoped_results": args.requests,
        "nonempty_results": sum(found for _, found in results),
        "requests_per_second": round(args.requests / duration, 3),
        "mean_ms": round(statistics.fmean(latencies), 3),
        "p95_ms": round(statistics.quantiles(latencies, n=20, method="inclusive")[-1], 3),
    }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
