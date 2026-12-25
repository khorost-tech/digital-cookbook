"""Реестр диверсий стенда security/supply-chain: каждая проверка обязана краснеть от своей поломки.

Прогон: копия стенда во временном каталоге. Сначала контрольная копия без
диверсий: её набор обязан пройти; иначе «покраснело» у диверсий ничего не
значит. Затем каждая диверсия по одной: применить замену текста, прогнать
набор, ожидать провал. Неприменившаяся диверсия — проваленная проверка, а не
пропуск.

    python3 scripts/sabotage.py            → по строке на диверсию, код 0 — все сработали

Пока ставится маркер (STAND_MARKER_PENDING=1), диверсии, нацеленные на сам
маркер, пропускаются и называются отдельно.
"""

import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (имя, файл относительно стенда, было, стало). «Было» с приставкой re: —
# регулярное выражение, заменяется первое совпадение.
SABOTAGES = [
    ("модули Go у Syft и Trivy разошлись", "fixtures/sbom.jsonl", r're:("variant": "distroless".*?"go_modules_equal": )true', r'\g<1>false'),
    ("модули бинарника не совпали с go.mod", "fixtures/sbom.jsonl", r're:("variant": "debian".*?"go_modules_match_gomod": )true', r'\g<1>false'),
    ("distroless оброс пакетами", "fixtures/sbom.jsonl", r're:("variant": "distroless".*?"syft_kinds": \{"deb": )\d+', r'\g<1>40'),
    ("счёт пакетов на Go-образе разошёлся", "fixtures/sbom.jsonl", r're:("variant": "debian".*?"counts_equal": )true', r'\g<1>false'),
    ("Syft не нашёл интерпретатор python", "fixtures/sbom.jsonl", r're:("variant": "python".*?"python_generic_only_in_syft": )1', r'\g<1>0'),
    ("CycloneDX и SPDX разошлись", "fixtures/sbom.jsonl", r're:("syft_cdx_equals_spdx": )true', r'\g<1>false'),
    ("сканеры совпали полностью", "fixtures/scan.jsonl", r're:("variant": "debian".*?"sets_differ": )true', r'\g<1>false'),
    ("сканеры сошлись хуже порога", "fixtures/scan.jsonl", r're:("variant": "python".*?"jaccard~": )[\d.]+', r'\g<1>0.5'),
    ("Grype по SBOM не равен Grype по образу", "fixtures/scan.jsonl", r're:("grype_sbom_equals_image": )true', r'\g<1>false'),
    ("у distroless много находок", "fixtures/scan.jsonl", r're:("variant": "distroless".*?"many_findings": )false', r'\g<1>true'),
    ("подпись по дайджесту не прошла", "fixtures/sign.jsonl", r're:("by_digest": )true', r'\g<1>false'),
    ("перезаписанный тег прошёл проверку", "fixtures/sign.jsonl", r're:("tag_after_move": )false', r'\g<1>true'),
    ("старый дайджест после перезаписи не прошёл", "fixtures/sign.jsonl", r're:("digest_after_move": )true', r'\g<1>false'),
    ("чужой ключ прошёл", "fixtures/sign.jsonl", r're:("other_key": )false', r'\g<1>true'),
    ("keyless с чужой identity прошёл", "fixtures/sign.jsonl", r're:("wrong_identity_rejected": )true', r'\g<1>false'),
    ("-mod=readonly собрал без require", "fixtures/pinning.jsonl", r're:("readonly_fails": )true', r'\g<1>false'),
    ("-mod=mod не переписал go.mod", "fixtures/pinning.jsonl", r're:("mod_rewrote_gomod": )true', r'\g<1>false'),
    ("подменённый go.sum не заметили", "fixtures/pinning.jsonl", r're:("checksum_mismatch": )true', r'\g<1>false'),
    ("тег не сменил дайджест", "fixtures/pinning.jsonl", r're:("tag_digest_changed": )true', r'\g<1>false'),
    ("в provenance нет дайджеста базы", "fixtures/provenance.jsonl", r're:("base_digest_in_provenance": )true', r'\g<1>false'),
    ("SBOM BuildKit не совпал с go.mod", "fixtures/provenance.jsonl", r're:("sbom_go_modules_match_gomod": )true', r'\g<1>false'),
    ("подписанный образ отклонён", "fixtures/admission.jsonl", r're:("admitted_signed": )true', r'\g<1>false'),
    ("неподписанный допущен", "fixtures/admission.jsonl", r're:("admitted_unsigned": )false', r'\g<1>true'),
    ("подпись cosign 3 принята", "fixtures/admission.jsonl", r're:("admitted_signed_v3": )false', r'\g<1>true'),
    ("namespace без метки проверяется", "fixtures/admission.jsonl", r're:("admitted_unsigned_off": )true', r'\g<1>false'),
    ("перезаписанный тег допущен", "fixtures/admission.jsonl", r're:("admitted_moved_tag": )false', r'\g<1>true'),
    ("исход оси — несовпадение", "fixtures/sign.jsonl", r're:("outcome": )"match"', r'\g<1>"mismatch"'),
    ("сводка сравнивает шумные поля", "scripts/run-manifest.py",
     'for k, v in value.items() if not k.endswith("~")}', "for k, v in value.items()}"),
    ("хеш фикстуры в маркере", "fixtures/RUN-COMPLETE", r're:("sbom.jsonl": ")[0-9a-f]', r"\g<1>z"),
]


