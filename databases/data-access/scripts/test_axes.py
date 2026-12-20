import json, unittest
from pathlib import Path
from contract import Contract
ROOT = Path(__file__).resolve().parents[1]
CONTRACT = Contract(outcomes=("match", "mismatch"), success="match", fields=("kind", "variant", "probe", "outcome", "detail", "cmd", "actual"))
RAW = {"go-pgx", "java-jdbc", "cs-dapper", "py-psycopg", "node-pg"}
ORM = {"go-gorm", "java-hibernate", "cs-efcore", "py-sqlalchemy", "node-prisma"}
def rows():
    return {r["variant"]: r for r in CONTRACT.read_fixture(ROOT/"fixtures/checks.jsonl")}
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

    def test_control(self):
        a = actual("control")
        self.assertEqual(set(a["probe_statements"].values()), {2})            # счётчик: прогрев вне маркеров не считается
        self.assertEqual(set(a["probe_statements"]), RAW | ORM)
        self.assertEqual(set(a["list_authors"].values()), {7})                  # тёзки не слились, автор без книг на месте
        self.assertEqual(set(a["list_books_total"].values()), {18})
        self.assertTrue(a["list_digest_matches_seed"])

    def test_list(self):
        a = actual("list")
        self.assertEqual({a["statements"][x] for x in RAW}, {1})               # сырой SQL — один LEFT JOIN
        self.assertTrue(all(1 <= a["statements"][x] <= 2 for x in ORM))        # явная загрузка — без N+1
        self.assertLess(a["hibernate_inner_join_fetch_authors"], 7)             # внутренний join fetch теряет автора без книг

    def test_naive(self):
        a = actual("naive")
        self.assertEqual(set(a["statements"]), ORM)
        self.assertTrue(any(a["statements"][x] == 8 and a["books_total"][x] == 18 for x in ORM))  # N+1: 1 + 7 авторов
        self.assertTrue(any(a["books_total"][x] == 0 for x in ORM))             # связь молча пустая
        self.assertTrue(a["prisma_compile_error"].startswith("TS"))

    def test_update(self):
        a = actual("update")
        self.assertIn(1, a["set_columns"].values())                             # только изменённое поле
        self.assertTrue(any(v > 1 for v in a["set_columns"].values()))          # все поля сущности
        self.assertEqual(set(a["after_ok"].values()), {True})                   # и итоговая строка верна
        self.assertEqual(a["gorm_update_column_set_columns"], 1)

    def test_concurrency(self):
        a = actual("concurrency")
        self.assertIn(False, a["lost_update_name_kept"].values())               # потерянное обновление воспроизведено
        self.assertIn(True, a["lost_update_name_kept"].values())                # и не у всех
        self.assertEqual(set(a["lost_update_bio_kept"].values()), {True})
        self.assertTrue(a["classifier_controls_ok"])                            # посторонняя ошибка не сходит за конфликт
        for x in ORM:                                                           # конфликт версии — только там, где версия есть
            self.assertEqual(a["version_conflict_detected"][x] is None, not a["version_supported"][x])
            if a["version_supported"][x]:
                self.assertTrue(a["connection_error_not_conflict"][x])          # отрицательный контроль с ошибкой соединения

    def test_batch(self):
        a = actual("batch")
        self.assertIn(2, {a["persisted"][x] for x in RAW})                      # частичная запись в autocommit
        self.assertEqual({a["persisted"][x] for x in ORM}, {0})
        self.assertEqual(set(a["ok_persisted"].values()), {3})                  # контроль: без дубликата пишется всё
        self.assertEqual({v["persisted"] for v in a["batch_tx"].values()}, {0})  # явная транзакция в сыром SQL — всё или ничего
        self.assertEqual({v["explicit_begin"] for v in a["batch_tx"].values()}, {True})
        self.assertEqual({(v["persisted"], v["insert_statements"], v["explicit_begin"]) for v in a["batch_multirow"].values()}, {(0, 1, False)})
        self.assertEqual(a["begin_controls"], {"batch_foreign_begin": False, "batch_tx_before_marker": True})  # BEGIN — по соединению
        self.assertTrue(all(a["error_code"].values()))

    def test_untyped(self):
        a = actual("untyped")
        self.assertEqual(a["big_type"]["node-pg"], "string")
        self.assertGreater(len({v for v in a["amount_type"].values() if v}), 3)
        self.assertTrue(all(v in (True, None) for v in a["big_exact"].values()))

if __name__ == "__main__":
    unittest.main()
