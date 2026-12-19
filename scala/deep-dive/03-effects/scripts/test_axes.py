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

    def test_semantics(self):
        a = actual("semantics")
        self.assertTrue(a["release_on_success"])                             # контроль: сценарий проходит
        self.assertTrue(a["plain_commit_cancelled"])                         # контроль: без маски отмена работает
        self.assertTrue(a["masked_commit_completes"])
        self.assertTrue(a["future_race_loser_completes"])                    # контроль: проигравший вообще успевает

    def test_typed_errors(self):
        a = actual("typed_errors")
        self.assertTrue(a["zio_handled_compiles"])                           # контроль
        self.assertTrue(a["zio_unhandled_rejected"])

    def test_cost(self):
        a = actual("cost")
        self.assertTrue(a["all_stable"])                                     # контроль: медиана устоялась


if __name__ == "__main__":
    unittest.main()
