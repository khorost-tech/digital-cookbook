import json, os, unittest
from pathlib import Path
from contract import Contract
ROOT = Path(__file__).resolve().parents[1]
CONTRACT = Contract(outcomes=("match", "mismatch"), success="match", fields=("kind","variant","probe","outcome","detail","cmd","actual"))
def rows():
    return {r["variant"]:r for r in CONTRACT.read_fixture(ROOT/"fixtures/checks.jsonl")}
class Checks(unittest.TestCase):
    def test_contract_complete(self):
        r = rows()
        expected = json.loads((ROOT/"expected.json").read_text())["checks"]  # набор ключей; значения уточняют revision*
        self.assertEqual(sorted(r), sorted(expected))
        for k, v in r.items():
            self.assertEqual(v["cmd"], "python3 scripts/run-checks.py " + k)
            self.assertEqual(v["outcome"], "match")

    def test_controls(self):
        self.assertEqual(rows()["controls"]["actual"], {'own': 200, 'foreign': 404, 'anonymous': 401})

    def test_authorization_matrix(self):
        self.assertEqual(rows()["authorization_matrix"]["actual"], {'cases': 18, 'mismatches': 0, 'foreign_changes': 0})

    def test_input_allowlist(self):
        self.assertEqual(rows()["input_allowlist"]["actual"], {'extra_fields': 400, 'second_document': 400, 'valid': 200, 'owner_unchanged': True})

    def test_output_allowlist(self):
        self.assertEqual(rows()["output_allowlist"]["actual"], ['id', 'title'])

    def test_pagination(self):
        # у Alice заметок больше предела: страница обрезана до двух, и все две — её
        self.assertEqual(rows()["pagination"]["actual"], {'zero': 400, 'negative': 400, 'over': 400, 'valid': 200, 'owned': 3, 'returned': 2, 'only_own': True})

    def test_body_limit(self):
        self.assertEqual(rows()["body_limit"]["actual"], {'large': 413, 'small': 200})

    def test_inventory(self):
        self.assertEqual(rows()["inventory"]["actual"], {'missing_in_spec': [], 'missing_in_router': [], 'operations': 4})
