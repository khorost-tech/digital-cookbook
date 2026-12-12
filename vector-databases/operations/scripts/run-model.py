"""Ось model: векторы двух моделей в одной колонке.

    python3 scripts/run-model.py          → fixtures/model.jsonl
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import stack  # noqa: E402
from scripts.common import outcome, run  # noqa: E402


def measure(_):
    emb = stack.model_b()
    m = stack.obench("model")
    low = m["b_on_a"] < 0.1
    mix_low = m["mix_recall"] < 0.8
    recoded_lost = m["recoded_share_in_results"] * 2 < m["recoded_share_in_truth"]
    ok = low and mix_low and recoded_lost
    return {"variant": "a-vs-b", "probe": "первые 100 000 документов Quora: модель A — e5-small, модель B — all-MiniLM-L6-v2 "
                                          "(обе 384 измерения); 200 запросов, точный перебор; 30% документов перекодированы моделью B",
            "tool_cmd": stack.command("model"), "embed_b~": emb, "a_on_a": m["a_on_a"], "b_on_a~": m["b_on_a"],
            "mix_recall~": m["mix_recall"], "recoded_share_in_results~": m["recoded_share_in_results"],
            "recoded_share_in_truth~": m["recoded_share_in_truth"], "cross_model_useless": low, "mix_loses": mix_low,
            "recoded_lost": recoded_lost, "outcome": outcome(ok),
            "detail": "запрос A по A: %.3f; запрос B по A: %.3f; смешанная колонка: %.3f, перекодированных в выдаче %.0f%% при %.0f%% в истине" % (
                m["a_on_a"], m["b_on_a"], m["mix_recall"], 100 * m["recoded_share_in_results"], 100 * m["recoded_share_in_truth"])}


if __name__ == "__main__":
    run("model", measure, ["a-vs-b"])
