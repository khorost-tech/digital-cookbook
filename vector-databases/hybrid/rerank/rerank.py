"""Переранжирование кандидатов cross-encoder'ом.

    rerank.py <корпус> <кандидаты.tsv> <выход.tsv>

Кандидаты — строки «запрос<TAB>документ<TAB>место» (id BEIR). Для каждого
запроса cross-encoder оценивает пары (текст запроса, текст документа), выдача
сортируется по его скору; при равенстве — исходное место. Выход — тот же формат.
"""

import json
import os
import sys
import time
from collections import defaultdict

import torch
from sentence_transformers import CrossEncoder

torch.set_num_threads(os.cpu_count())


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return {d["_id"]: d for d in map(json.loads, f)}


def main(root, cand_path, out_path):
    docs = read_jsonl(os.path.join(root, "corpus.jsonl"))
    queries = read_jsonl(os.path.join(root, "queries.jsonl"))
    cands = defaultdict(list)
    with open(cand_path, encoding="utf-8") as f:
        for line in f:
            q, d, rank = line.rstrip("\n").split("\t")
            cands[q].append((int(rank), d))
    model = CrossEncoder(os.environ["MODEL"], revision=os.environ["REVISION"], device="cpu")
    t0 = time.time()
    pairs = 0
    with open(out_path, "w", encoding="utf-8") as out:
        for q, lst in cands.items():
            lst.sort()
            texts = [(queries[q]["text"], (docs[d].get("title", "") + " " + docs[d]["text"]).strip()) for _, d in lst]
            scores = model.predict(texts, batch_size=64, show_progress_bar=False)
            pairs += len(texts)
            order = sorted(range(len(lst)), key=lambda i: (-float(scores[i]), lst[i][0]))
            for rank, i in enumerate(order, 1):
                out.write("%s\t%s\t%d\n" % (q, lst[i][1], rank))
    print(json.dumps({"queries": len(cands), "pairs": pairs, "seconds": round(time.time() - t0, 1)}))


if __name__ == "__main__":
    main(*sys.argv[1:])
