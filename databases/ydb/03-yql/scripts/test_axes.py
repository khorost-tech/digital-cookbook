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
        expected = dict(hyp["checks"])  # набор ключей — исходные проверки и добавленные пересмотрами revision*
        for k in sorted(k for k in hyp if k.startswith("revision")):
            expected.update(hyp[k].get("checks", {}))
        self.assertEqual(sorted(r), sorted(expected))
        for k, v in r.items():
            self.assertEqual(v["cmd"], "python3 scripts/run-checks.py " + k)
            self.assertEqual(v["outcome"], "match")

    def test_typing_compile(self):
        a = actual("typing_compile")
        self.assertTrue(a["fitting_literal_accepted"])                       # контроль: таблица принимает запись
        self.assertTrue(a["literal_string_into_utf8_accepted"])
        self.assertTrue(a["script_rejected_whole"])
        self.assertTrue(a["earlier_upsert_not_applied"])
        self.assertTrue(a["computed_utf8_into_utf8_accepted"])                # контроль: вычисленная Utf8 принимается
        self.assertTrue(a["invalid_utf8_literal_rejected"])

    def test_typing_runtime(self):
        a = actual("typing_runtime")
        self.assertTrue(a["is_null_finds"])                                  # контроль: строка с NULL есть
        self.assertTrue(a["eq_null_finds_nothing"])
        self.assertTrue(a["failed_casts_null"])

    def test_implicit_casts(self):
        a = actual("implicit_casts")
        self.assertTrue(a["unsigned_literal_correct"])                       # контроль: значение в колонке верное
        self.assertTrue(a["mixed_sign_goes_negative"])

    def test_plans(self):
        a = actual("plans")
        self.assertTrue(a["point_one_row_one_partition"])                    # контроль: статистика видит одну строку
        self.assertTrue(a["full_scan_reads_all"])

    def test_index_read(self):
        a = actual("index_read")
        self.assertTrue(a["function_loses_index"])                           # контроль: без индекса — полный скан
        self.assertTrue(a["index_chosen_without_view"])
        self.assertTrue(a["covering_reads_only_index"])
        self.assertEqual(a["stage_chain"][1], "TableLookup")                 # ключи из индекса уходят в поиск по таблице

    def test_index_write(self):
        a = actual("index_write")
        self.assertTrue(a["sync_planned"])                                   # контроль: счётчик видит запланированные
        self.assertTrue(a["plain_not_planned"])
        self.assertTrue(a["async_readable_stale_ro"])                        # контроль: асинхронный индекс работает

    def test_joins(self):
        a = actual("joins")
        self.assertTrue(a["column_join_full_scan"])                          # контроль: статистика видит полный скан
        self.assertTrue(a["key_join_reads_few"])
        self.assertLess(a["matches"][0], a["matches"][1])                    # отношения разные: id уникален, score — нет

if __name__ == "__main__":
    unittest.main()
