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

    def test_laziness(self):
        a = actual("laziness")
        self.assertTrue(a["action_runs_jobs"])                              # контроль: счётчик задач видит задачи
        self.assertTrue(a["transformations_lazy"])

    def test_catalyst(self):
        a = actual("catalyst")
        self.assertTrue(a["frame_filter_pushed_and_pruned"])                # контроль: разбор плана находит проталкивание
        self.assertTrue(a["typed_lambda_not_pushed_reads_all"])

    def test_shuffle(self):
        a = actual("shuffle")
        self.assertTrue(a["skewed_join_one_task"])                          # контроль: доля задачи видит перекос
        self.assertTrue(a["partial_aggregation_hides_skew"])
        self.assertTrue(a["same_result"])

    def test_joins(self):
        a = actual("joins")
        self.assertTrue(a["sort_merge_without_broadcast"])                  # контроль: перемешивания считаются
        self.assertTrue(a["broadcast_by_default"])

    def test_cache(self):
        a = actual("cache")
        self.assertTrue(a["plain_scans_parquet_each_action"])               # контроль: метрика скана видит каждое чтение
        self.assertTrue(a["cache_scans_parquet_once"])

    def test_formats(self):
        a = actual("formats")
        self.assertTrue(a["same_sum"])
        self.assertTrue(a["qty_column_under_5_percent"])

    def test_apis(self):
        a = actual("apis")
        self.assertTrue(a["all_stable"])                                    # контроль: медиана устоялась
        self.assertTrue(a["all_full_work"])                                 # контроль: скорость — при полной работе

    def test_pyspark(self):
        a = actual("pyspark")
        self.assertTrue(a["all_full_work"])
        self.assertTrue(a["pickle_udf_5x_scala_udf"])

    def test_python_udf_paths(self):
        a = actual("python_udf_paths")
        self.assertTrue(a["arrow_udf_completes_on_rows"])                   # контроль: тот же UDF без векторного читателя завершается
        self.assertTrue(a["arrow_udf_hangs_on_vectorized_parquet"])

    def test_scala3(self):
        a = actual("scala3")
        self.assertTrue(a["scala37_dataframe_works"])                       # контроль: код и окружение рабочие
        self.assertTrue(a["scala39_no_session"])


if __name__ == "__main__":
    unittest.main()
