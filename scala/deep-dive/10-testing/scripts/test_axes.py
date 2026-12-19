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

    def test_forgotten(self):
        a = actual("forgotten")
        self.assertTrue(a["effect_aware_red_on_named_error"])
        self.assertTrue(a["scalatest_failing_effect_green"])

    def test_properties(self):
        a = actual("properties")
        self.assertTrue(a["correct_passes"])
        self.assertTrue(a["property_finds_bug"])

    def test_virtual_time(self):
        a = actual("virtual_time")
        self.assertTrue(a["ce_day_runs_virtually"])
        self.assertTrue(a["ce_real_sleep_red"])

    def test_parallel(self):
        a = actual("parallel")
        self.assertTrue(a["max_parallelism_1_fixes"])
        self.assertTrue(a["shared_state_breaks_in_parallel"])

    def test_doubles(self):
        a = actual("doubles")
        self.assertTrue(a["controls_pass"])
        self.assertTrue(a["lost_state_needs_value_check"])

    def test_real_db(self):
        a = actual("real_db")
        self.assertTrue(a["analysis_passes_good"])
        self.assertTrue(a["analysis_rejects_column"])

    def test_spark(self):
        a = actual("spark")
        self.assertTrue(a["result_and_final_plan_broadcast"])
        self.assertTrue(a["plan_assertion_can_fail"])


if __name__ == "__main__":
    unittest.main()
