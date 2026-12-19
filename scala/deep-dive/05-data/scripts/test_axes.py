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

    def test_compile(self):
        a = actual("compile")
        self.assertTrue(a["quill_prints_sql_at_compile"])                    # контроль: верный запрос компилируется
        self.assertTrue(a["quill_typo_rejected"])

    def test_doobie_check(self):
        a = actual("doobie_check")
        self.assertTrue(a["analysis_passes_correct"])                        # контроль: analysis не отвергает всё
        self.assertTrue(a["analysis_catches_wrong_type"])

    def test_transactions(self):
        a = actual("transactions")
        self.assertTrue(a["doobie_rolls_back"])
        self.assertTrue(a["quill_rolls_back"])

    def test_n_plus_one(self):
        a = actual("n_plus_one")
        self.assertTrue(a["doobie_n_plus_one_101_vs_1"])

    def test_latency(self):
        a = actual("latency")
        self.assertTrue(a["all_stable"])                                     # контроль: медиана устоялась

    def test_conflict(self):
        a = actual("conflict")
        self.assertTrue(a["override_builds"])                                # контроль: переопределение работает
        self.assertTrue(a["update_fails_without_override"])


if __name__ == "__main__":
    unittest.main()
