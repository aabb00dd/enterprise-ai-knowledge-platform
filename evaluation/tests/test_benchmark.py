import json
import unittest
from collections import Counter

import pymupdf

from evaluation.benchmark import (
    distinct_sources,
    leak_detected,
    load_questions,
    rank_metrics,
    source_key,
    verbatim_citation_support,
)
from evaluation.build_dataset import COUNTS, make_data
from evaluation.seed import ROOT, make_pdf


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


if __name__ == "__main__":
    unittest.main()
