"""Score recorded answer streams with RAGAS Faithfulness and a configured judge."""

import argparse
import json
import math
import os
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=ROOT / "results" / "benchmark-cases.jsonl")
    parser.add_argument("--output", type=Path, default=ROOT / "results" / "ragas.json")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen2.5:3b")
    parser.add_argument("--limit", type=int, help="Use the first N eligible cases per strategy.")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")

    os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")
    from langchain_ollama import ChatOllama
    from ragas import EvaluationDataset, evaluate
    from ragas.dataset_schema import SingleTurnSample
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import Faithfulness
    from ragas.run_config import RunConfig

    groups = defaultdict(list)
    for line in args.cases.read_text().splitlines():
        row = json.loads(line)
        if row.get("status") == "answered" and row.get("answer") and any(row.get("cited_contexts", [])):
            groups[row["strategy"]].append(row)
    if not groups:
        parser.error("The case file needs completed chat streams with cited evidence excerpts.")

    judge = LangchainLLMWrapper(ChatOllama(model=args.model, base_url=args.base_url, temperature=0))
    summary = {"metric": "RAGAS faithfulness on cited excerpts", "model": args.model, "strategies": []}
    for strategy, cases in groups.items():
        eligible = cases[: args.limit]
        samples = [
            SingleTurnSample(
                user_input=case["question"],
                response=case["answer"],
                retrieved_contexts=[part for part in case["cited_contexts"] if part],
            )
            for case in eligible
        ]
        scores = evaluate(
            dataset=EvaluationDataset(samples=samples),
            metrics=[Faithfulness()],
            llm=judge,
            run_config=RunConfig(max_workers=1, timeout=180, max_retries=2),
            raise_exceptions=False,
        ).scores
        verified = [score["faithfulness"] for score in scores if math.isfinite(score["faithfulness"])]
        summary["strategies"].append(
            {
                "strategy": strategy,
                "attempted": len(eligible),
                "scored": len(verified),
                "mean_faithfulness": statistics.fmean(verified) if verified else None,
                "by_case": [
                    {
                        "id": case["id"],
                        "score": score["faithfulness"] if math.isfinite(score["faithfulness"]) else None,
                    }
                    for case, score in zip(eligible, scores, strict=True)
                ],
            }
        )
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    print(f"Wrote {args.output}.")
    if not any(row["scored"] for row in summary["strategies"]):
        raise SystemExit("The judge did not return valid scores. Check model availability and judge logs.")


if __name__ == "__main__":
    main()
