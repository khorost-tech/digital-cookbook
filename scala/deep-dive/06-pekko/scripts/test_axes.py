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

    def test_state(self):
        a = actual("state")
        self.assertTrue(a["atomic_exact"])                                  # контроль: счёт из восьми потоков возможен точно
        self.assertTrue(a["shared_var_loses_updates"])

    def test_backpressure(self):
        a = actual("backpressure")
        self.assertTrue(a["buffer_bounds_in_flight"])                       # контроль: замер «в пути» видит буфер
        self.assertTrue(a["async_bounded_by_input_buffer"])
        self.assertTrue(a["mapasync_waits_for_first"])

    def test_stream_failures(self):
        a = actual("stream_failures")
        self.assertTrue(a["resume_skips_element"])                          # контроль: поток с тем же сбоем может дойти до конца
        self.assertTrue(a["default_stops_stream"])
        self.assertTrue(a["on_failures_restarts_only_after_error"])         # контроль: источник из одного элемента выдаёт один

    def test_actor_supervision(self):
        a = actual("actor_supervision")
        self.assertTrue(a["resume_keeps_state"])                            # контроль: ask к живому актору отвечает
        self.assertTrue(a["supervised_actors_stay_alive"])                  # контроль: наблюдатель не сообщает об остановке всегда
        self.assertTrue(a["unsupervised_actor_stops"])

    def test_sharding(self):
        a = actual("sharding")
        self.assertTrue(a["some_entities_moved"])                           # контроль: «переехавшие с нулём» не на пустом множестве
        self.assertTrue(a["moved_entities_reset"])

    def test_fusion(self):
        a = actual("fusion")
        self.assertTrue(a["all_stable"])                                    # контроль: медиана устоялась
        self.assertTrue(a["mapasync_future_2x_fused"])                      # контроль: замер видит параллельность
        self.assertTrue(a["all_runs_full_work"])                            # контроль: скорость — при полной работе


if __name__ == "__main__":
    unittest.main()