def make_copy(tmp):
    stand = os.path.join(tmp, "supply-chain")
    shutil.copytree(HERE, stand, ignore=shutil.ignore_patterns("__pycache__", ".git", "out", "bin", "target"))
    return stand


def run_suite(stand):
    env = dict(os.environ)
    env["STAND_NO_DOCKER"] = "1"
    proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "scripts", "-p", "test_*.py"],
                          cwd=stand, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return proc.returncode, proc.stdout.decode("utf-8", "replace")


def main():
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        rc, out = run_suite(make_copy(os.path.join(tmp, "control")))
        if rc != 0:
            print("КОНТРОЛЬНАЯ КОПИЯ НЕ ПРОШЛА — диверсии не значат ничего\n" + out[-3000:])
            return 1
        print("контрольная копия: зелёная")
        pending = os.environ.get("STAND_MARKER_PENDING") == "1"
        skipped = 0
        for i, (name, rel, old, new) in enumerate(SABOTAGES):
            if pending and rel == "fixtures/RUN-COMPLETE":
                print("пропущена (маркер ставится): %s" % name)
                skipped += 1
                continue
            if rel == "scripts/run-manifest.py" and len(glob.glob(os.path.join(HERE, "fixtures", "manifests", "*.json"))) < 2:
                # сравнение сводок ловит её только при двух сессиях; после первой сравнивать не с чем
                print("пропущена (сводка одна, сравнивать не с чем): %s" % name)
                skipped += 1
                continue
            stand = make_copy(os.path.join(tmp, "s%d" % i))
            path = os.path.join(stand, rel)
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if old.startswith("re:"):
                changed, n = re.subn(old[3:], new, text, count=1)
            else:
                changed, n = text.replace(old, new, 1), text.count(old)
            if n == 0:
                print("НЕ ПРИМЕНИЛАСЬ: %s (%s)" % (name, rel))
                failures += 1
                continue
            with open(path, "w", encoding="utf-8") as f:
                f.write(changed)
            rc, _ = run_suite(stand)
            ok = rc != 0
            failures += 0 if ok else 1
            print("%s: %s" % ("покраснело" if ok else "ОСТАЛОСЬ ЗЕЛЁНЫМ", name))
    print("диверсий: %d, не сработало: %d" % (len(SABOTAGES) - skipped, failures))
    if skipped:
        print("пропущено: %d" % skipped)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
