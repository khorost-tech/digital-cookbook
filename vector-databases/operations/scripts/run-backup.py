"""Ось backup: бэкап, восстановление и recall после.

    pg       pg_dump -Fc таблицы docs → pg_restore в базу vdb2 (с построением индекса)
    qdrant   снапшот docs_v1 → восстановление в коллекцию restored

    python3 scripts/run-backup.py          → fixtures/backup.jsonl
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import stack  # noqa: E402
from scripts.common import outcome, read, run  # noqa: E402

DONE = {}


def measure(name):
    if name == "pg":
        stack.obench("load", "-engine", "pg")
        before = stack.obench("search", "-engine", "pg")["point"]
        t = time.time()
        stack.pg_exec("pg_dump", "-U", "postgres", "-Fc", "-d", "vdb", "-t", "docs", "-f", "/tmp/docs.dump")
        dump_s = time.time() - t
        size = int(stack.pg_exec("stat", "-c", "%s", "/tmp/docs.dump").strip())
        stack.pg_exec("psql", "-U", "postgres", "-d", "vdb", "-c", "DROP DATABASE IF EXISTS vdb2")
        stack.pg_exec("createdb", "-U", "postgres", "vdb2")
        stack.pg_exec("psql", "-U", "postgres", "-d", "vdb2", "-c", "CREATE EXTENSION vector")
        t = time.time()
        stack.pg_exec("pg_restore", "-U", "postgres", "-d", "vdb2", "/tmp/docs.dump")
        restore_s = time.time() - t
        after = stack.obench("search", "-engine", "pg", "-db", "vdb2")["point"]
        same = abs(after["recall_at_10"] - before["recall_at_10"]) <= 0.01  # граф строится заново — ревизия после сессии B
        r = {"probe": "pg_dump -Fc -t docs; pg_restore в новую базу (индекс HNSW строится заново)",
             "tool_cmd": "pg_dump -Fc -d vdb -t docs -f /tmp/docs.dump; pg_restore -d vdb2 /tmp/docs.dump",
             "dump_s~": round(dump_s, 1), "dump_bytes~": size, "restore_s~": round(restore_s, 1),
             "recall_before~": before["recall_at_10"], "recall_after~": after["recall_at_10"], "same_recall": same,
             "outcome": outcome(same),
             "detail": "дамп %.0f с, %d МБ; восстановление с построением индекса %.0f с; recall %.3f → %.3f" % (
                 dump_s, size >> 20, restore_s, before["recall_at_10"], after["recall_at_10"])}
    elif name == "qdrant":
        stack.obench("load", "-engine", "qdrant")
        before = stack.obench("search", "-engine", "qdrant", "-collection", "docs_v1")["point"]
        s = stack.obench("snapshot")
        after = stack.obench("search", "-engine", "qdrant", "-collection", "restored")["point"]
        same = abs(after["recall_at_10"] - before["recall_at_10"]) <= 0.005
        pg = DONE.get("pg") or read("backup")["pg"]
        faster = s["restore_s"] < pg["restore_s~"]
        r = {"probe": "снапшот коллекции docs_v1; восстановление в restored (индекс — из снапшота)",
             "tool_cmd": stack.command("snapshot"), "snapshot_bytes~": s["bytes"], "create_s~": s["create_s"],
             "restore_s~": s["restore_s"], "recall_before~": before["recall_at_10"], "recall_after~": after["recall_at_10"],
             "same_recall": same, "faster_than_pg_restore": faster, "outcome": outcome(same and faster),
             "detail": "снапшот %.0f с, %d МБ; восстановление %.0f с (pg_restore — %.0f с); recall %.3f → %.3f" % (
                 s["create_s"], s["bytes"] >> 20, s["restore_s"], pg["restore_s~"], before["recall_at_10"], after["recall_at_10"])}
    else:
        raise KeyError(name)
    DONE[name] = r
    return r


if __name__ == "__main__":
    run("backup", measure, ["pg", "qdrant"])
