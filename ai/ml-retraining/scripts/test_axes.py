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
        # ветвление не «обучает всегда»: без триггеров выборка не строится, с триггером — строится
        self.assertEqual(actual("controls"), {"dag_listed": True, "no_trigger_day_skips_training": True, "trigger_day_trains": True,
                                              "drift_without_ready_labels_waits": True})

    def test_triggers(self):
        a = actual("triggers")
        self.assertTrue(a["drift_first_by_110"] and a["schedule_fires_mondays_only"])
        self.assertTrue(a["card_testing_labels_50_after_day_125"] and a["drift_before_learnable_labels_by_14_days"])

    def test_evaluation(self):
        a = actual("evaluation")
        self.assertTrue(a["candidate_better_on_average"] and a["candidate_worse_on_takeover"])
        self.assertTrue(a["average_gate_passes"] and a["per_segment_gate_blocks"])
        self.assertFalse(a["promoted"])
        self.assertTrue(a["shadow_agreement_over_98pct"] and a["shadow_flag_overlap_under_50pct"] and a["canary_fraud_known_7d_under_20"])
        self.assertTrue(a["positives_reported"] and a["fixed_threshold"]["candidate_worse_on_takeover"])
        self.assertTrue(a["user_bootstrap"]["takeover_delta_ci_below_0"])
        self.assertTrue(a["calibration_users_excluded_from_training"])   # порог кандидата — не на его обучающих примерах
        self.assertEqual(a["labels"], {"holdout_unlabeled_at_170": True, "holdout_matured_by_180": True})

    def test_reproducibility(self):
        self.assertEqual(actual("reproducibility"), {"same_conf_same_dataset": True, "same_conf_same_model": True,
                                                     "earlier_as_of_other_dataset": True})

    def test_rollback(self):
        a = actual("rollback")
        self.assertTrue(a["model_only_rollback_flips"])
        self.assertEqual(a["full_rollback_flips"], 0)

if __name__ == "__main__":
    unittest.main()
