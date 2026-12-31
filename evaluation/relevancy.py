"""Score paired answers with a reproducible multilingual similarity proxy."""

import argparse
import hashlib
import json
import statistics
from pathlib import Path

from app.embedding import REVISIONS, cfg, embed

from evaluation.benchmark import CITATION_SUFFIX
from evaluation.compare_modes import paired_rows, read_run


def cleaned(answer: str) -> str:
    return " ".join(CITATION_SUFFIX.sub("", line).strip() for line in answer.splitlines() if line.strip())


def measure(extractive: Path, generative: Path) -> dict:
    _, left = read_run(extractive, "extractive")
    _, right = read_run(generative, "generative")
    pairs = [
        (baseline, candidate)
        for baseline, candidate in paired_rows(left, right)
        if candidate["expected_status"] == "answered"
        and candidate.get("reference")
        and candidate["status"] == baseline["status"] == "answered"
    ]
    texts = list(
        dict.fromkeys(
            text
            for baseline, candidate in pairs
            for text in (
                candidate["question"],
                candidate["reference"],
                cleaned(baseline["answer"]),
                cleaned(candidate["answer"]),
            )
        )
    )
    vectors = dict(zip(texts, embed(texts), strict=True)) if texts else {}

    def similarity(first: str, second: str) -> float:
        return round(sum(a * b for a, b in zip(vectors[first], vectors[second], strict=True)), 6)

    results = []
    for baseline, candidate in pairs:
        output = {"id": candidate["id"], "strategy": candidate["strategy"]}
        for label, row in (("extractive", baseline), ("generative_request", candidate)):
            answer = cleaned(row["answer"])
            output[label] = {
                "served_answer_mode": row["answer_mode"],
                "question_answer_cosine": similarity(answer, row["question"]),
                "reference_answer_cosine": similarity(answer, row["reference"]),
            }
        results.append(output)
    averages = (
        {
            mode: {
                key: round(statistics.fmean(row[mode][key] for row in results), 6)
                for key in ("question_answer_cosine", "reference_answer_cosine")
            }
            for mode in ("extractive", "generative_request")
        }
        if results
        else {}
    )
    return {
        "method": "Cosine similarity with pinned multilingual embeddings. A relevancy proxy without an entailment threshold.",
        "embedding_model": cfg.embedding_model,
        "embedding_revision": cfg.embedding_revision or REVISIONS.get(cfg.embedding_model),
        "input_summary_sha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in (extractive, generative)
        },
        "paired_answerable_and_answered_cases": len(pairs),
        "unique_embedded_texts": len(texts),
        "mean": averages,
        "cases": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extractive", type=Path, required=True)
    parser.add_argument("--generative", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = measure(args.extractive, args.generative)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"cases": result["paired_answerable_and_answered_cases"], "mean": result["mean"]}))


if __name__ == "__main__":
    main()
