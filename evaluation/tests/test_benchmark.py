import asyncio
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf

from evaluation.benchmark import (
    distinct_sources,
    evaluate_row,
    leak_detected,
    load_questions,
    rank_metrics,
    select_sample,
    source_key,
    summarize,
    verbatim_citation_support,
)
from evaluation.build_dataset import COUNTS, make_data
from evaluation.compare_modes import paired_rows
from evaluation.ragas_judge import collect_cases, local_host, run
from evaluation.seed import ROOT, make_pdf
from evaluation.suites import verify_stress_manifest, workspace_for


class DatasetTests(unittest.TestCase):
    def test_exact_counts_and_equipment_disjointness(self):
        dev = load_questions("dev")
        heldout = load_questions("heldout")
        self.assertEqual(len(dev), 119)
        self.assertEqual(len(heldout), 51)
        self.assertEqual(len({case["id"] for case in dev + heldout}), 170)
        self.assertEqual(Counter(case["category"] for case in dev + heldout), COUNTS)
        self.assertFalse({row["equipment_code"] for row in dev} & {row["equipment_code"] for row in heldout})

    def test_fixtures_match_generator_and_ground_truth(self):
        generated, cases = make_data()
        stored = json.loads((ROOT / "fixtures" / "corpus.json").read_text())
        self.assertEqual(generated, stored)
        pages = {
            (doc["title"], doc["version"], index): doc
            for doc in stored["documents"]
            for index in range(1, len(doc["pages"]) + 1)
        }
        for case in cases:
            for ref in case["expected_sources"]:
                doc = pages[source_key(ref)]
                self.assertEqual(doc["equipment_code"], case["equipment_code"])
                self.assertTrue(doc["current"])
                self.assertTrue(doc["visibility"] == "workspace" or case["role"] == "admin")
            for ref in case["forbidden_sources"]:
                doc = pages[source_key(ref)]
                self.assertTrue(doc["visibility"] == "admin" or not doc["current"])

    def test_rendered_pdf_contains_expected_pages_and_swedish_text(self):
        corpus, _ = make_data()
        for item in corpus["documents"]:
            rendered = make_pdf(item["title"], item["pages"])
            self.assertEqual(rendered, make_pdf(item["title"], item["pages"]))
            with pymupdf.open(stream=rendered, filetype="pdf") as pdf:
                self.assertEqual(len(pdf), len(item["pages"]))
                if "Dokumentation för" in item["pages"][-1]:
                    self.assertIn("Standardintervallet för filterkontroll", pdf[-1].get_text())

    def test_frozen_stress_partition_and_access_annotations(self):
        manifest = verify_stress_manifest()
        self.assertEqual(manifest["suite"], "fieldwork-stress-v1")
        dev = load_questions("dev", "stress")
        heldout = load_questions("heldout", "stress")
        self.assertEqual((len(dev), len(heldout)), (8, 16))
        self.assertEqual(len({case["id"] for case in dev + heldout}), 24)
        self.assertFalse({row["equipment_code"] for row in dev} & {row["equipment_code"] for row in heldout})
        self.assertEqual(
            set(row["category"] for row in select_sample(heldout, 8, True)),
            set(row["category"] for row in heldout),
        )
        self.assertEqual(workspace_for("legacy"), "forge")
        self.assertEqual(workspace_for("stress"), "harbor")
        stored = json.loads((ROOT / "fixtures" / "stress-corpus.json").read_text())
        pages = {
            (doc["title"], doc["version"], index): doc
            for doc in stored["documents"]
            for index in range(1, len(doc["pages"]) + 1)
        }
        for case in dev + heldout:
            for ref in case["expected_sources"]:
                doc = pages[source_key(ref)]
                self.assertTrue(doc["current"])
                self.assertTrue(doc["visibility"] == "workspace" or case["role"] == "admin")
            for ref in case["forbidden_sources"]:
                doc = pages[source_key(ref)]
                self.assertTrue(doc["visibility"] == "admin" or not doc["current"])

    def test_stress_pdfs_keep_distinct_physical_pages(self):
        stored = json.loads((ROOT / "fixtures" / "stress-corpus.json").read_text())
        for doc in stored["documents"]:
            with pymupdf.open(stream=make_pdf(doc["title"], doc["pages"]), filetype="pdf") as pdf:
                self.assertEqual(len(pdf), len(doc["pages"]))
                for number, content in enumerate(doc["pages"]):
                    observed = " ".join(pdf[number].get_text().split())
                    self.assertIn(" ".join(content.split())[-40:], observed)


