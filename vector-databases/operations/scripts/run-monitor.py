"""Ось monitor: контрольный набор (100 запросов с истиной) и три регрессии в pgvector.

    python3 scripts/run-monitor.py          → fixtures/monitor.jsonl
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import stack  # noqa: E402
from scripts.common import outcome, run  # noqa: E402


def measure(name):
    if name == "canary":
        stack.obench("load", "-engine", "pg")
        m = stack.obench("monitor")
        ch = m["checks"]
        quiet = not ch["baseline"]["alarm"] and not ch["restored"]["alarm"]
        caught = {k: ch[k]["alarm"] for k in ("ef_search_10", "wrong_opclass", "stale_truth")}
        missed_abs = sorted(k for k in caught if not ch[k]["alarm_abs"])
        ok = quiet and all(caught.values())
        return {"probe": "первые 100 запросов истины, hnsw.ef_search = 40; тревога — %s; для сравнения правило гипотезы — %s" % (
                    m["rules"], m["rules_abs"]),
                "tool_cmd": stack.command("monitor"),
                "checks~": {k: v["point"] for k, v in ch.items()}, "alarms": {k: v["alarm"] for k, v in ch.items()},
                "alarms_abs": {k: v["alarm_abs"] for k, v in ch.items()}, "abs_rule_missed": missed_abs,
                "quiet_without_regressions": quiet, "all_caught": all(caught.values()), "outcome": outcome(ok),
                "detail": "; ".join("%s: recall %.3f, p50 %.2f мс%s" % (k, v["point"]["recall_at_10"], v["point"]["p50_us"] / 1000,
                                                                        ", ТРЕВОГА" if v["alarm"] else "") for k, v in ch.items())}
    if name == "java":
        go = stack.obench("canary")
        java = stack.java_canary()
        same = "%.4f" % go["recall_at_10"] == "%.4f" % java["recall_at_10"]
        return {"probe": "recall контрольного набора: JDBC + pgvector-java против pgx + pgvector-go",
                "tool_cmd": "java vdb.Canary /data/quora jdbc:postgresql://pg:5432/vdb", "go~": go["recall_at_10"],
                "java~": java["recall_at_10"], "same": same, "outcome": outcome(same),
                "detail": "recall@10: Go %.4f, Java %.4f" % (go["recall_at_10"], java["recall_at_10"])}
    raise KeyError(name)


if __name__ == "__main__":
    run("monitor", measure, ["canary", "java"])
