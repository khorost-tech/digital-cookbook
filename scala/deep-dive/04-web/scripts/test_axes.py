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

    def test_contract(self):
        a = actual("contract")
        self.assertTrue(a["json_compare_strict"])                            # контроль: сравнение строгое
        self.assertTrue(a["all_calls_as_expected"])
        self.assertTrue(a["wrong_method_is_404_not_405"])

    def test_streaming(self):
        a = actual("streaming")
        self.assertTrue(a["all_complete"])                                   # контроль: ответы полные
        self.assertTrue(a["same_bytes"])
        self.assertTrue(a["buffered_grows_peak_more"])

    def test_load(self):
        a = actual("load")
        self.assertTrue(a["first_response_as_expected"])                     # контроль: эталон верен
        self.assertTrue(a["all_match_first"])
        self.assertTrue(a["all_stable"])

    def test_compile(self):
        a = actual("compile")
        self.assertTrue(a["controls_compile"])                               # контроль
        self.assertTrue(a["zio_duplicate_route_silent"])


if __name__ == "__main__":
    unittest.main()
