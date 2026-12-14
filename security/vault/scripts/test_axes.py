"""Проверки фикстур стенда security/vault: каждая гипотеза — своя проверка.

Без Docker и кластера: читаются только fixtures/*.jsonl. Каждую проверку
роняет своя диверсия (scripts/sabotage.py).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.common import EXPECTED, read  # noqa: E402


class Leaks(unittest.TestCase):
    def setUp(self):
        self.r = read("leaks")["docker"]

    def test_env_leaks(self):
        self.assertTrue(self.r["env_in_inspect"])
        self.assertTrue(self.r["env_inherited_by_child"])
        self.assertTrue(self.r["env_in_proc_environ"])

    def test_deleted_file_stays_in_layer(self):
        self.assertFalse(self.r["layer_final_fs_has_file"])
        self.assertGreaterEqual(self.r["layer_count_with_secret"], 1)
        self.assertTrue(self.r["history_shows_copy"])

    def test_tmpfs_does_not_leak(self):
        self.assertTrue(self.r["tmpfs_readable"])
        self.assertFalse(self.r["tmpfs_in_inspect"])
        self.assertEqual(self.r["tmpfs_layers_in_image"], 0)


class KV(unittest.TestCase):
    def setUp(self):
        self.r = read("kv")["versions"]

    def test_versions_and_cas(self):
        self.assertTrue(self.r["version1_read"])
        self.assertTrue(self.r["cas_rejected"])

    def test_delete_is_soft_destroy_is_not(self):
        self.assertTrue(self.r["deleted_read_empty"])
        self.assertTrue(self.r["undelete_restores"])
        self.assertTrue(self.r["destroyed_unreadable"])

    def test_max_versions(self):
        self.assertTrue(self.r["oldest_pruned"])
        self.assertEqual(self.r["versions_kept"], [2, 3, 4])


class Dynamic(unittest.TestCase):
    def setUp(self):
        self.d = read("dynamic")

    def test_lease_lifecycle(self):
        for v, r in self.d.items():
            if v == "nogrant" or v.startswith("emergency"):
                continue
            self.assertTrue(r["distinct_users"], v)
            self.assertEqual(r["lease_ttl"], 20, v)
            self.assertEqual(r["renew1_ttl"], 20, v)
            self.assertTrue(r["renew_capped"], v)
            self.assertTrue(r["new_login_rejected"], v)
            self.assertTrue(r["role_dropped"], v)

    def test_default_revocation_keeps_session(self):
        r = self.d["default"]
        self.assertTrue(r["open_conn_alive"])
        self.assertFalse(r["open_query_ok"])
        self.assertIn("permission denied", r["open_query_error~"])

    def test_terminate_kills_session(self):
        r = self.d["terminate"]
        self.assertFalse(r["open_conn_alive"])
        self.assertIn("terminating connection", r["open_conn_error~"])

    def test_restricted_account_full_cycle(self):
        # без суперпользователя: CREATEROLE + GRANT OPTION на orders + pg_signal_backend
        r = self.d["restricted"]
        self.assertTrue(r["distinct_users"] and r["first_query_ok"] and r["new_login_rejected"] and r["role_dropped"])
        self.assertFalse(r["open_conn_alive"])

    def test_emergency_revoke_cuts_pool(self):
        # аварийный отзыв задолго до VALID UNTIL: после отзыва ни одного успешного запроса
        for v in ("emergency", "emergency_soft"):
            r = self.d[v]
            self.assertTrue(r["before_ok"], v)
            self.assertEqual(r["before_errors"], 0, v)
            self.assertEqual(r["after_ok"], 0, v)
            self.assertTrue(r["new_connect_rejected"] and r["role_dropped"], v)
            self.assertTrue(r["revoked_long_before_valid_until"], v)
            self.assertTrue(r["revoke_sync"], v)
        self.assertIn("соединение разорвано", self.d["emergency"]["after_error_classes"])
        self.assertEqual(self.d["emergency_soft"]["after_error_classes"], ["permission denied"])

    def test_createrole_alone_cannot_grant(self):
        r = self.d["nogrant"]
        self.assertTrue(r["creds_rejected"])
        self.assertTrue(r["permission_denied_on_orders"])
        self.assertEqual(r["roles_left"], 0)


class Transit(unittest.TestCase):
    def setUp(self):
        self.r = read("transit")["keys"]

    def test_versions(self):
        self.assertEqual((self.r["v1_prefix"], self.r["v2_prefix"]), ("vault:v1", "vault:v2"))
        self.assertTrue(self.r["old_decrypts"])

    def test_rewrap_and_min_version(self):
        self.assertEqual(self.r["rewrap_prefix"], "vault:v2")
        self.assertTrue(self.r["rewrap_decrypts"])
        self.assertTrue(self.r["min_version_rejects"])

    def test_not_exportable(self):
        self.assertTrue(self.r["export_rejected"])


class AppRole(unittest.TestCase):
    def setUp(self):
        self.r = read("approle")["roles"]

    def test_single_use_secret(self):
        self.assertTrue(self.r["first_login_ok"])
        self.assertTrue(self.r["second_login_rejected"])
        self.assertTrue(self.r["role_id_only_rejected"])

    def test_token_ttl_capped(self):
        self.assertEqual(self.r["token_ttl"], 10)
        self.assertTrue(self.r["renew_capped"])

    def test_expired_secret_id_window(self):
        # ревизия после пробы: пускает дольше TTL, отказ — в пределах окна уборки
        self.assertTrue(self.r["expired_secret_usable_past_ttl"])
        self.assertTrue(self.r["expired_secret_rejected_in_window"])
        self.assertLessEqual(self.r["secret_first_reject_s~"], 10 + EXPECTED["approle"]["revision_after_probe"]["reject_within_s"])


class K8sAuth(unittest.TestCase):
    def setUp(self):
        self.r = read("k8sauth")["volga"]

    def test_bound_service_account(self):
        self.assertEqual(self.r["app"], {"kubernetes": True, "jwt": True})
        self.assertEqual(self.r["intruder"], {"kubernetes": False, "jwt": False})

    def test_deleted_service_account(self):
        self.assertTrue(self.r["kubernetes_rejects_after_delete"])
        self.assertTrue(self.r["jwt_accepts_whole_window"])
        self.assertEqual(self.r["app_after_sa_deleted"], {"kubernetes": False, "jwt": True})
        self.assertLessEqual(self.r["kubernetes_first_reject_s~"], EXPECTED["k8sauth"]["revision_after_probe"]["reject_within_s"])


class Agent(unittest.TestCase):
    def setUp(self):
        self.r = read("agent")["approle"]

    def test_read_once_breaks(self):
        self.assertTrue(self.r["once_failed"])

    def test_reread_survives_rotation(self):
        self.assertEqual(self.r["reread_errors"], 0)
        self.assertTrue(self.r["reread_users_ge_2"])


class Outcomes(unittest.TestCase):
    def test_all_match(self):
        for axis in ("leaks", "kv", "dynamic", "transit", "approle", "k8sauth", "agent"):
            for v, r in read(axis).items():
                self.assertEqual(r["outcome"], "match", (axis, v))


if __name__ == "__main__":
    unittest.main()
