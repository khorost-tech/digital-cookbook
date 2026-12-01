"""Ось signals: где лексика сильнее вектора и почему RRF не боится масштаба.

    terms    FiQA: доля запросов, где лексика выше вектора по nDCG@10, — с точными терминами и без
    scale    FiQA: взвешенная сумма без нормировки и RRF при векторном скоре × 1000
    bootstrap FiQA: интервал выигрыша RRF (BM25 + вектор) над вектором по nDCG@10

    python3 scripts/run-signals.py          → fixtures/signals.jsonl (после оси quality)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import stack  # noqa: E402
from scripts.common import EXPECTED, outcome, run  # noqa: E402


def measure(name):
    if name == "terms":
        rows = {}
        for lex in ("pg-fts", "wv-bm25"):
            rows[lex] = stack.hbench("terms", "-corpus", "fiqa", "-lex", lex, "-vec", "pg-vector")
        more = {lex: r["exact_terms"]["lex_win_share"] > r["others"]["lex_win_share"] for lex, r in rows.items()}
        ok = all(more.values())
        return {"probe": "FiQA, правило «точных терминов» до прогона: %s" % EXPECTED["exact_terms_rule"]["regex"],
                "tool_cmd": stack.command("terms", "-corpus", "fiqa", "-lex", "wv-bm25", "-vec", "pg-vector"),
                "pg_fts~": {k: rows["pg-fts"][k] for k in ("exact_terms", "others")},
                "wv_bm25~": {k: rows["wv-bm25"][k] for k in ("exact_terms", "others")},
                "fts_wins_more_on_terms": more["pg-fts"], "bm25_wins_more_on_terms": more["wv-bm25"],
                "outcome": outcome(ok),
                "detail": "лексика выше вектора: BM25 — %.0f%% запросов с точными терминами против %.0f%% остальных, "
                          "FTS — %.0f%% против %.0f%%" % (
                              100 * rows["wv-bm25"]["exact_terms"]["lex_win_share"], 100 * rows["wv-bm25"]["others"]["lex_win_share"],
                              100 * rows["pg-fts"]["exact_terms"]["lex_win_share"], 100 * rows["pg-fts"]["others"]["lex_win_share"])}
    if name == "bootstrap":
        b = stack.hbench("bootstrap", "-corpus", "fiqa", "-a", "rrf-bm25", "-b", "pg-vector", "-n", "10000")
        ok = b["ci_low"] < 0 < b["ci_high"]  # ревизия после сессии 1: выигрыш в пределах шума
        return {"probe": "FiQA: парный bootstrap по запросам, 10 000 выборок, seed 17 — nDCG@10 RRF (BM25 + вектор) минус вектор",
                "tool_cmd": stack.command("bootstrap", "-corpus", "fiqa", "-a", "rrf-bm25", "-b", "pg-vector", "-n", "10000"),
                "queries": b["queries"], "mean_diff~": b["mean_diff"], "ci_low~": b["ci_low"], "ci_high~": b["ci_high"],
                "share_not_better~": b["share_not_better"], "a_wins~": b["a_wins"], "b_wins~": b["b_wins"],
                "ci_includes_zero": ok, "outcome": outcome(ok),
                "detail": "разница %+.4f, 95%% интервал [%+.4f; %+.4f]; RRF лучше на %d запросах, хуже на %d" % (
                    b["mean_diff"], b["ci_low"], b["ci_high"], b["a_wins"], b["b_wins"])}
    if name == "scale":
        s = stack.hbench("scale", "-corpus", "fiqa")
        ok = s["rrf_changed"] == 0 and s["weighted_raw_changed"] > 0
        return {"probe": "FiQA: top-10 при векторном скоре × 1 и × 1000 — сумма скоров без нормировки и RRF",
                "tool_cmd": stack.command("scale", "-corpus", "fiqa"), "queries": s["queries"],
                "weighted_raw_changed~": s["weighted_raw_changed"], "rrf_changed": s["rrf_changed"],
                "rrf_invariant": s["rrf_changed"] == 0, "weighted_depends": s["weighted_raw_changed"] > 0,
                "outcome": outcome(ok),
                "detail": "top-10 поменялся: у суммы скоров — у %d запросов из %d, у RRF — у %d" % (
                    s["weighted_raw_changed"], s["queries"], s["rrf_changed"])}
    raise KeyError(name)


if __name__ == "__main__":
    stack.up()
    run("signals", measure, ["terms", "scale", "bootstrap"])
