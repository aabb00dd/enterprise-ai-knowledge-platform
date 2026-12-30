"""Create a publication-ready comparison chart from recorded benchmark results."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

ROOT = Path(__file__).resolve().parent
LABELS = {
    "bm25": "BM25",
    "dense": "Dense",
    "hybrid": "Hybrid",
    "rerank": "Hybrid + rerank",
    "rewrite": "Hybrid + rewrite",
    "agent": "Agent-assisted",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "results" / "benchmark.json")
    parser.add_argument("--output", type=Path, default=ROOT / "results" / "retrieval-comparison.png")
    args = parser.parse_args()
    report = json.loads(args.input.read_text())
    rows = report["strategies"]
    k = report["k"]
    labels = [LABELS[row["strategy"]] for row in rows]
    recall = [row[f"recall@{k}"] for row in rows]
    key = "retrieval_ms" if all(row["retrieval_ms"] is not None for row in rows) else "retrieval_client_ms"
    latency = [row[key] for row in rows]
    figure, (rank_axis, time_axis) = plt.subplots(1, 2, figsize=(10, 4.2), layout="constrained")
    figure.suptitle(
        f"Industrial retrieval benchmark | {report['split']} | {report['questions']} questions",
        x=0.01,
        ha="left",
    )
    rank = rank_axis.barh(labels, recall, color="#12796f")
    rank_axis.set_xlabel(f"Mean page Recall@{k}")
    rank_axis.set_xlim(0, 1.15)
    rank_axis.xaxis.set_major_formatter(PercentFormatter(1))
    rank_axis.bar_label(rank, [f"{v:.1%}" for v in recall], padding=3)
    durations = time_axis.barh(labels, latency, color="#335f9e")
    time_axis.set_xlabel(
        "Mean retrieval latency (ms)" if key == "retrieval_ms" else "Mean search HTTP latency (ms)"
    )
    time_axis.set_xlim(0, max(latency) * 1.2)
    time_axis.bar_label(durations, [f"{v:.1f}" for v in latency], padding=3)
    for axis in (rank_axis, time_axis):
        axis.spines[["right", "top", "left"]].set_visible(False)
        axis.set_axisbelow(True)
        axis.grid(axis="x", color="#dfe7ea", linewidth=0.7)
        axis.tick_params(axis="y", length=0)
        axis.invert_yaxis()
    args.output.parent.mkdir(exist_ok=True, parents=True)
    figure.savefig(args.output, dpi=180)
    print(f"Wrote {args.output}.")


if __name__ == "__main__":
    main()
