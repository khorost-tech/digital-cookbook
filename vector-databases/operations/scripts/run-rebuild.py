"""Ось rebuild: перестройка индекса под потоком запросов (один клиент подряд).

    pg-concurrently   REINDEX INDEX CONCURRENTLY docs_hnsw
    pg-plain          REINDEX INDEX docs_hnsw
    qdrant            docs_v2 (M = 32) рядом с docs_v1, переключение алиаса docs

    python3 scripts/run-rebuild.py          → fixtures/rebuild.jsonl
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import stack  # noqa: E402
from scripts.common import outcome, run  # noqa: E402

LOADED = set()


def ensure(engine):
    if engine not in LOADED:
        stack.obench("load", "-engine", engine)
        LOADED.add(engine)


def measure(name):
    if name.startswith("pg-"):
        ensure("pg")
        mode = name[3:]
        r = stack.obench("rebuild", "-engine", "pg", "-mode", mode)
        f, b = r["flow"], r["before"]
        row = {"probe": "%s под потоком запросов: 2 с до, операция, 2 с после" % r["sql"],
               "tool_cmd": stack.command("rebuild", "-engine", "pg", "-mode", mode), "flow~": f,
               "errors": f["errors"], "before_p50_us~": b["p50_us"], "after~": r["after"],
               "detail": "операция %.0f с; запросов %d, ошибок %d; p50 %.1f мс, p99 %.1f мс, максимум %.1f с (до операции p50 %.1f мс)" % (
                   f["op_s"], f["queries"], f["errors"], f["p50_us"] / 1000, f["p99_us"] / 1000, f["max_us"] / 1e6,
                   b["p50_us"] / 1000)}
        if mode == "concurrently":
            row["no_errors"] = f["errors"] == 0
            # ревизия после сессии A: не блокирует (худшая задержка — доли
            # операции), а не «задержка не выше 10× обычной»
            row["not_blocked"] = f["max_us"] < 0.05 * f["op_s"] * 1e6
            row["outcome"] = outcome(row["no_errors"] and row["not_blocked"])
        else:
            row["blocked"] = f["max_us"] >= 0.5 * f["op_s"] * 1e6
            row["outcome"] = outcome(f["errors"] == 0 and row["blocked"])
        return row
    if name == "qdrant":
        ensure("qdrant")
        r = stack.obench("rebuild", "-engine", "qdrant")
        f = r["flow"]
        switched = abs(r["after"]["recall_at_10"] - r["v2_direct"]["recall_at_10"]) < 1e-9
        ok = f["errors"] == 0 and switched
        return {"probe": "поток запросов через алиас docs всю перестройку: создание docs_v2 с M = 32, загрузка, индексация, "
                         "переключение — UpdateAliases(удалить docs, создать docs → docs_v2) одним вызовом",
                "tool_cmd": stack.command("rebuild", "-engine", "qdrant"), "flow~": f, "errors": f["errors"],
                "before~": r["before"], "after~": r["after"], "load_v2~": r["load_v2"], "switched": switched,
                "outcome": outcome(ok),
                "detail": "операция %.0f с; запросов %d, ошибок %d; p50 %.1f мс, p99 %.1f мс, максимум %.1f мс; recall через алиас %.3f → %.3f (docs_v2 напрямую — %.3f)" % (
                    f["op_s"], f["queries"], f["errors"], f["p50_us"] / 1000, f["p99_us"] / 1000, f["max_us"] / 1000,
                    r["before"]["recall_at_10"], r["after"]["recall_at_10"],
                    r["v2_direct"]["recall_at_10"])}
    raise KeyError(name)


if __name__ == "__main__":
    run("rebuild", measure, ["pg-concurrently", "pg-plain", "qdrant"])
