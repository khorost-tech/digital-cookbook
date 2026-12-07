"""Проверки фикстур стенда vector-databases/filtering: каждая гипотеза — своя проверка."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.common import read  # noqa: E402


class Topics(unittest.TestCase):
    def setUp(self):
        self.d = read("topics")

    def test_sizes(self):
        self.assertTrue(self.d["sizes"]["in_range"])

    def test_pg_other_topic_harder(self):
        r = self.d["pg"]
        self.assertTrue(r["same_ok"])
        self.assertTrue(r["other_drops_01"])
        self.assertTrue(r["other_slower"])

    def test_qdrant_drop_like_pg_time_flat(self):
        r = self.d["qdrant"]
        self.assertTrue(r["same_ok"])
        self.assertTrue(r["drop_like_pg"])
        self.assertTrue(r["time_flat"])

    def test_java(self):
        self.assertTrue(self.d["java"]["identical"])


class Churn(unittest.TestCase):
    def test_pg(self):
        r = read("churn")["pg"]
        for k in ("recall_after_delete_09", "slower_after_delete", "vacuum_faster", "reindex_like_before", "reinsert_restores"):
            self.assertTrue(r[k], k)

    def test_qdrant(self):
        r = read("churn")["qdrant"]
        for k in ("recall_after_delete_09", "recall_after_optimize_09", "reinsert_restores"):
            self.assertTrue(r[k], k)


class Tenants(unittest.TestCase):
    def test_pg_partial(self):
        r = read("tenants")["pg"]
        self.assertTrue(r["uses_partial"])
        self.assertTrue(r["recall_not_worse"])
        self.assertTrue(r["build_faster"])

    def test_qdrant_tenant_graphs(self):
        self.assertTrue(read("tenants")["qdrant"]["recall_not_worse"])
        self.assertTrue(read("tenants")["qdrant"]["build_faster"])


class Consistency(unittest.TestCase):
    def test_dual_and_outbox(self):
        r = read("consistency")["dual-vs-outbox"]
        self.assertTrue(r["counter_ok"])
        self.assertTrue(r["dual_diverges_per_crash"])
        self.assertEqual(r["dual"]["diverged"], r["dual"]["crashes"])
        self.assertTrue(r["outbox_zero"])
        self.assertEqual(r["outbox"]["diverged"], 0)

    def test_ordering(self):
        r = read("consistency")["ordering"]
        self.assertTrue(r["naive_breaks"])
        self.assertTrue(r["ordered_ok"])
        self.assertTrue(r["guarded_ok"])
        self.assertTrue(r["restart_breaks"])
        self.assertTrue(r["durable_ok"])


class Outcomes(unittest.TestCase):
    def test_all_match(self):
        for axis in ("topics", "churn", "tenants", "consistency"):
            for v, r in read(axis).items():
                self.assertEqual(r["outcome"], "match", "%s/%s: %s" % (axis, v, r["detail"]))


if __name__ == "__main__":
    unittest.main()