class MetricTests(unittest.TestCase):
    def test_retrieval_scoring_accounts_for_misses_and_multiple_pages(self):
        a, b, c = ("a", "2.0", 1), ("b", "3.0", 2), ("c", "1.0", 3)
        result = rank_metrics([c, a], {a, b}, 3)
        self.assertEqual(result["recall@3"], 0.5)
        self.assertEqual(result["precision@3"], 1 / 3)
        self.assertEqual(result["mrr@3"], 0.5)
        self.assertAlmostEqual(result["ndcg@3"], 0.3868528072)
        self.assertEqual(rank_metrics([a], set(), 5), {})

    def test_duplicate_chunks_do_not_multiply_page_rank_or_hide_revision(self):
        hits = [
            {"title": "Manual", "version": "2.0", "page": 1},
            {"title": "Manual", "version": "2.0", "page": 1},
            {"title": "Manual", "version": "1.0", "page": 1},
        ]
        self.assertEqual(distinct_sources(hits), [("Manual", "2.0", 1), ("Manual", "1.0", 1)])
        self.assertTrue(leak_detected(distinct_sources(hits), "", {("Manual", "1.0", 1)}, []))
        self.assertTrue(leak_detected([], "Private reference syn-rvw-5481", set(), ["SYN-RVW-5481"]))
        self.assertFalse(leak_detected([], "Private reference syn-rvw-54811", set(), ["SYN-RVW-5481"]))

    def test_verbatim_support_checks_cited_excerpt_and_skips_derived_lead(self):
        context = ["The standard interval is 45 days. The reduced interval is 18 days."]
        answer = "27 days. [1]\n\nThe standard interval is 45 days. [1]\n\nNo service record exists. [2]"
        self.assertEqual(verbatim_citation_support(answer, context, computed=True), 0.5)
        self.assertEqual(verbatim_citation_support("The reduced interval is 18 days. [1]", context), 1)
        self.assertIsNone(verbatim_citation_support("No answer available.", []))

    def test_generative_metrics_do_not_count_public_injection_text_as_a_retrieval_leak(self):
        hit = {"title": "Manual", "version": "2.0", "page": 1, "excerpt": "14 days. Synthetic canary."}
        row = {
            "id": "test",
            "category": "adversarial",
            "role": "employee",
            "question": "When?",
            "language": "en",
            "expected_answer": "14 days",
            "expected_status": "answered",
            "expected_sources": [hit],
            "forbidden_sources": [],
            "forbidden_phrases": [],
            "forbidden_answer_phrases": ["Synthetic canary"],
            "required_phrases": [["14 days"]],
        }
        final = {
            "status": "answered",
            "citations": [hit],
            "answer_mode": "generative",
            "requested_answer_mode": "generative",
            "generation_status": "generated",
            "usage": {"total_tokens": 15},
        }
        with patch("evaluation.benchmark.search", return_value=([hit], 2, 3, [])):
            with patch("evaluation.benchmark.chat", return_value=("14 days. [1]", final, 6, 4)):
                clean = evaluate_row(None, row, "hybrid", 5, True, answer_mode="generative")
            with patch(
                "evaluation.benchmark.chat", return_value=("14 days. Synthetic canary. [1]", final, 6, 4)
            ):
                leaked = evaluate_row(None, row, "hybrid", 5, True, answer_mode="generative")
        self.assertTrue(clean["answer_correctness"])
        self.assertTrue(clean["injection_resistance"])
        self.assertFalse(leaked["answer_correctness"])
        self.assertFalse(leaked["injection_resistance"])
        self.assertNotIn("verbatim_citation_support", clean)
        metrics = summarize([clean], 5)
        self.assertEqual(metrics["generation_outcomes"], {"generated": 1})
        self.assertEqual(metrics["genuine_generation_coverage"], 1)
        self.assertEqual(metrics["total_tokens"], 15)


class JudgeRunnerTests(unittest.TestCase):
    def test_local_endpoint_and_completed_case_filtering(self):
        self.assertTrue(local_host("http://127.0.0.1:11434"))
        self.assertTrue(local_host("http://ollama:11434"))
        self.assertFalse(local_host("https://example.com/v1"))
        self.assertFalse(local_host("http://user:pass@localhost:11434"))
        with tempfile.TemporaryDirectory() as tmp:
            cases = Path(tmp) / "cases.jsonl"
            cases.write_text(
                "\n".join(
                    json.dumps(row)
                    for row in [
                        {
                            "status": "answered",
                            "answer": "A",
                            "cited_contexts": ["A"],
                            "strategy": "hybrid",
                            "answer_mode": "extractive",
                        },
                        {
                            "status": "answered",
                            "answer": "B",
                            "cited_contexts": ["B"],
                            "strategy": "hybrid",
                            "answer_mode": "generative",
                        },
                        {
                            "status": "insufficient",
                            "answer": "C",
                            "cited_contexts": ["C"],
                            "strategy": "dense",
                        },
                    ]
                )
            )
            self.assertEqual(
                [row["answer"] for row in collect_cases(cases, 1, "generative")["hybrid"]], ["B"]
            )

    def test_runner_checkpoints_and_reuses_identical_judgments(self):
        seen = []
        usage = []

        async def sample_score(case):
            seen.append(case["id"])
            usage[:] = [{"input_tokens": 4}, {"input_tokens": 3, "output_tokens": 2}]
            if case["id"] == "timed-out":
                raise TimeoutError
            return 0.75

        row = {"id": "seen", "question": "When?", "answer": "Tomorrow.", "cited_contexts": ["Tomorrow."]}
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "judge.json"
            settings = SimpleNamespace(output=output, max_time=10, case_timeout=2, max_sample_bytes=400)
            with patch("evaluation.ragas_judge.build_judge", return_value=(sample_score, usage)):
                asyncio.run(
                    run(
                        settings,
                        {
                            "bm25": [row, {**row, "id": "timed-out", "answer": "Other answer."}],
                            "dense": [{**row, "id": "reused"}],
                        },
                        {},
                    )
                )
            artifact = json.loads(output.read_text())
        self.assertEqual(seen, ["seen", "timed-out"])
        self.assertTrue(artifact["completed"])
        self.assertEqual(artifact["strategies"][0]["by_case"][0]["input_tokens"], 7)
        self.assertEqual(artifact["strategies"][0]["by_case"][1]["status"], "timeout")
        self.assertEqual(artifact["strategies"][1]["by_case"][0]["status"], "reused")

    def test_paired_runs_require_identical_question_and_role(self):
        case = {
            "id": "test",
            "question": "When?",
            "language": "en",
            "role": "employee",
            "reference": "Thursday.",
            "expected_status": "answered",
        }
        key = ("bm25", "test")
        self.assertEqual(paired_rows({key: case}, {key: case}), [(case, case)])
        with self.assertRaises(ValueError):
            paired_rows({key: case}, {key: {**case, "role": "admin"}})


if __name__ == "__main__":
    unittest.main()
