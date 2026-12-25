"""Проверки фикстур стенда security/supply-chain: каждая гипотеза — своя проверка.

Без Docker и кластера: читаются только fixtures/*.jsonl. Каждую проверку
роняет своя диверсия (scripts/sabotage.py).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.common import EXPECTED, read  # noqa: E402


class SBOM(unittest.TestCase):
    def setUp(self):
        self.d = read("sbom")

    def test_go_modules_from_stripped_binary(self):
        for v in ("distroless", "debian"):
            r = self.d[v]
            self.assertTrue(r["go_modules_equal"], v)
            self.assertTrue(r["go_modules_match_gomod"], v)
            self.assertEqual(r["go_modules_syft"], r["go_modules_gomod"], v)

    def test_base_image_size(self):
        self.assertLess(self.d["distroless"]["syft_kinds"].get("deb", 0), 10)
        self.assertGreaterEqual(self.d["debian"]["syft_kinds"].get("deb", 0), 50)

    def test_counts(self):
        # ревизия после пробы: пакеты совпадают на образах с Go, на python Syft видит интерпретатор
        self.assertTrue(self.d["distroless"]["counts_equal"])
        self.assertTrue(self.d["debian"]["counts_equal"])
        self.assertEqual(self.d["python"]["syft_components"] - self.d["python"]["trivy_components"], 1)
        self.assertEqual(self.d["python"]["python_generic_only_in_syft"], 1)

    def test_files_in_syft_cyclonedx(self):
        for v, r in self.d.items():
            self.assertGreater(r["syft_file_components"], r["syft_components"], v)

    def test_cyclonedx_equals_spdx(self):
        for v, r in self.d.items():
            self.assertTrue(r["syft_cdx_equals_spdx"], v)


class Scan(unittest.TestCase):
    def setUp(self):
        self.d = read("scan")

    def test_scanners_differ_but_agree(self):
        j = EXPECTED["scan"]["revision_after_probe"]["jaccard_min"]
        for v in ("debian", "python"):
            r = self.d[v]
            self.assertTrue(r["sets_differ"], v)
            self.assertTrue(r["jaccard_at_least_min"], v)
            self.assertGreaterEqual(r["jaccard~"], j, v)
            self.assertLess(r["jaccard~"], 1, v)
            self.assertTrue(r["many_findings"], v)

    def test_distroless_has_few(self):
        self.assertFalse(self.d["distroless"]["many_findings"])

    def test_sbom_scan_equals_image_scan(self):
        for v, r in self.d.items():
            self.assertTrue(r["grype_sbom_equals_image"], v)


class Sign(unittest.TestCase):
    def setUp(self):
        self.d = read("sign")

    def test_signature_bound_to_digest(self):
        r = self.d["key"]
        self.assertTrue(r["by_digest"])
        self.assertTrue(r["by_tag"])
        self.assertTrue(r["tag_moved"])
        self.assertFalse(r["tag_after_move"])
        self.assertTrue(r["digest_after_move"])

    def test_rejections(self):
        r = self.d["key"]
        self.assertFalse(r["other_key"])
        self.assertFalse(r["unsigned"])

    def test_keyless_identity(self):
        r = self.d["keyless"]
        self.assertTrue(r["right_identity_ok"])
        self.assertTrue(r["wrong_identity_rejected"])


class Pinning(unittest.TestCase):
    def setUp(self):
        self.d = read("pinning")

    def test_readonly(self):
        r = self.d["readonly"]
        self.assertTrue(r["readonly_fails"])
        self.assertTrue(r["mod_builds"])
        self.assertTrue(r["mod_rewrote_gomod"])

    def test_checksum(self):
        self.assertTrue(self.d["checksum"]["build_fails"])
        self.assertTrue(self.d["checksum"]["checksum_mismatch"])

    def test_tag_vs_digest(self):
        self.assertTrue(self.d["tag"]["tag_digest_changed"])
        self.assertTrue(self.d["tag"]["old_digest_still_resolves"])


class Provenance(unittest.TestCase):
    def setUp(self):
        self.r = read("provenance")["buildx"]

    def test_attestations(self):
        self.assertTrue(self.r["provenance_v1"])
        self.assertTrue(self.r["sbom_spdx"])

    def test_provenance_pins_inputs(self):
        self.assertTrue(self.r["base_digest_in_provenance"])
        self.assertTrue(self.r["builder_digest_in_provenance"])

    def test_sbom_modules(self):
        self.assertTrue(self.r["sbom_go_modules_match_gomod"])


class Admission(unittest.TestCase):
    def setUp(self):
        self.r = read("admission")["volga"]

    def test_signed_admitted_unsigned_rejected(self):
        self.assertTrue(self.r["admitted_signed"])
        self.assertFalse(self.r["admitted_unsigned"])
        self.assertTrue(self.r["signed_rewritten_to_digest"])

    def test_cosign3_signature_not_seen(self):
        # ревизия после пробы: новый бандл cosign 3 policy-controller 0.13.1 не находит
        self.assertFalse(self.r["admitted_signed_v3"])
        self.assertTrue(self.r["v3_no_sig_tag"])
        self.assertTrue(self.r["v3_rejected_no_signatures"])

    def test_opt_in_namespace_only(self):
        self.assertTrue(self.r["admitted_unsigned_off"])

    def test_moved_tag(self):
        self.assertFalse(self.r["admitted_moved_tag"])
        self.assertTrue(self.r["admitted_signed_digest_after_move"])


class Outcomes(unittest.TestCase):
    def test_all_match(self):
        for axis in ("sbom", "scan", "sign", "pinning", "provenance", "admission"):
            for v, r in read(axis).items():
                self.assertEqual(r["outcome"], "match", (axis, v))


if __name__ == "__main__":
    unittest.main()
