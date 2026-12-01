"""Контроль метрик: nDCG@10 и recall@100 через pytrec_eval по тем же прогонам.

    evaluate.py <qrels.tsv> <прогон.tsv> …

Прогон — «запрос<TAB>документ<TAB>место»; скор для pytrec_eval — 1/место, чтобы
порядок был ровно тот, что в прогоне. Печатает одну строку JSON: средние по
запросам с разметкой.
"""

import json
import sys

import pytrec_eval


def qrels(path):
    out = {}
    with open(path, encoding="utf-8") as f:
        next(f)
        for line in f:
            q, d, s = line.rstrip("\n").split("\t")
            out.setdefault(q, {})[d] = int(s)
    return out


def run(path):
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            q, d, rank = line.rstrip("\n").split("\t")
            out.setdefault(q, {})[d] = 1.0 / int(rank)
    return out


def main(qrels_path, *runs):
    qr = qrels(qrels_path)
    ev = pytrec_eval.RelevanceEvaluator(qr, {"ndcg_cut.10", "recall.100"})
    res = {}
    for path in runs:
        r = run(path)
        r = {q: v for q, v in r.items() if q in qr}
        per = ev.evaluate(r)
        n = len(per)
        res[path.rsplit("/", 1)[-1]] = {"queries": n,
                                        "ndcg_at_10": sum(v["ndcg_cut_10"] for v in per.values()) / n,
                                        "recall_at_100": sum(v["recall_100"] for v in per.values()) / n}
    print(json.dumps(res))


if __name__ == "__main__":
    main(*sys.argv[1:])
