"""Ось quality: качество методов по разметке BEIR.

    fiqa    FiQA, 648 запросов: FTS PostgreSQL, вектор, RRF и взвешенная сумма в SQL;
            BM25, вектор, hybrid (relativeScoreFusion, rankedFusion) Weaviate
    quora   Quora, 1000 запросов: те же методы

    python3 scripts/run-quality.py          → fixtures/quality.jsonl, прогоны в out/runs
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import stack  # noqa: E402
from scripts.common import EXPECTED, outcome, run  # noqa: E402

METHODS = ["pg-fts", "pg-fts-n1", "pg-fts-n2", "pg-vector", "pg-rrf", "pg-weighted", "wv-bm25", "wv-vector", "wv-hybrid-rsf", "wv-hybrid-rrf"]


def measure(corpus):
    load = stack.hbench("load", "-corpus", corpus)
    ms = {}
    for m in METHODS:
        ms[m] = stack.hbench("run", "-corpus", corpus, "-method", m)["ms_per_query"]
    stack.hbench("fuse", "-corpus", corpus, "-lex", "wv-bm25", "-vec", "pg-vector", "-name", "rrf-bm25")
    for n in ("n1", "n2"):  # по рецензии: FTS с нормировкой длины — тоже в RRF
        stack.hbench("fuse", "-corpus", corpus, "-lex", "pg-fts-" + n, "-vec", "pg-vector", "-name", "rrf-fts-" + n)
    METHODS_ALL = METHODS + ["rrf-bm25", "rrf-fts-n1", "rrf-fts-n2"]
    met = stack.hbench("metrics", "-corpus", corpus, "-runs", ",".join(METHODS_ALL))["runs"]
    nd = {m: met[m]["ndcg_at_10"] for m in METHODS_ALL}
    rc = {m: met[m]["recall_at_100"] for m in METHODS_ALL}
    for m in ("rrf-bm25", "rrf-fts-n1", "rrf-fts-n2"):
        ms[m] = None  # слияние готовых прогонов в Go — время не меряется
    lex = max(nd["pg-fts"], nd["wv-bm25"])
    checks = {"vector_beats_lexical": nd["pg-vector"] > lex}
    if corpus == "fiqa":
        checks["vector_beats_lexical"] = nd["pg-vector"] - lex >= 0.05
        checks["bm25_near_beir"] = abs(nd["wv-bm25"] - EXPECTED["single"]["beir_bm25_fiqa"]) <= 0.04
        checks["fts_below_bm25"] = nd["pg-fts"] < nd["wv-bm25"]
        # revision_before_session: RRF с BM25 вместо FTS; pg-rrf — ниже вектора
        checks["rrf_bm25_above_both"] = nd["rrf-bm25"] > max(nd["wv-bm25"], nd["pg-vector"])
        # revision_after_session_a: на глубине 100 слияние не расширяет кандидатов
        checks["rrf_bm25_recall_near_vector"] = abs(rc["rrf-bm25"] - rc["pg-vector"]) <= 0.02
        checks["pg_rrf_below_vector"] = nd["pg-rrf"] < nd["pg-vector"]
        # fts_normalization (добавлено по рецензии до прогона)
        best_norm = max(nd["pg-fts-n1"], nd["pg-fts-n2"])
        checks["fts_norm_above_plain"] = best_norm > nd["pg-fts"]
        checks["fts_norm_below_bm25"] = best_norm < nd["wv-bm25"]
        checks["rrf_fts_norm_below_vector"] = max(nd["rrf-fts-n1"], nd["rrf-fts-n2"]) < nd["pg-vector"]
        checks["weaviate_hybrid_near_rrf"] = all(abs(nd[m] - nd["rrf-bm25"]) <= 0.02 for m in ("wv-hybrid-rsf", "wv-hybrid-rrf"))
    return {"probe": "%s: %d запросов с разметкой; вектор — точный перебор; гибриды — по top-100 каждого списка" % (
                corpus, met["pg-fts"]["queries"]),
            "tool_cmd": stack.command("run", "-corpus", corpus, "-method", "…"), "queries": met["pg-fts"]["queries"],
            "load~": load, "methods": {m: {"ndcg_at_10~": nd[m], "recall_at_100~": rc[m], "ms_per_query~": ms[m]}
                                       for m in METHODS_ALL},
            **checks, "outcome": outcome(all(checks.values())),
            "detail": "nDCG@10: " + ", ".join("%s %.3f" % (m, nd[m]) for m in METHODS_ALL)}


if __name__ == "__main__":
    stack.up()
    run("quality", measure, ["fiqa", "quora"])
