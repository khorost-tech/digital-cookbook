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

    def test_control(self):
        a = actual("control")
        self.assertTrue(a["snapshot_rejected_by_default"])                   # контроль: режим действительно включали мы
        self.assertTrue(a["snapshot_accepted_after_config"])

    def test_tli(self):
        a = actual("tli")
        self.assertTrue(a["reader_aborted_with_tli"])
        self.assertTrue(a["control_commits"])                                # контроль: без чужой записи коммит проходит
        self.assertTrue(a["writer_not_blocked"])                             # блокировка не заставила B ждать

    def test_skew_serializable(self):
        a = actual("skew_serializable")
        self.assertTrue(a["both_saw_two"])                                   # аномалия была возможна: обе видели двоих
        self.assertGreaterEqual(a["on_duty_after"], 1)

    def test_skew_snapshot(self):
        a = actual("skew_snapshot")
        self.assertTrue(a["both_saw_two"])
        self.assertEqual(a["second"], "ok")                                  # контроль: тот же сценарий без serializable

    def test_counter_serializable(self):
        a = actual("counter_serializable")
        self.assertTrue(a["conflicts_seen"])                                 # конкуренция была настоящей
        self.assertTrue(a["no_lost_updates"])
        self.assertTrue(a["retry_all_applied"])

    def test_counter_snapshot(self):
        a = actual("counter_snapshot")
        self.assertTrue(a["conflicts_seen"])
        self.assertTrue(a["no_lost_updates"])

    def test_transfer(self):
        a = actual("transfer")
        self.assertTrue(a["split_sums_drift"])                               # контроль: расхождение ловится, когда оно есть
        self.assertTrue(a["whole_sums_exact"])
        self.assertTrue(a["final_sum_exact"])

    def test_order(self):
        a = actual("order")
        self.assertTrue(a["concurrent_in_most_rounds"])                      # записи действительно шли одновременно
        self.assertTrue(a["two_tx_mixed"])                                   # контроль: без атомарности метки расходятся
        self.assertTrue(a["one_tx_never_mixed"])

    def test_planning(self):
        a = actual("planning")
        self.assertTrue(a["multi_shard_write_planned"])                      # контроль: счётчик видит запланированные
        self.assertTrue(a["single_shard_write_not_planned"])

if __name__ == "__main__":
    unittest.main()
