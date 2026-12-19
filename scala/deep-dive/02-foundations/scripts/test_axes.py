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

    def test_typestate(self):
        a = actual("typestate")
        self.assertTrue(a["legal_path_compiles"])                            # контроль: модель компилируется
        self.assertTrue(a["illegal_transition_rejected"])
        self.assertTrue(a["forge_by_copy_rejected"])
        self.assertTrue(a["case_class_mirror_forge_compiles"])               # контроль: приём Mirror рабочий
        self.assertTrue(a["forge_by_mirror_rejected"])
        self.assertTrue(a["honest_save_accepted"])                           # контроль: проверка не отвергает всё подряд
        self.assertTrue(a["forged_wrapper_rejected_at_runtime"])

    def test_opaque(self):
        a = actual("opaque")
        self.assertTrue(a["correct_call_compiles"])                          # контроль: правильный вызов проходит
        self.assertTrue(a["alias_mixed_args_silent"])                        # контроль: без opaque ошибка не ловится
        self.assertTrue(a["mixed_args_rejected"])

    def test_derivation(self):
        a = actual("derivation")
        self.assertTrue(a["complete_instances_compile"])                     # контроль: деривация работает
        self.assertTrue(a["derived_matches_handwritten"])
        self.assertTrue(a["handwritten_breaks_on_special"])                  # контроль: опасные строки опасны
        self.assertTrue(a["derived_escapes_special"])
        self.assertTrue(a["all_stable"])                                     # контроль: медиана устоялась


if __name__ == "__main__":
    unittest.main()
