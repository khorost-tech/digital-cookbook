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

    def test_layout(self):
        a = actual("layout")
        self.assertTrue(a["every_column_all_rows"])                          # контроль: одна копия всех строк
        self.assertTrue(a["key_barely_compressed"])                          # контроль: уникальный ключ не сжимается
        self.assertTrue(a["column_smaller_than_row"])
        self.assertTrue(a["portion_holds_every_column"])                     # порция — строки со всеми колонками

    def test_plans(self):
        a = actual("plans")
        self.assertTrue(a["row_point_lookup"])                               # контроль: в row точечный поиск есть
        self.assertTrue(a["column_filter_pushdown"])
        self.assertTrue(a["row_filter_not_pushed"])

    def test_reads(self):
        a = actual("reads")
        self.assertTrue(a["same_results"])                                   # контроль: одна и та же аналитика
        self.assertTrue(a["row_filter_reads_all"])
        self.assertTrue(a["column_filter_reads_matches"])

    def test_writes(self):
        a = actual("writes")
        self.assertTrue(a["row_single_not_planned"])                         # контроль: счётчик не считает всё подряд
        self.assertTrue(a["column_single_planned"])
        self.assertTrue(a["column_batch_one_tx"])
        self.assertTrue(a["single_inserted_one_row_each"])                   # атрибуция: каждая порция — одна запись
        self.assertTrue(a["batch_inserted_per_shard"])

    def test_htap_limits(self):
        a = actual("htap_limits")
        self.assertTrue(a["mixed_read_allowed"])                             # контроль: обе таблицы доступны
        self.assertTrue(a["bloom_index_accepted"])                           # контроль: ALTER на column работает
        self.assertTrue(a["mixed_write_rejected"])

if __name__ == "__main__":
    unittest.main()
