"""Ось topics: фильтр, связанный со смыслом запроса.

    sizes    темы: 10 центроидов k-means, размер каждой
    pg       pgvector (итеративное сканирование): своя тема и чужая
    qdrant   Qdrant (индекс keyword на поле темы): своя и чужая
    java     выдача Qdrant по своей теме Java-клиентом против Go

    python3 scripts/run-topics.py          → fixtures/topics.jsonl
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import stack  # noqa: E402
from scripts.common import outcome, read, run  # noqa: E402

DONE = {}


def two(engine):
    ld = stack.fbench("load", "-engine", engine)
    same = stack.fbench("search", "-engine", engine, "-mode", "same")
    other = stack.fbench("search", "-engine", engine, "-mode", "other")
    return ld.get("build_s", ld.get("ready_s")), same, other


def measure(name):
    if name == "sizes":
        t = stack.fbench("topics")
        shares = [s / t["docs"] for s in t["sizes"]]
        ok = all(0.02 <= x <= 0.25 for x in shares)
        r = {"probe": "k-means, 10 центроидов, 20 итераций, обучение на каждом 10-м векторе, seed 1",
             "tool_cmd": stack.command("topics"), "sizes": t["sizes"], "in_range": ok, "outcome": outcome(ok),
             "detail": "размеры тем: %s (от %.1f%% до %.1f%%)" % (" / ".join(map(str, sorted(t["sizes"]))),
                                                              100 * min(shares), 100 * max(shares))}
    elif name in ("pg", "qdrant"):
        if not os.path.exists(os.path.join(stack.OUT, "topics.json")):
            stack.fbench("topics")
        build, same, other = two(name)
        s, o = same["point"], other["point"]
        r = {"probe": "%s, ef = 40; 200 запросов; фильтр topic = своя тема / (своя + 5) mod 10" % (
                 "pgvector, hnsw.iterative_scan = relaxed_order, plan_cache_mode = force_custom_plan" if name == "pg"
                 else "Qdrant, индекс keyword на поле topic"),
             "tool_cmd": stack.command("search", "-engine", name, "-mode", "same|other"),
             "build_s~": build, "same~": s, "other~": o, "plan": same["plan"], "same_ok": s["recall_at_10"] >= 0.9,
             "drop~": round(s["recall_at_10"] - o["recall_at_10"], 4),
             "detail": "своя тема: recall %.3f, %.1f мс; чужая: recall %.3f, %.1f мс" % (
                 s["recall_at_10"], s["p50_us"] / 1000, o["recall_at_10"], o["p50_us"] / 1000)}
        if name == "pg":
            r["other_drops_01"] = s["recall_at_10"] - o["recall_at_10"] >= 0.1
            r["other_slower"] = o["p50_us"] > s["p50_us"]
            r["outcome"] = outcome(r["same_ok"] and r["other_drops_01"] and r["other_slower"])
        else:
            pg = DONE.get("pg") or read("topics")["pg"]
            r["drop_like_pg"] = abs(r["drop~"] - pg["drop~"]) <= 0.05
            r["time_flat"] = o["p50_us"] <= 2 * s["p50_us"]
            r["outcome"] = outcome(r["same_ok"] and r["drop_like_pg"] and r["time_flat"])
    elif name == "java":
        go = stack.fbench("dump", "-mode", "same")["ids"]
        java = stack.java_dump("same")["ids"]
        same = sum(1 for a, b in zip(go, java) if a == b)
        ok = same == len(go) == len(java)
        r = {"probe": "фильтр по своей теме, ef = 40: io.qdrant:client 1.19.0 против qdrant/go-client 1.19.4",
             "tool_cmd": "java vdb.Dump /data/quora /out/topics.json same", "queries": len(go), "same_order": same,
             "identical": ok, "outcome": outcome(ok), "detail": "выдача совпала id в id на %d запросах из %d" % (same, len(go))}
    else:
        raise KeyError(name)
    DONE[name] = r
    return r


if __name__ == "__main__":
    run("topics", measure, ["sizes", "pg", "qdrant", "java"])
