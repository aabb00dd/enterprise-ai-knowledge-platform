"""Compare identical question and strategy pairs from saved answer-mode runs."""

import argparse
import json
from pathlib import Path

from evaluation.benchmark import STRATEGIES, summarize


def read_run(path, mode):
    report = json.loads(path.read_text())
    if report.get("requested_answer_mode") != mode or not report.get("chat"):
        raise ValueError(f"{path.name} is not a recorded {mode} answer run")
    cases_path = path.with_name(f"{path.stem}-cases.jsonl")
    cases = {}
    for line in cases_path.read_text().splitlines():
        case = json.loads(line)
        key = case["strategy"], case["id"]
        if key in cases or case.get("requested_answer_mode") != mode:
            raise ValueError(f"Duplicate or incorrect answer mode for {key}")
        cases[key] = case
    return report, cases


def paired_rows(extractive, generative):
    pairs = []
    for key, generated in generative.items():
        historical = extractive.get(key)
        comparable = ("question", "language", "role", "reference", "expected_status")
        if historical is None or any(historical[field] != generated[field] for field in comparable):
            raise ValueError(f"No matching extractive case for {key}")
        pairs.append((historical, generated))
    return pairs


def compare(extractive_path, generative_path):
    extractive, left = read_run(extractive_path, "extractive")
    generative, right = read_run(generative_path, "generative")
    for key in ("suite", "fixture_manifest", "workspace", "split", "k"):
        if extractive.get(key) != generative.get(key):
            raise ValueError(f"The two runs differ in {key}")
    pairs = paired_rows(left, right)
    strategies = []
    for strategy in STRATEGIES:
        selected = [(old, new) for old, new in pairs if new["strategy"] == strategy]
        if selected:
            strategies.append(
                {
                    "strategy": strategy,
                    "extractive": summarize([old for old, _ in selected], extractive["k"]),
                    "generative_request": summarize([new for _, new in selected], generative["k"]),
                }
            )
    if not strategies:
        raise ValueError("No matching cases found")
    return {
        "suite": extractive["suite"],
        "split": extractive["split"],
        "k": extractive["k"],
        "fixture_manifest": extractive.get("fixture_manifest"),
        "paired_cases": len(pairs),
        "questions": len({new["id"] for _, new in pairs}),
        "extractive_run": extractive_path.name,
        "generative_run": generative_path.name,
        "strategies": strategies,
    }


def plot(report, output):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    from evaluation.plot import LABELS

    strategies = report["strategies"]
    names = [LABELS[row["strategy"]] for row in strategies]
    figure, (quality, latency) = plt.subplots(1, 2, figsize=(10, 4.4), layout="constrained")
    figure.suptitle(
        f"Paired answer modes | {report['suite']} {report['split']} | {report['questions']} questions"
    )
    positions = list(range(len(names)))
    for offset, mode, label, color in (
        (-0.17, "extractive", "Extractive", "#12796f"),
        (0.17, "generative_request", "Generative requests", "#335f9e"),
    ):
        y = [idx + offset for idx in positions]
        correctness = [row[mode]["answer_correctness"] for row in strategies]
        seconds = [row[mode]["end_to_end_ms"] / 1000 for row in strategies]
        quality.barh(y, correctness, height=0.3, label=label, color=color)
        latency.barh(y, seconds, height=0.3, color=color)
    quality.xaxis.set_major_formatter(PercentFormatter(1))
    quality.set_xlabel("Mean labeled answer correctness")
    quality.set_xlim(0, 1)
    quality.legend(loc="lower right")
    latency.set_xlabel("Mean end-to-end latency (s)")
    for axis in (quality, latency):
        axis.set_yticks(positions, names)
        axis.set_axisbelow(True)
        axis.grid(axis="x", color="#dfe7ea", linewidth=0.7)
        axis.invert_yaxis()
    output.parent.mkdir(exist_ok=True, parents=True)
    figure.savefig(output, dpi=180)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extractive", type=Path, required=True)
    parser.add_argument("--generative", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chart", type=Path)
    args = parser.parse_args()
    report = compare(args.extractive, args.generative)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    if args.chart:
        plot(report, args.chart)
    print(f"Wrote {args.output} for {report['paired_cases']} paired executions.")


if __name__ == "__main__":
    main()
