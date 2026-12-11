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

    def test_control(self):
        a = actual("control")                                                # данные загружены целиком — делению есть что делить
        self.assertTrue(a["rows_loaded_split_on"])
        self.assertTrue(a["rows_loaded_split_off"])

    def test_tablets(self):
        a = actual("tablets")
        self.assertTrue(a["tablet_per_partition_4"])
        self.assertTrue(a["one_partition"])                                  # контроль: без UNIFORM_PARTITIONS — одна

    def test_restart(self):
        self.assertTrue(actual("restart")["same_tablet_ids"])

    def test_split(self):
        a = actual("split")
        self.assertEqual(a["split_off_partitions"], 1)                       # контроль: без автоделения не делится
        self.assertTrue(a["every_partition_under_threshold"])

    def test_storage(self):
        self.assertGreater(actual("storage")["pdisks"], 0)

    def test_geometry(self):
        self.assertEqual(actual("geometry")["pdisks"], 9)
        self.assertTrue(actual("geometry")["zone_is_realm_in_every_group"])   # изолируется целое кольцо, а не домены в разных

    def test_disaggregation(self):
        a = actual("disaggregation")
        self.assertTrue(a["rows_intact"])                                    # данные пережили потерю вычислительного узла
        self.assertTrue(a["same_tablets_after_node_loss"])
        self.assertTrue(a["dead_node_tablets_moved"])
        self.assertTrue(a["other_tablets_stayed"])

    def test_az_loss(self):
        a = actual("az_loss")
        self.assertTrue(a["isolation_blocks_zone_traffic"])                  # контроль: политика действительно режет трафик зоны
        self.assertTrue(a["traffic_outside_zone_open"])                      # и только его
        self.assertTrue(a["isolation_lasted_full_period"])
        self.assertTrue(a["zone_down_until_release"])                        # контроль: зона недоступна всё время изоляции
        self.assertTrue(a["other_vdisks_ready_throughout"])                  # и отказала только она
        self.assertTrue(a["observation_gaps_within_10s"])                    # «неготовы всё время» не держится на пропусках опросов
        self.assertTrue(a["ack_gaps_within_10s"])                            # записи идут всю деградацию, а не однажды
        self.assertTrue(a["acked_writes_present"])                           # подтверждённое не теряется

if __name__ == "__main__":
    unittest.main()
