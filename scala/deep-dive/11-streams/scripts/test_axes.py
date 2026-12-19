import json, unittest
from pathlib import Path
from contract import Contract
ROOT = Path(__file__).resolve().parents[1]
CONTRACT = Contract(outcomes=("match", "mismatch"), success="match", fields=("kind", "variant", "probe", "outcome", "detail", "cmd", "actual"))


def rows():
    return {r["variant"]: r for r in CONTRACT.read_fixture(ROOT/"fixtures/checks.jsonl")}


def actual(key):
    return rows()[key]["actual"]


class Checks(unittest.TestCase):
    def test_contract_complete(self):
        r = rows()
        hyp = json.loads((ROOT/"expected.json").read_text())
        expected = dict(hyp["checks"])
        for k in sorted(k for k in hyp if k.startswith("revision")):
            expected.update(hyp[k].get("checks", {}))
        self.assertEqual(sorted(r), sorted(expected))
        for k, v in r.items():
            self.assertEqual(v["cmd"], "python3 scripts/run-checks.py " + k)
            self.assertEqual(v["outcome"], "match")
            self.assertEqual(v["actual"], expected[k])

    def test_at_least_once(self):
        a = actual("at_least_once")
        self.assertTrue(a["no_loss_commit_after"])
        self.assertTrue(a["duplicates_after_crash"])

    def test_at_most_once(self):
        a = actual("at_most_once")
        self.assertTrue(a["commit_before_loses_record"])
        self.assertTrue(a["commit_before_loses_record"])

    def test_backpressure(self):
        a = actual("backpressure")
        self.assertTrue(a["libraries_stay_in_group"])
        self.assertTrue(a["raw_loop_kicked_from_group"])

    def test_ordering(self):
        a = actual("ordering")
        self.assertTrue(a["per_key_order_kept"])
        self.assertTrue(a["unordered_breaks_order"])

    def test_commit_gap(self):
        a = actual("commit_gap")
        self.assertTrue(a["unordered_commits_past_stalled"])
        self.assertTrue(a["unordered_loses_stalled"])
        self.assertTrue(a["sequential_keeps_stalled"])

    def test_rebalance(self):
        a = actual("rebalance")
        self.assertTrue(a["duplicates_traced"])
        self.assertTrue(a["group_rebalanced"])
        self.assertTrue(a["no_loss"])

    def test_spark_exactly_once_file(self):
        a = actual("spark_exactly_once_file")
        self.assertTrue(a["killed_midway"])
        self.assertTrue(a["file_sink_exactly_once"])

    def test_spark_foreach(self):
        a = actual("spark_foreach")
        self.assertTrue(a["crash_after_write"])
        self.assertTrue(a["foreach_at_least_once"])
        self.assertTrue(a["batch_id_no_duplicates"])

    def test_spark_watermark(self):
        a = actual("spark_watermark")
        self.assertTrue(a["no_watermark_keeps_late"])
        self.assertTrue(a["late_event_dropped"])
        self.assertTrue(a["watermark_evicts_state"])


if __name__ == "__main__":
    unittest.main()
