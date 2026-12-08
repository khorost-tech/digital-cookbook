"""Проверки фикстур стенда security/mtls: каждая гипотеза — своя проверка.

Без Docker и кластера: читаются только fixtures/*.jsonl. Каждую проверку
роняет своя диверсия (scripts/sabotage.py).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.common import read  # noqa: E402

UNTRUSTED = ("none", "foreign", "expired")


class Identity(unittest.TestCase):
    def setUp(self):
        self.d = read("identity")

    def test_control(self):
        c = self.d["control"]
        self.assertTrue(c["control_ok"])
        self.assertEqual(c["results"]["orders"], "accepted")
        self.assertNotEqual(c["results"]["none"], "accepted")

    def test_untrusted_rejected_everywhere(self):
        for v in ("go-chain", "go-san", "java-chain", "java-san"):
            self.assertTrue(self.d[v]["untrusted_rejected"], v)
            for c in UNTRUSTED:
                self.assertNotEqual(self.d[v]["results"][c], "accepted", (v, c))

    def test_orders_accepted_everywhere(self):
        for v in ("go-chain", "go-san", "java-chain", "java-san"):
            self.assertTrue(self.d[v]["orders_accepted"], v)

    def test_chain_only_lets_other_service_in(self):
        # главное: цепочка не знает, КТО пришёл — billing пускается туда, где ждут orders
        for v in ("go-chain", "java-chain"):
            self.assertTrue(self.d[v]["billing_accepted"], v)

    def test_san_check_rejects_other_service(self):
        for v in ("go-san", "java-san"):
            self.assertFalse(self.d[v]["billing_accepted"], v)

    def test_where_identity_is_rejected(self):
        # Go режет в рукопожатии (alert), Java — в обработчике (HTTP 403)
        self.assertTrue(self.d["go-san"]["results"]["billing"].startswith("alert-"))
        self.assertEqual(self.d["java-san"]["results"]["billing"], "http-403")

    def test_outcomes(self):
        for v, r in self.d.items():
            self.assertEqual(r["outcome"], "match", v)


class Revocation(unittest.TestCase):
    def setUp(self):
        self.d = read("revocation")

    def test_default_accepts_revoked(self):
        for k in ("go", "java"):
            r = self.d[k + "-default"]
            self.assertTrue(r["revoked_accepted"], k)
            self.assertTrue(r["orders_accepted"], k)

    def test_crl_rejects_only_revoked(self):
        for k in ("go", "java"):
            r = self.d[k + "-crl"]
            self.assertFalse(r["revoked_accepted"], k)
            self.assertTrue(r["orders_accepted"], k)

    def test_stale_crl_rejects_everyone(self):
        for k in ("go", "java"):
            r = self.d[k + "-crl-stale"]
            self.assertFalse(r["revoked_accepted"], k)
            self.assertFalse(r["orders_accepted"], k)

    def test_outcomes(self):
        for v, r in self.d.items():
            self.assertEqual(r["outcome"], "match", v)


class Rotation(unittest.TestCase):
    def setUp(self):
        self.d = read("rotation")

    def test_static_breaks_after_expiry(self):
        for v in ("go-static", "java-static"):
            r = self.d[v]
            self.assertTrue(r["had_errors"], v)
            self.assertFalse(r["switched"], v)
            # ошибки начинаются не раньше, чем истёк v1 (20 с от выпуска, нагрузка стартует позже)
            self.assertGreater(r["first_error_ms~"], 10000, v)

    def test_reload_switches_without_errors(self):
        for v in ("go-reload", "java-reload", "go-reload-torn-keep"):
            r = self.d[v]
            self.assertFalse(r["had_errors"], v)
            self.assertTrue(r["switched"], v)

    def test_naive_reload_breaks_on_torn_write(self):
        r = self.d["go-reload-torn-naive"]
        self.assertTrue(r["had_errors"])
        self.assertTrue(r["switched"])
        # ошибки — только в окне замены (5 с + 0,5 с паузы), не после
        self.assertLess(r["last_error_ms~"], 7000)

    def test_outcomes(self):
        for v, r in self.d.items():
            self.assertEqual(r["outcome"], "match", v)


class Stream(unittest.TestCase):
    def setUp(self):
        self.d = read("stream")

    def test_open_connection_outlives_client_cert(self):
        # сертификат проверяется только на рукопожатии: stream и Check по открытому
        # соединению идут после истечения, новое соединение отклонено
        r = self.d["noage"]
        self.assertTrue(r["stream_full"])
        self.assertGreaterEqual(r["ticks_after_expiry~"], 45)
        self.assertEqual(r["checks_fail~"], 0)
        self.assertGreaterEqual(r["checks_ok_after_expiry~"], 20)
        self.assertFalse(r["fresh_conn_ok"])
        self.assertTrue(r["expired_seen"])

    def test_max_age_alone_keeps_stream(self):
        # GOAWAY без Grace: новые вызовы идут в новое соединение и упираются в
        # истёкший сертификат, а открытый stream живёт до конца опроса
        r = self.d["age"]
        self.assertTrue(r["goaway_in_window"])
        self.assertTrue(r["stream_full"])
        self.assertGreaterEqual(r["checks_ok_after_expiry~"], 2)
        self.assertTrue(r["expired_seen"])

    def test_grace_cuts_stream(self):
        for v in ("age-grace", "age-grace-valid"):
            r = self.d[v]
            self.assertTrue(r["stream_cut_in_window"], v)
            self.assertLessEqual(r["last_tick_s~"], 16.5, v)
            self.assertLessEqual(r["server_conn_lifetime_s~"], 17.5, v)
        self.assertTrue(self.d["age-grace"]["goaway_in_window"])

    def test_valid_cert_control(self):
        # обрыв stream — от предела жизни соединения, отказы Check — от истёкшего сертификата
        r = self.d["age-grace-valid"]
        self.assertEqual(r["checks_fail~"], 0)
        self.assertTrue(r["fresh_conn_ok"])

    def test_outcomes(self):
        for v, r in self.d.items():
            self.assertEqual(r["outcome"], "match", v)


class CertManager(unittest.TestCase):
    def setUp(self):
        self.r = read("certmanager")["renewal"]

    def test_renewed_on_schedule(self):
        self.assertTrue(self.r["renewed_on_time"])
        self.assertTrue(self.r["key_changed"])

    def test_file_lag_bounded(self):
        self.assertTrue(self.r["file_lag_within_150s"])

    def test_static_keeps_old_reload_switches(self):
        self.assertTrue(self.r["static_kept_old"])
        self.assertTrue(self.r["reload_switched"])
        self.assertEqual(self.r["reload_errors"], 0)

    def test_uri_san(self):
        self.assertTrue(self.r["uri_san_ok"])

    def test_outcome(self):
        self.assertEqual(self.r["outcome"], "match")


if __name__ == "__main__":
    unittest.main()
