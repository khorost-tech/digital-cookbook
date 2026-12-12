"""Векторы модели B (all-MiniLM-L6-v2) для опыта смены модели.

    embed_b.py /data/quora /out/model-b 100000 200

Первые N документов корпуса (в порядке corpus.ids) и первые M запросов истины
(gt.rows стенда dataset) — float32 little-endian, нормированные. Без префиксов:
у MiniLM их нет.
"""

import json
import os
import sys
import time

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

torch.set_num_threads(os.cpu_count())


def main(root, out, n_docs, n_queries):
    n_docs, n_queries = int(n_docs), int(n_queries)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(root, "corpus.ids"), encoding="utf-8") as f:
        ids = f.read().split("\n")[:n_docs]
    texts = {}
    with open(os.path.join(root, "corpus.jsonl"), encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            texts[d["_id"]] = (d.get("title", "") + " " + d["text"]).strip()
    with open(os.path.join(root, "queries.ids"), encoding="utf-8") as f:
        qids = f.read().split("\n")
    with open(os.path.join(root, "gt.rows"), encoding="utf-8") as f:
        rows = [int(x) for x in f][:n_queries]
    qtext = {}
    with open(os.path.join(root, "queries.jsonl"), encoding="utf-8") as f:
        for line in f:
            q = json.loads(line)
            qtext[q["_id"]] = q["text"]
    model = SentenceTransformer(os.environ["MODEL"], revision=os.environ["REVISION"], device="cpu")
    t = time.time()
    enc = lambda xs: model.encode(xs, batch_size=64, normalize_embeddings=True, convert_to_numpy=True,
                                  show_progress_bar=False).astype("<f4")
    enc([texts[i] for i in ids]).tofile(os.path.join(out, "corpus.f32"))
    enc([qtext[qids[r]] for r in rows]).tofile(os.path.join(out, "queries.f32"))
    print(json.dumps({"docs": len(ids), "queries": len(rows), "seconds": round(time.time() - t)}))


if __name__ == "__main__":
    main(*sys.argv[1:])
