"""Ось tenants: 10 арендаторов = 10 тем, запрос ищет внутри своей.

    pg       частичный HNSW на арендатора (WHERE topic = t), тема — литерал в запросе
    qdrant   графы по арендатору: m = 0, payload_m = 16, индекс is_tenant

    Сравнение — с общим индексом из оси topics (она идёт раньше).

    python3 scripts/run-tenants.py          → fixtures/tenants.jsonl
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import stack  # noqa: E402
from scripts.common import outcome, read, run  # noqa: E402


def measure(engine):
    if not os.path.exists(os.path.join(stack.OUT, "topics.json")):
        stack.fbench("topics")
    ld = stack.fbench("load", "-engine", engine, "-tenants")
    s = stack.fbench("search", "-engine", engine, "-mode", "same", "-tenants")
    top = read("topics")[engine]
    base, base_build = top["same~"], top["build_s~"]
    p = s["point"]
    build = ld.get("build_s", ld.get("ready_s"))
    not_worse = p["recall_at_10"] >= base["recall_at_10"] - 0.015  # допуск — ревизия после сессии B
    faster = build < base_build
    row = {"probe": ("pgvector: 10 частичных индексов HNSW (WHERE topic = t), литерал темы в запросе" if engine == "pg"
                     else "Qdrant: m = 0, payload_m = 16, индекс keyword с is_tenant"),
           "tool_cmd": stack.command("load", "-engine", engine, "-tenants") + "; " +
                       stack.command("search", "-engine", engine, "-mode", "same", "-tenants"),
           "build_s~": build, "global_build_s~": base_build, "point~": p, "global~": base, "plan": s["plan"],
           "recall_not_worse": not_worse, "build_faster": faster,
           "detail": "recall %.3f за %.2f мс против %.3f за %.2f мс у общего индекса; построение %.0f с против %.0f с" % (
               p["recall_at_10"], p["p50_us"] / 1000, base["recall_at_10"], base["p50_us"] / 1000, build, base_build)}
    if engine == "pg":
        row["uses_partial"] = "docs_t" in s["plan"]
        row["outcome"] = outcome(not_worse and faster and row["uses_partial"])
    else:
        row["outcome"] = outcome(not_worse and faster)
    return row


if __name__ == "__main__":
    run("tenants", measure, ["pg", "qdrant"])
