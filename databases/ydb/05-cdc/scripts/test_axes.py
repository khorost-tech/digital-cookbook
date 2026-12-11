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

    def test_records(self):
        a = actual("records")
        self.assertTrue(a["every_record_has_ts"])                            # контроль: поток читается и разобран
        self.assertTrue(a["update_has_old_and_new"])
        self.assertTrue(a["initial_scan_delivers_existing"])

    def test_transactions(self):
        a = actual("transactions")
        self.assertTrue(a["per_key_order"])                                  # контроль: записи ключа дошли все
        self.assertTrue(a["aborted_tx_no_records"])
        self.assertTrue(a["cross_shard_tx_same_ts"])

    def test_consumers(self):
        a = actual("consumers")
        self.assertTrue(a["second_consumer_reads_all"])                      # контроль: чтение не пустое
        self.assertTrue(a["committed_reread_empty"])

    def test_recovery(self):
        a = actual("recovery")
        self.assertTrue(a["replay_redelivers"])                              # контроль: повтор действительно был
        self.assertTrue(a["second_crash_applies_remainder"])
        self.assertTrue(a["idempotent_sink_matches_source"])
        self.assertTrue(a["commit_before_apply_loses"])

    def test_ownership(self):
        a = actual("ownership")
        self.assertTrue(a["memory_check_stale_write_regresses"])             # контроль: поздняя запись опасна
        self.assertTrue(a["tx_check_rejects_stale_owner"])
        self.assertTrue(a["tx_check_state_unchanged"])

    def test_barriers(self):
        a = actual("barriers")
        self.assertTrue(a["barriers_in_every_partition"])                    # контроль: барьеры включены
        self.assertTrue(a["no_change_behind_barrier"])
        self.assertTrue(a["boundary_covers_writes"])

    def test_transfer(self):
        a = actual("transfer")
        self.assertTrue(a["delivered_all"])                                  # контроль: трансфер работает
        self.assertTrue(a["naive_erase_leaves_null_row"])

    def test_completeness(self):
        a = actual("completeness")
        self.assertTrue(a["transfer_boundary_covers_after_resume"])          # контроль: трансфер дописал всё
        self.assertTrue(a["stream_boundary_covers_paused_writes"])
        self.assertTrue(a["sink_misses_rows_under_stream_boundary"])

    def test_limits(self):
        a = actual("limits")
        self.assertTrue(a["retention_one_day"])                              # контроль: описание топика читается
        self.assertTrue(a["column_changefeed_rejected"])

if __name__ == "__main__":
    unittest.main()
