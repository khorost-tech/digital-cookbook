import json, os, unittest
from pathlib import Path
from contract import Contract
ROOT = Path(__file__).resolve().parents[1]
CONTRACT = Contract(outcomes=("match", "mismatch"), success="match", fields=("kind","variant","probe","outcome","detail","cmd","actual"))
def rows():
    return {r["variant"]:r for r in CONTRACT.read_fixture(ROOT/"fixtures/checks.jsonl")}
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

    def test_controls(self):
        self.assertEqual(actual("controls"), {"spicedb_up": True, "openfga_up": True, "checks": 30, "reference_allow": 12})

    def test_model(self):
        a = actual("model")
        self.assertEqual(a["spicedb"], {"agree": 30, "of": 30})
        self.assertEqual(a["openfga"], {"agree": 30, "of": 30})

    def test_lookup(self):
        a = actual("lookup")
        # обратный индекс отдаёт то же множество, что перебор проверок
        self.assertEqual((a["spicedb_lookup"], a["openfga_list_objects"], a["check_all_allowed"]), (200, 200, 200))
        self.assertTrue(a["same_set"] and a["lookup_faster_than_check_all"])

    def test_consistency(self):
        a = actual("consistency")
        # квантованная ревизия отдаёт отозванное; ZedToken и полная согласованность — нет
        self.assertTrue(a["minimize_latency_stale_at_least_half"])
        self.assertEqual((a["at_least_as_fresh_stale"], a["fully_consistent_stale"], a["openfga_minimize_latency_stale"]), (0, 0, 0))
        # new enemy целиком: новая версия после отзыва попадает к читателю без токена и не попадает с ним
        self.assertTrue(a["new_content_leaked_minimize_at_least_half"])
        self.assertEqual(a["new_content_leaked_with_stored_token"], 0)

    def test_group_removal(self):
        a = actual("group_removal")
        self.assertEqual((a["trials"], a["documents_before"]), (3, 2000))
        self.assertTrue(a["minimize_latency_stale_at_least_two"])
        self.assertEqual(a["with_token_documents"], 0)

    def test_materialization(self):
        a = actual("materialization")
        self.assertEqual((a["tuples"], a["materialized_view_entries"]), (2162, 102200))
        self.assertEqual((a["add_member_tuples"], a["add_member_view_entries"], a["new_member_lookup"]), (1, 2000, 2000))

if __name__ == "__main__":
    unittest.main()
