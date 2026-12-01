"""Ось rerank: cross-encoder поверх top-100 RRF BM25 + вектор (FiQA) и, для контроля, поверх top-100 чистого вектора.

    python3 scripts/run-rerank.py          → fixtures/rerank.jsonl (после оси quality)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import stack  # noqa: E402
from scripts.common import outcome, run  # noqa: E402


def measure(name):
    if name == "fiqa-vector":
        return vector_chain()
    if name == "chains":
        return chains()
    r = stack.python("rerank.py", "/data/fiqa", "/out/runs/fiqa-rrf-bm25.tsv", "/out/runs/fiqa-rerank.tsv")
    met = stack.hbench("metrics", "-corpus", "fiqa", "-runs", "rrf-bm25,rerank")["runs"]
    a, b = met["rrf-bm25"], met["rerank"]
    gain = b["ndcg_at_10"] - a["ndcg_at_10"]
    same_recall = abs(b["recall_at_100"] - a["recall_at_100"]) < 1e-9
    ok = gain >= 0.02 and same_recall
    return {"variant": "fiqa", "probe": "cross-encoder/ms-marco-MiniLM-L6-v2 переставляет top-100 RRF (BM25 + вектор) по парам (запрос, документ)",
            "tool_cmd": "rerank.py /data/fiqa out/runs/fiqa-rrf-bm25.tsv out/runs/fiqa-rerank.tsv",
            "pairs": r["pairs"], "seconds~": r["seconds"], "ms_per_query~": round(1000 * r["seconds"] / r["queries"], 1),
            "rrf_ndcg~": a["ndcg_at_10"], "rerank_ndcg~": b["ndcg_at_10"], "gain~": round(gain, 4),
            "gain_002": gain >= 0.02, "same_recall_at_100": same_recall, "outcome": outcome(ok),
            "detail": "nDCG@10 %.3f → %.3f; recall@100 %.3f без изменений; %d пар за %.0f с" % (
                a["ndcg_at_10"], b["ndcg_at_10"], a["recall_at_100"], r["pairs"], r["seconds"])}


def vector_chain():
    """Контроль по рецензии: тот же cross-encoder поверх top-100 чистого вектора."""
    r = stack.python("rerank.py", "/data/fiqa", "/out/runs/fiqa-pg-vector.tsv", "/out/runs/fiqa-rerank-vector.tsv")
    met = stack.hbench("metrics", "-corpus", "fiqa", "-runs", "pg-vector,rerank-vector")["runs"]
    a, b = met["pg-vector"], met["rerank-vector"]
    boot = stack.hbench("bootstrap", "-corpus", "fiqa", "-a", "rerank-vector", "-b", "pg-vector", "-n", "10000")
    ok = boot["ci_low"] > 0
    return {"probe": "cross-encoder/ms-marco-MiniLM-L6-v2 переставляет top-100 чистого вектора; парный bootstrap прироста, 10 000 выборок",
            "tool_cmd": "rerank.py /data/fiqa out/runs/fiqa-pg-vector.tsv out/runs/fiqa-rerank-vector.tsv",
            "pairs": r["pairs"], "seconds~": r["seconds"], "vector_ndcg~": a["ndcg_at_10"], "rerank_ndcg~": b["ndcg_at_10"],
            "gain~": round(b["ndcg_at_10"] - a["ndcg_at_10"], 4), "ci_low~": boot["ci_low"], "ci_high~": boot["ci_high"],
            "gain_ci_above_zero": ok, "outcome": outcome(ok),
            "detail": "nDCG@10 %.3f → %.3f; прирост %+.4f, 95%% интервал [%+.4f; %+.4f]" % (
                a["ndcg_at_10"], b["ndcg_at_10"], boot["mean_diff"], boot["ci_low"], boot["ci_high"])}


def chains():
    """RRF → cross-encoder против вектор → cross-encoder: нужен ли второй канал при реранкинге."""
    boot = stack.hbench("bootstrap", "-corpus", "fiqa", "-a", "rerank", "-b", "rerank-vector", "-n", "10000")
    rrf = stack.hbench("bootstrap", "-corpus", "fiqa", "-a", "rerank", "-b", "rrf-bm25", "-n", "10000")
    ok = boot["ci_high"] < 0  # ревизия после сессии 1: цепочка через вектор лучше, интервал целиком ниже нуля
    return {"probe": "FiQA: nDCG@10 цепочки RRF (BM25 + вектор) → cross-encoder минус вектор → cross-encoder, парный bootstrap; "
                     "для сравнения — прирост реранкинга в цепочке RRF",
            "tool_cmd": "hbench bootstrap -corpus fiqa -a rerank -b rerank-vector -n 10000",
            "queries": boot["queries"], "diff~": boot["mean_diff"], "ci_low~": boot["ci_low"], "ci_high~": boot["ci_high"],
            "a_wins~": boot["a_wins"], "b_wins~": boot["b_wins"],
            "rrf_rerank_gain~": rrf["mean_diff"], "rrf_rerank_ci_low~": rrf["ci_low"], "rrf_rerank_ci_high~": rrf["ci_high"],
            "vector_chain_better": ok, "outcome": outcome(ok),
            "detail": "RRF → CE минус вектор → CE: %+.4f, 95%% интервал [%+.4f; %+.4f]; прирост CE в цепочке RRF %+.4f [%+.4f; %+.4f]" % (
                boot["mean_diff"], boot["ci_low"], boot["ci_high"], rrf["mean_diff"], rrf["ci_low"], rrf["ci_high"])}


if __name__ == "__main__":
    stack.build()
    run("rerank", measure, ["fiqa", "fiqa-vector", "chains"])
