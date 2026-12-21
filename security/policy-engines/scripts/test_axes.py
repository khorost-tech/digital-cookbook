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
        self.assertEqual(actual("controls"), {"corpus": 160, "reference_allow": 20, "opa_server_up": True, "bundle_loaded": True})

    def test_equivalence(self):
        for k, v in actual("equivalence").items():
            self.assertEqual((v["agree"], v["of"]), (160, 160), k)

    def test_latency(self):
        a = actual("latency")
        self.assertTrue(a["libraries_p50_under_200us"])
        self.assertTrue(a["library_faster_than_http"])

    def test_freshness(self):
        a = actual("freshness")
        self.assertTrue(a["bundle_flip_within_poll"] and a["push_flip_within_200ms"] and a["cache_flip_at_ttl"])
        # недоступный источник: PDP отвечает по старым данным; кеш продлевает старое разрешение сверх bundle
        self.assertTrue(a["source_down_serves_stale"] and a["recovers_after_source_back"])
        self.assertTrue(a["bundle_plus_cache_adds_up"])

    def test_failure(self):
        a = actual("failure")
        # fail-closed отклоняет и разрешённое, fail-open пропускает и запрещённое
        self.assertEqual(a["closed"], {"allowed": 0, "legit_denied": 20, "errors": 160})
        self.assertEqual(a["open"], {"allowed": 160, "forbidden_allowed": 140, "errors": 160})
        self.assertTrue(a["hang_bounded_by_timeout"])

    def test_authoring(self):
        a = actual("authoring")
        self.assertEqual(a["rego_typo"], {"compiled": True, "mismatches": 12, "cross_tenant_allowed": 12})
        self.assertFalse(a["rego_typo_schema"]["compiled"])
        self.assertTrue(a["rego_schema_control"]["compiled"])  # схема не отвергает правильную политику
        self.assertFalse(a["cedar_validated_control"]["rejected"])
        self.assertEqual(a["cedar_typo"], {"mismatches": 12, "cross_tenant_allowed": 12, "requests_with_errors": 160})
        self.assertTrue(a["cedar_typo_validated"]["rejected"])
        self.assertEqual(a["casbin_typo"], {"errors": 160, "allowed": 0})

    def test_input_contract(self):
        a = actual("input_contract")
        # схема проверяет политику, а не вход: без tenant OPA и Cedar разрешают
        self.assertEqual((a["cases"], a["opa_schema_compiled_allowed"], a["cedar_allowed"]), (2, 2, 2))
        self.assertEqual((a["cedar_requests_with_errors"], a["casbin_allowed"]), (2, 0))
        # проверка входа в PEP закрывает все 7 неполных запросов, ошибка диагностики Cedar — оба по tenant
        self.assertEqual((a["missing_attribute_cases"], a["pep_validated_allowed"], a["cedar_errors_fail_closed_allowed"]), (7, 0, 0))
        # положительный контроль: полный разрешённый запрос проходит — PEP не «отказывает всем»
        self.assertEqual(a["complete_request_allowed"], {"opa_validated_pep": True, "cedar_pep": True})

if __name__ == "__main__":
    unittest.main()
