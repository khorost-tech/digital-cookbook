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

    def test_sbt_server(self):
        a = actual("sbt_server")
        self.assertTrue(a["clean_compiles_both"])                     # контроль: разбор вывода видит компиляцию
        self.assertTrue(a["client_5x_faster_than_batch"])

    def test_zinc(self):
        a = actual("zinc")
        self.assertTrue(a["body_change_domain_only"])                 # контроль: правка видна, а web не тронут
        self.assertTrue(a["inline_body_recompiles_caller"])

    def test_cross(self):
        a = actual("cross")
        self.assertTrue(a["scala213_over_37_works"])                  # контроль: тот же код на 3.7.4 работает
        self.assertTrue(a["scala213_over_39_rejected_by_sbt"])
        self.assertTrue(a["single_suffix_works"])                     # контроль: circe с одним суффиксом работает
        self.assertTrue(a["mixed_suffixes_rejected"])

    def test_fat_jar(self):
        a = actual("fat_jar")
        self.assertTrue(a["careful_all_work"])                        # контроль: тот же код из fat-jar работает
        self.assertTrue(a["naive_pekko_fails_at_runtime"])

    def test_native(self):
        a = actual("native")
        self.assertTrue(a["agent_metadata_fixes_both"])               # контроль: с метаданными зонды работают
        self.assertTrue(a["pekko_needs_metadata"])

    def test_startup(self):
        a = actual("startup")
        self.assertTrue(a["all_valid"])                               # контроль: каждый ответ проверен
        self.assertTrue(a["native_under_0_25_jvm"])

    def test_unsafe(self):
        a = actual("unsafe")
        self.assertTrue(a["own_scala39_code_survives_deny"])          # контроль: deny сам по себе не роняет JVM
        self.assertTrue(a["deny_breaks_library_stacks"])

    def test_images(self):
        a = actual("images")
        self.assertTrue(a["all_images_serve"])                        # контроль: образы рабочие
        self.assertTrue(a["layers_identical_with_rewrite_timestamp"])


if __name__ == "__main__":
    unittest.main()
