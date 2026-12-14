"""Реестр диверсий стенда security/vault: каждая проверка обязана краснеть от своей поломки.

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
    ("env не виден в inspect", "fixtures/leaks.jsonl", r're:("env_in_inspect": )true', r'\g<1>false'),
    ("дочерний процесс не унаследовал env", "fixtures/leaks.jsonl", r're:("env_inherited_by_child": )true', r'\g<1>false'),
    ("удалённый файл пропал из слоёв", "fixtures/leaks.jsonl", r're:("layer_count_with_secret": )\d+', r'\g<1>0'),
    ("удалённый файл виден в итоговой ФС", "fixtures/leaks.jsonl", r're:("layer_final_fs_has_file": )false', r'\g<1>true'),
    ("tmpfs попал в inspect", "fixtures/leaks.jsonl", r're:("tmpfs_in_inspect": )false', r'\g<1>true'),
    ("cas не отклонил запись", "fixtures/kv.jsonl", r're:("cas_rejected": )true', r'\g<1>false'),
    ("мягкое удаление не восстановилось", "fixtures/kv.jsonl", r're:("undelete_restores": )true', r'\g<1>false'),
    ("уничтоженная версия читается", "fixtures/kv.jsonl", r're:("destroyed_unreadable": )true', r'\g<1>false'),
    ("max_versions не вытеснил первую", "fixtures/kv.jsonl", r're:("versions_kept": )\[2, 3, 4\]', r'\g<1>[1, 2, 3, 4]'),
    ("два запроса — один пользователь", "fixtures/dynamic.jsonl", r're:("distinct_users": )true', r'\g<1>false'),
    ("продление не упёрлось в max_ttl", "fixtures/dynamic.jsonl", r're:("renew_capped": )true', r'\g<1>false'),
    ("вход после отзыва прошёл", "fixtures/dynamic.jsonl", r're:("new_login_rejected": )true', r'\g<1>false'),
    ("отзыв по умолчанию закрыл соединение", "fixtures/dynamic.jsonl", r're:("variant": "default".*?"open_conn_alive": )true', r'\g<1>false'),
    ("запрос после отзыва прошёл", "fixtures/dynamic.jsonl", r're:("variant": "default".*?"open_query_ok": )false', r'\g<1>true'),
    ("pg_terminate_backend не разорвал сессию", "fixtures/dynamic.jsonl", r're:("variant": "terminate".*?"open_conn_alive": )false', r'\g<1>true'),
    ("ограниченная роль Vault не разорвала сессию", "fixtures/dynamic.jsonl", r're:("variant": "restricted".*?"open_conn_alive": )false', r'\g<1>true'),
    ("ограниченная роль Vault не удалила пользователя", "fixtures/dynamic.jsonl", r're:("variant": "restricted".*?"role_dropped": )true', r'\g<1>false'),
    ("после аварийного отзыва запрос прошёл", "fixtures/dynamic.jsonl", r're:("variant": "emergency".*?"after_ok": )0', r'\g<1>3'),
    ("отзыв не синхронный", "fixtures/dynamic.jsonl", r're:("variant": "emergency".*?"revoke_sync": )true', r'\g<1>false'),
    ("мягкий отзыв разорвал соединения", "fixtures/dynamic.jsonl", r're:("variant": "emergency_soft".*?"after_error_classes": \[)"permission denied"', r'\g<1>"соединение разорвано"'),
    ("отзыв не задолго до VALID UNTIL", "fixtures/dynamic.jsonl", r're:("revoked_long_before_valid_until": )true', r'\g<1>false'),
    ("одного CREATEROLE хватило для GRANT", "fixtures/dynamic.jsonl", r're:("permission_denied_on_orders": )true', r'\g<1>false'),
    ("после отказа осталась роль", "fixtures/dynamic.jsonl", r're:("roles_left": )0', r'\g<1>1'),
    ("старый шифротекст не расшифрован", "fixtures/transit.jsonl", r're:("old_decrypts": )true', r'\g<1>false'),
    ("rewrap остался на v1", "fixtures/transit.jsonl", r're:("rewrap_prefix": )"vault:v2"', r'\g<1>"vault:v1"'),
    ("min_decryption_version пропустил v1", "fixtures/transit.jsonl", r're:("min_version_rejects": )true', r'\g<1>false'),
    ("ключ экспортирован", "fixtures/transit.jsonl", r're:("export_rejected": )true', r'\g<1>false'),
    ("одноразовый secret_id пустил дважды", "fixtures/approle.jsonl", r're:("second_login_rejected": )true', r'\g<1>false'),
    ("вход без secret_id", "fixtures/approle.jsonl", r're:("role_id_only_rejected": )true', r'\g<1>false'),
    ("продление токена выше максимума", "fixtures/approle.jsonl", r're:("renew_capped": )true', r'\g<1>false'),
    ("истёкший secret_id отклонён сразу", "fixtures/approle.jsonl", r're:("expired_secret_usable_past_ttl": )true', r'\g<1>false'),
    ("истёкший secret_id пускал за пределами окна", "fixtures/approle.jsonl", r're:("secret_first_reject_s~": )[\d.]+', r'\g<1>95.0'),
    ("intruder вошёл", "fixtures/k8sauth.jsonl", r're:("intruder": \{"kubernetes": )false', r'\g<1>true'),
    ("JWT auth отказал после удаления SA", "fixtures/k8sauth.jsonl", r're:("jwt_accepts_whole_window": )true', r'\g<1>false'),
    ("Kubernetes auth пускал удалённый SA дольше окна", "fixtures/k8sauth.jsonl", r're:("kubernetes_first_reject_s~": )[\d.]+', r'\g<1>45.0'),
    ("приложение once не сломалось", "fixtures/agent.jsonl", r're:("once_failed": )true', r'\g<1>false'),
    ("приложение reread получило ошибки", "fixtures/agent.jsonl", r're:("reread_errors": )0', r'\g<1>2'),
    ("креды не сменились", "fixtures/agent.jsonl", r're:("reread_users_ge_2": )true', r'\g<1>false'),
    ("исход оси — несовпадение", "fixtures/transit.jsonl", r're:("outcome": )"match"', r'\g<1>"mismatch"'),
    ("сводка сравнивает шумные поля", "scripts/run-manifest.py",
     'for k, v in value.items() if not k.endswith("~")}', "for k, v in value.items()}"),
    ("хеш фикстуры в маркере", "fixtures/RUN-COMPLETE", r're:("leaks.jsonl": ")[0-9a-f]', r"\g<1>z"),
]


def make_copy(tmp):
    stand = os.path.join(tmp, "vault")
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
