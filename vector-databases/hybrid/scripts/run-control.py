"""Ось control: метрики стенда против pytrec_eval; RRF в SQL против RRF в Go и в Java.

    metrics   nDCG@10 и recall@100 всех прогонов FiQA: Go против pytrec_eval
    rrf       RRF: SQL (pg-rrf), Go (go-rrf) и Java (java-rrf) по одним и тем же спискам

    python3 scripts/run-control.py          → fixtures/control.jsonl (после оси quality)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import stack  # noqa: E402
from scripts.common import outcome, run  # noqa: E402

RUNS = ["pg-fts", "pg-vector", "pg-rrf", "pg-weighted", "wv-bm25", "wv-vector", "wv-hybrid-rsf", "wv-hybrid-rrf"]


def measure(name):
    if name == "metrics":
        ours = stack.hbench("metrics", "-corpus", "fiqa", "-runs", ",".join(RUNS))["runs"]
        ref = stack.python("evaluate.py", "/data/fiqa/qrels/test.tsv", *["/out/runs/fiqa-%s.tsv" % r for r in RUNS])
        gap = max(max(abs(ours[r]["ndcg_at_10"] - ref["fiqa-%s.tsv" % r]["ndcg_at_10"]),
                      abs(ours[r]["recall_at_100"] - ref["fiqa-%s.tsv" % r]["recall_at_100"])) for r in RUNS)
        ok = gap <= 1e-6
        return {"probe": "те же 8 прогонов FiQA: метрики hbench (Go) и pytrec_eval (trec_eval)",
                "tool_cmd": "evaluate.py /data/fiqa/qrels/test.tsv out/runs/fiqa-*.tsv", "runs": len(RUNS),
                "max_gap": round(gap, 9), "agree": ok, "outcome": outcome(ok),
                "detail": "наибольшее расхождение %.1e по %d прогонам" % (gap, len(RUNS))}
    if name == "rrf":
        stack.hbench("fuse", "-corpus", "fiqa", "-lex", "pg-fts", "-vec", "pg-vector", "-name", "go-rrf")
        stack.java_rrf("fiqa")
        sql_go, n = stack.same_runs("fiqa-pg-rrf", "fiqa-go-rrf")
        java_go, _ = stack.same_runs("fiqa-java-rrf", "fiqa-go-rrf")
        ok = sql_go == n and java_go == n
        return {"probe": "RRF (k = 60, top-100 каждого списка, при равенстве — меньший id) в SQL, в Go и в Java",
                "tool_cmd": "hbench fuse -corpus fiqa; java vdb.Rrf …", "queries": n, "sql_equals_go": sql_go,
                "java_equals_go": java_go, "identical": ok, "outcome": outcome(ok),
                "detail": "SQL = Go на %d запросах из %d, Java = Go на %d" % (sql_go, n, java_go)}
    raise KeyError(name)


if __name__ == "__main__":
    stack.build()
    run("control", measure, ["metrics", "rrf"])
