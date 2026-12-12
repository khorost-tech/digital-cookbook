"""Проверки фикстур стенда vector-databases/operations: каждая гипотеза — своя проверка."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.common import read  # noqa: E402


class Rebuild(unittest.TestCase):
    def setUp(self):
        self.d = read("rebuild")

    def test_concurrently(self):
        r = self.d["pg-concurrently"]
        self.assertTrue(r["no_errors"])
        self.assertEqual(r["errors"], 0)
        self.assertTrue(r["not_blocked"])

    def test_plain_blocks(self):
        self.assertTrue(self.d["pg-plain"]["blocked"])

    def test_qdrant_alias(self):
        r = self.d["qdrant"]
        self.assertEqual(r["errors"], 0)
        self.assertTrue(r["switched"])


class Backup(unittest.TestCase):
    def test_pg(self):
        self.assertTrue(read("backup")["pg"]["same_recall"])

    def test_qdrant(self):
        r = read("backup")["qdrant"]
        self.assertTrue(r["same_recall"])
        self.assertTrue(r["faster_than_pg_restore"])


class Monitor(unittest.TestCase):
    def test_canary(self):
        r = read("monitor")["canary"]
        self.assertTrue(r["quiet_without_regressions"])
        self.assertTrue(r["all_caught"])
        for k in ("ef_search_10", "wrong_opclass", "stale_truth"):
            self.assertTrue(r["alarms"][k], k)
        self.assertFalse(r["alarms"]["baseline"])
        self.assertFalse(r["alarms"]["restored"])

    def test_java(self):
        self.assertTrue(read("monitor")["java"]["same"])


class Model(unittest.TestCase):
    def test_models(self):
        r = read("model")["a-vs-b"]
        self.assertTrue(r["cross_model_useless"])
        self.assertTrue(r["mix_loses"])
        self.assertTrue(r["recoded_lost"])


class Outcomes(unittest.TestCase):
    def test_all_match(self):
        for axis in ("rebuild", "backup", "monitor", "model"):
            for v, r in read(axis).items():
                self.assertEqual(r["outcome"], "match", "%s/%s: %s" % (axis, v, r["detail"]))


if __name__ == "__main__":
    unittest.main()
