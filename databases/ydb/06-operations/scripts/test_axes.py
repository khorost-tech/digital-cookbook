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

    def test_connect(self):
        a = actual("connect")
        self.assertTrue(a["with_flag_answers"])                              # контроль: pgwire отвечает
        self.assertTrue(a["without_flag_rejected"])

    def test_matrix(self):
        a = actual("matrix")
        self.assertTrue(a["all_pass_on_postgresql"])                         # контроль: конструкции верны
        self.assertTrue(a["accepted_as_expected"])
        self.assertTrue(a["rejected_as_expected"])

    def test_semantics(self):
        a = actual("semantics")
        self.assertTrue(a["savepoint_rolls_back_whole_tx"])
        self.assertTrue(a["read_committed_aborts_instead_of_lost_update"])
        self.assertTrue(a["for_update_does_not_block"])

    def test_migration(self):
        a = actual("migration")
        self.assertTrue(a["keyed_table_loaded"])                             # контроль: загрузка вообще работает
        self.assertTrue(a["unique_lost"])
        self.assertTrue(a["serial_default_lost"])

    def test_upgrade(self):
        a = actual("upgrade")
        self.assertTrue(a["no_readiness_probe"])
        self.assertTrue(a["finished_all_new"])                               # контроль: обновление прошло
        self.assertTrue(a["baseline_without_failures"])                      # контроль: без обновления сбоев нет
        self.assertTrue(a["acked_writes_present"])
        self.assertTrue(a["storage_rollout_most_attempts_fail"])

    def test_health(self):
        a = actual("health")
        self.assertTrue(a["good_after"])                                     # контроль: кластер здоров в конце
        self.assertTrue(a["emergency_during_storage"])
        self.assertTrue(a["pods_ready_while_storage_red"])

    def test_restart(self):
        a = actual("restart")
        self.assertTrue(a["cms_restarted_what_it_selected"])                 # контроль: оба способа перезапускали
        self.assertTrue(a["k8s_all_restarted"])
        self.assertTrue(a["cms_lower_failure_share"])

if __name__ == "__main__":
    unittest.main()
