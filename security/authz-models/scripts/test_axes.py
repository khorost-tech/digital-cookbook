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
        expected = json.loads((ROOT/"expected.json").read_text())["checks"]  # набор ключей; значения уточняют revision*
        self.assertEqual(sorted(r), sorted(expected))
        for k, v in r.items():
            self.assertEqual(v["cmd"], "python3 scripts/run-checks.py " + k)
            self.assertEqual(v["outcome"], "match")

    def test_controls(self):
        # контроль: свой объект отдан, чужой арендатор — 404, RLS включён, сценариев 9
        self.assertEqual(actual("controls"), {"scenarios": 9, "own": 200, "foreign_tenant": 404, "rls_enabled": True})

    def test_models(self):
        m = actual("models")
        # выбранные наборы правил: роли без владения, шаринга и времени; ABAC без атрибута шаринга;
        # ReBAC без условия на время; ABAC с атрибутом shared_with и ReBAC с условием решают всё
        self.assertEqual(m["rbac"]["wrong"], ["S2", "S4", "S7"])
        self.assertEqual(m["abac"]["wrong"], ["S4"])
        self.assertEqual(m["abac_shared"]["wrong"], [])
        self.assertEqual(m["rebac"]["wrong"], ["S7"])
        self.assertEqual(m["rebac_condition"]["wrong"], [])
        for name, v in m.items():
            self.assertEqual(v["correct"] + len(v["wrong"]), v["of"], name)
            self.assertNotIn("S8", v["wrong"], name)  # default deny у всех
            self.assertNotIn("S9", v["wrong"], name)  # одноимённый отдел другого арендатора
            self.assertTrue(v["unknown_denied"], name)

    def test_enforcement(self):
        e = actual("enforcement")
        # забытая проверка: код и middleware отдают чужого арендатора, RLS — нет
        self.assertEqual(e["handler_only"], {"rows": 6, "foreign_tenant": 3})
        self.assertEqual(e["middleware"], {"editor_rows": 6, "editor_foreign_tenant": 3, "no_role_status": 403})
        self.assertEqual(e["rls"], {"rows": 3, "foreign_tenant": 0, "same_tenant_not_own": 2})

    def test_tenancy(self):
        t = actual("tenancy")
        self.assertEqual((t["owner_no_force"], t["owner_force"]), (6, 3))
        self.assertEqual((t["app_role"], t["missing_setting"], t["bypassrls_role"]), (3, 0, 6))
        # запись: своя строка проходит, строка чужого арендатора отклонена политикой
        self.assertTrue(t["write_own_allowed"] and t["write_foreign_rejected"])
        # настройка уровня сессии переживает запрос в пуле, локальная — нет
        self.assertEqual((t["session_set_leak"], t["local_set_leak"]), (3, 0))

    def test_least_privilege(self):
        self.assertEqual(actual("least_privilege"), {"superuser": False, "bypassrls": False, "owns_table": False})

if __name__ == "__main__":
    unittest.main()
