"""Проверки фикстур стенда vector-databases/hybrid: каждая гипотеза — своя проверка."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.common import read  # noqa: E402


class Control(unittest.TestCase):
    def test_metrics_match_trec_eval(self):
        r = read("control")["metrics"]
        self.assertTrue(r["agree"])
        self.assertLessEqual(r["max_gap"], 1e-6)

    def test_rrf_same_everywhere(self):
        r = read("control")["rrf"]
        self.assertTrue(r["identical"])
        self.assertEqual(r["sql_equals_go"], r["queries"])


class Quality(unittest.TestCase):
    def setUp(self):
        self.d = read("quality")

    def test_vector_beats_lexical(self):
        for c in ("fiqa", "quora"):
            self.assertTrue(self.d[c]["vector_beats_lexical"], c)

    def test_bm25(self):
        self.assertTrue(self.d["fiqa"]["bm25_near_beir"])
        self.assertTrue(self.d["fiqa"]["fts_below_bm25"])

    def test_rrf(self):
        self.assertTrue(self.d["fiqa"]["rrf_bm25_above_both"])
        self.assertTrue(self.d["fiqa"]["rrf_bm25_recall_near_vector"])
        self.assertTrue(self.d["fiqa"]["pg_rrf_below_vector"])

    def test_weaviate_hybrid(self):
        self.assertTrue(self.d["fiqa"]["weaviate_hybrid_near_rrf"])

    def test_fts_normalization(self):
        r = self.d["fiqa"]
        self.assertTrue(r["fts_norm_above_plain"])
        self.assertTrue(r["fts_norm_below_bm25"])
        self.assertTrue(r["rrf_fts_norm_below_vector"])


class Signals(unittest.TestCase):
    def test_terms(self):
        r = read("signals")["terms"]
        self.assertTrue(r["bm25_wins_more_on_terms"])
        self.assertTrue(r["fts_wins_more_on_terms"])

    def test_bootstrap(self):
        self.assertTrue(read("signals")["bootstrap"]["ci_includes_zero"])

    def test_scale(self):
        r = read("signals")["scale"]
        self.assertTrue(r["rrf_invariant"])
        self.assertEqual(r["rrf_changed"], 0)
        self.assertTrue(r["weighted_depends"])


class Rerank(unittest.TestCase):
    def test_rerank(self):
        r = read("rerank")["fiqa"]
        self.assertTrue(r["gain_002"])
        self.assertTrue(r["same_recall_at_100"])

    def test_vector_chain(self):
        self.assertTrue(read("rerank")["fiqa-vector"]["gain_ci_above_zero"])

    def test_chains(self):
        self.assertTrue(read("rerank")["chains"]["vector_chain_better"])


class Outcomes(unittest.TestCase):
    def test_all_match(self):
        for axis in ("quality", "control", "signals", "rerank"):
            for v, r in read(axis).items():
                self.assertEqual(r["outcome"], "match", "%s/%s: %s" % (axis, v, r["detail"]))


if __name__ == "__main__":
    unittest.main()
