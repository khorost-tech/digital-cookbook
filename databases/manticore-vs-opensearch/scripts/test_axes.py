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

    def test_comparability(self):
        a = actual("comparability")
        self.assertTrue(a["default_share_in_range"])
        self.assertTrue(a["reconciled_above_99"])

    def test_morphology(self):
        a = actual("morphology")
        self.assertTrue(a["libstemmer_stop_matches_reference"])              # контроль: настройка сопоставима
        self.assertTrue(a["plain_finds_less"])

    def test_latency(self):
        a = actual("latency")
        self.assertTrue(a["counts_match_all_queries"])                       # контроль: одинаковая работа
        self.assertTrue(a["one_segment_both"])

    def test_ranking(self):
        a = actual("ranking")
        self.assertTrue(a["bm25f_frequent_high"])                            # контроль: приближение возможно
        self.assertTrue(a["default_frequent_low"])

    def test_resources(self):
        a = actual("resources")
        self.assertTrue(a["small_heap_answers"])                             # контроль: малая куча работает
        self.assertTrue(a["manticore_lower_than_small_heap"])

    def test_query_model(self):
        a = actual("query_model")
        self.assertTrue(a["mysql_matches_http"])
        self.assertTrue(a["both_have_basics"])                               # контроль: проверки вообще работают
        self.assertTrue(a["json_lacks_nested_and_sub_agg"])

    def test_durability(self):
        a = actual("durability")
        self.assertTrue(a["writes_were_interrupted"])                        # контроль: сбой действительно был под записью
        self.assertTrue(a["manticore_keeps_acked"])
        self.assertTrue(a["opensearch_keeps_acked"])

if __name__ == "__main__":
    unittest.main()
