"""Replay saved public-manual retrieval against the current extractive answer stage."""

import argparse
import json
import statistics
from pathlib import Path

from app.answering import answer
from app.db import Document, SessionLocal, scope_request
from app.retrieval import Hit
from sqlalchemy import select

from evaluation.benchmark import contains, load_questions, source_key
from evaluation.suites import ROOT


def replay():
    questions = {row["id"]: row for row in load_questions("heldout", "manuals")}
    source = ROOT / "results/manuals-extractive-cases.jsonl"
    results = []
    with SessionLocal() as db:
        scope_request(db, tenant="demo-public", subject="demo-public-employee", role="employee")
        documents = {
            (doc.title, doc.version): doc
            for doc in db.scalars(select(Document).where(Document.status == "ready"))
        }
        for line in source.read_text().splitlines():
            previous = json.loads(line)
            if previous["strategy"] != "hybrid":
                continue
            question = questions[previous["id"]]
            hits = []
            for rank, (title, version, page) in enumerate(previous["retrieved_sources"], start=1):
                document = documents.get((title, version))
                if document is None:
                    raise RuntimeError("Seed the versioned public manuals before replaying saved ranks")
                hits.append(
                    Hit(
                        document.id,
                        title,
                        version,
                        page,
                        "",
                        1 / rank,
                        document.current,
                        document.equipment_code,
                    )
                )
            result = answer(db, question["question"], hits, question["language"])
            correct = (
                result.status == question["expected_status"]
                and all(
                    any(contains(result.text, phrase) for phrase in alternatives)
                    for alternatives in question["required_phrases"]
                )
                and not any(
                    contains(result.text, phrase) for phrase in question.get("forbidden_answer_phrases", [])
                )
            )
            results.append(
                {
                    "id": question["id"],
                    "before": {
                        name: previous[name] for name in ("status", "answer_correctness", "cited_sources")
                    },
                    "after": {
                        "status": result.status,
                        "answer_correctness": correct,
                        "cited_sources": [source_key(item) for item in result.citations],
                    },
                }
            )
    return {
        "method": "Extractive answer-stage replay with identical saved hybrid page ranks and authorized page text from the historical three-document corpus.",
        "baseline_revision": "e97b722",
        "strategy": "hybrid",
        "cases": len(results),
        "mean": {
            key: statistics.fmean(row[key]["answer_correctness"] for row in results)
            for key in ("before", "after")
        },
        "rows": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = replay()
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({key: result[key] for key in ("cases", "mean")}))


if __name__ == "__main__":
    main()
