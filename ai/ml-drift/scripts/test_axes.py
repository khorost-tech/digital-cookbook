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
        expected = dict(hyp["checks"])  # набор ключей — исходные проверки и добавленные пересмотрами revision*
        for k in sorted(k for k in hyp if k.startswith("revision")):
            expected.update(hyp[k].get("checks", {}))
        self.assertEqual(sorted(r), sorted(expected))
        for k, v in r.items():
            self.assertEqual(v["cmd"], "python3 scripts/run-checks.py " + k)
            self.assertEqual(v["outcome"], "match")

    def test_controls(self):
        a = actual("controls")
        # PSI не «тревожит всегда» и не «молчит всегда»
        self.assertTrue(a["psi_same_distribution_under_0_01"] and a["psi_shift_detected"])
        self.assertEqual(a["reference_days"], [30, 74])

    def test_seasonality(self):
        a = actual("seasonality")
        self.assertTrue(a["warmup_reference_alarms_every_clean_day"])
        self.assertTrue(a["evidently_daily_false_alarms_present"] and a["evidently_flags_every_weekend"])
        self.assertEqual((a["evidently_weekday_reference_false_alarms"], a["weekday_reference_false_alarms"]), (0, 0))
        self.assertTrue(a["weekday_reference_detects_by_110"])     # без ложных — и сдвиг всё равно виден

    def test_proxies(self):
        a = actual("proxies")
        self.assertTrue(a["input_psi_first_by_110"] and a["input_before_score"])
        self.assertTrue(a["card_testing_recall_below_0_3"] and a["takeover_recall_above_0_6"])

    def test_label_lag(self):
        a = actual("label_lag")
        self.assertTrue(a["quality_alarm_10_plus_days_after_105"] and a["window_labels_known_by_119_under_60pct"])
        self.assertTrue(a["precision_unknowable_before_day_165"])

    def test_evidently(self):
        a = actual("evidently")
        self.assertEqual(a["clean_weekday_96_drifted"], [])
        self.assertTrue(a["clean_weekend_92_drifted"] and a["day_115_drift_found"])

    def test_metrics(self):
        self.assertEqual(actual("metrics"), {"samples_loaded": True, "promql_first_alarm_matches_python": True})

if __name__ == "__main__":
    unittest.main()
