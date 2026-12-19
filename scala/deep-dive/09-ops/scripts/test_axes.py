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

    def test_config(self):
        a = actual("config")
        self.assertTrue(a["naive_stops_at_first"])                 # контроль: без накопления видна одна ошибка
        self.assertTrue(a["ciris_accumulates_all"])

    def test_shutdown(self):
        a = actual("shutdown")
        self.assertTrue(a["long_drain_completes"])                 # контроль: при достаточном сроке запрос завершён
        self.assertTrue(a["short_drain_cuts"])

    def test_finalizer(self):
        a = actual("finalizer")
        self.assertTrue(a["limit_exits_on_time"])                  # контроль: со сроком процесс завершается
        self.assertTrue(a["default_hangs_until_kill"])

    def test_fiber_leak(self):
        a = actual("fiber_leak")
        self.assertTrue(a["ce_background_stops"])                  # контроль: связанный файбер останавливается
        self.assertTrue(a["ce_start_survives_parent"])

    def test_starvation(self):
        a = actual("starvation")
        self.assertTrue(a["controls_keep_timer"])                  # контроль: без блокировки таймер работает
        self.assertTrue(a["delay_stalls_timer"])

    def test_diagnostics(self):
        a = actual("diagnostics")
        self.assertTrue(a["full_shows_all_user_frames"])           # контроль: разбор стека видит шаги
        self.assertTrue(a["none_loses_frames"])

    def test_context(self):
        a = actual("context")
        self.assertTrue(a["io_local_keeps_context"])               # контроль: счётчик видит свои значения
        self.assertTrue(a["mdc_loses_context"])

    def test_retry(self):
        a = actual("retry")
        self.assertTrue(a["attempts_limited"])                     # контроль: повторы вообще идут
        self.assertTrue(a["schedule_shape_exact"])

    def test_cancel(self):
        a = actual("cancel")
        self.assertTrue(a["timeout_503_and_cancel"])               # контроль: отмена обработчика видна в событиях
        self.assertTrue(a["ce_disconnect_runs_to_end"])


if __name__ == "__main__":
    unittest.main()
