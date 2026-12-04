import json, unittest
from pathlib import Path
from contract import Contract
ROOT = Path(__file__).resolve().parents[1]
CONTRACT = Contract(outcomes=("match", "mismatch"), success="match", fields=("kind", "variant", "probe", "outcome", "detail", "cmd", "actual"))
GW = {"envoy", "kong", "traefik", "apisix", "angie"}
GATEWAYS = GW - {"angie"}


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
        self.assertTrue(a["ready"])
        self.assertEqual(set(a["public_status"].values()), {200})
        self.assertEqual(set(a["prefix_stripped"].values()), {True})

    def test_routing(self):
        a = actual("routing")
        self.assertEqual(set(a), GW)
        for g in GW:
            self.assertFalse(a[g]["unknown_reached_service"])               # неизвестный путь отвечает сам шлюз

    def test_auth(self):
        a = actual("auth")
        for g in GATEWAYS:
            self.assertEqual(a[g]["valid"], 200)                             # верный токен проходит
            for k in ("none", "bad_signature", "expired"):
                self.assertEqual(a[g][k], 401)
        self.assertEqual({a["angie"][k] for k in ("none", "bad_signature", "expired", "valid")}, {200})  # контроль: проверка отключена
        self.assertFalse(a["traefik"]["auth_service_down_reached_service"])  # отказ проверки не пропускает запрос
        self.assertEqual(a["traefik"]["nan_exp"], 401)                        # исправленный сервис отклоняет NaN
        self.assertEqual(a["traefik"]["infinite_exp"], 401)
        self.assertEqual(a["traefik"]["huge_exp"], 401)                       # огромное целое — отказ, а не исключение
        self.assertEqual(a["traefik"]["huge_nbf"], 401)

    def test_spoofing(self):
        a = actual("spoofing")
        self.assertTrue(a["angie"]["spoof_reaches_service_public"])          # контроль детектора: подделка видна
        for g in GW:
            self.assertTrue(a[g]["other_header_reaches_service_public"])     # посторонние заголовки не срезает никто
        self.assertIn(False, [a[g]["spoof_reaches_service_protected"] for g in GW])
        self.assertTrue(a["angie"]["native_identity_spoof_reaches_public"])  # контроль детектора X-Consumer-*
        self.assertTrue(a["kong"]["kong_hardened_consumer_kept"])            # верный порядок не стирает личность шлюза
        self.assertFalse(a["kong"]["kong_hardened_wrong_consumer_kept"])     # контроль: ошибка порядка видна

    def test_rate_limit(self):
        a = actual("rate_limit")
        for g in GW:
            self.assertTrue(a[g]["rejects_some"])                            # лимит срабатывает везде

    def test_upstream(self):
        a = actual("upstream")
        for g in GW:
            self.assertIn(a[g]["down_status"], (502, 503))
        self.assertTrue(a["angie"]["drip_completed_over_60s"])                # контроль: долгий ответ с короткими паузами проходит
        self.assertEqual(a["angie"]["drip_bytes"], 8)

    def test_forwarded(self):
        a = actual("forwarded")
        self.assertEqual(set(a), GW)

if __name__ == "__main__":
    unittest.main()
