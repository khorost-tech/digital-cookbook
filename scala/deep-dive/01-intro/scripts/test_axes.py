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

    def test_exhaustiveness(self):
        a = actual("exhaustiveness")
        self.assertTrue(a["controls_compile_clean"])                         # контроль: фрагменты в остальном корректны
        self.assertTrue(a["scala_default_warns_only"])
        self.assertTrue(a["java_enum_switch_stmt_silent"])
        self.assertTrue(a["service_original_clean_with_wconf"])              # контроль: сервис без правок чист и с -Wconf
        self.assertTrue(a["service_new_rejection_fails_wconf_in_describe"])

    def test_footprint(self):
        a = actual("footprint")
        self.assertTrue(a["java_plain_single_jar"])                          # контроль: сборка близнеца без лишнего
        self.assertTrue(a["scala_lib_4x_kotlin_runtime"])
        self.assertTrue(a["bytecode_targets_aligned"])                       # контроль: байткод сравним

    def test_compile_time(self):
        a = actual("compile_time")
        self.assertTrue(a["all_stable"])                                     # контроль: медиана устоялась
        self.assertTrue(a["measured_runs_ok"])                               # контроль: мерили успешные компиляции
        self.assertTrue(a["javac_warm_5x_faster"])

    def test_startup(self):
        a = actual("startup")
        self.assertTrue(a["all_valid"])                                      # контроль: одинаковая работа, ответы верны
        self.assertTrue(a["validator_rejects_fakes"])                        # контроль: валидатор строгий
        self.assertTrue(a["effect_stacks_3x_plain"])


if __name__ == "__main__":
    unittest.main()
