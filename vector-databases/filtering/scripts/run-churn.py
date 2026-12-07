"""Ось churn: удалить 30% корпуса, дать движку прибраться, вернуть удалённое.

    pg       DELETE, VACUUM, REINDEX, INSERT — recall и время без фильтра на каждом шаге
    qdrant   delete, ожидание оптимизатора, upsert удалённых

    python3 scripts/run-churn.py          → fixtures/churn.jsonl
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import stack  # noqa: E402
from scripts.common import outcome, run  # noqa: E402


def tilde(steps):
    out = {}
    for k, v in steps.items():
        if isinstance(v, dict):
            out[k] = {(x + "~" if x != "rows" else x): y for x, y in v.items()}
        else:
            out[k] = v
    return out


def measure(engine):
    if not os.path.exists(os.path.join(stack.OUT, "topics.json")):
        stack.fbench("topics")
    stack.fbench("load", "-engine", engine)
    c = stack.fbench("churn", "-engine", engine)
    st = c["steps"]
    rec = {k: st[k]["point"]["recall_at_10"] for k in st if "point" in st[k]}
    p50 = {k: st[k]["point"]["p50_us"] for k in st if "point" in st[k]}
    rows = {k: st[k]["point"]["rows_per_query"] for k in st if "point" in st[k]}
    if engine == "pg":
        checks = {"recall_after_delete_09": rec["after_delete"] >= 0.9,
                  "slower_after_delete": p50["after_delete"] > p50["before"],
                  "vacuum_faster": p50["after_vacuum"] < p50["after_delete"],
                  "reindex_like_before": abs(rec["after_reindex"] - rec["before"]) <= 0.02,
                  "reinsert_restores": abs(rec["after_reinsert"] - rec["before"]) <= 0.02}
        order = ("before", "after_delete", "after_vacuum", "after_reindex", "after_reinsert")
    else:
        checks = {"recall_after_delete_09": rec["after_delete"] >= 0.9,
                  "recall_after_optimize_09": rec["after_optimize"] >= 0.9,
                  "reinsert_restores": abs(rec["after_reinsert"] - rec["before"]) <= 0.02}
        order = ("before", "after_delete", "after_optimize", "after_reinsert")
    return {"variant": engine, "probe": "удаление 30% корпуса (156 879 документов, seed 7), ef = 40, без фильтра, 200 запросов; "
                                         "истина — точный перебор по оставшимся",
            "tool_cmd": stack.command("churn", "-engine", engine), "steps~": tilde(st), **checks,
            "outcome": outcome(all(checks.values())),
            "detail": "; ".join("%s: recall %.3f, %.1f строк, %.2f мс" % (k, rec[k], rows[k], p50[k] / 1000) for k in order)}


if __name__ == "__main__":
    run("churn", measure, ["pg", "qdrant"])
