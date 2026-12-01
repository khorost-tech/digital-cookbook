# vector-databases/hybrid — вектор, ключевые слова, RRF и reranking

Стенд к статье [Гибридный поиск](https://khorost.tech/databases/vector-hybrid-search/).
Корпуса и векторы — стенд `vector-databases/dataset`: BEIR FiQA (57 638
документов, 648 тестовых запросов) и BEIR Quora (522 931 документ, 1000
запросов). Качество — по разметке BEIR (`qrels/test.tsv`): nDCG@10 и
recall@100. Векторный поиск — точный перебор, чтобы потери ANN не смешивались с
качеством метода.

| метод | где | как |
|---|---|---|
| `pg-fts` | PostgreSQL 17 | `to_tsvector('english')`, слова запроса через ИЛИ, `ts_rank_cd` |
| `pg-fts-n1`, `pg-fts-n2` | PostgreSQL 17 | то же с нормировкой длины: `ts_rank_cd(tsv, q, 1)` и `ts_rank_cd(tsv, q, 2)` |
| `pg-vector` | pgvector 0.8.7 | `ORDER BY emb <#> q` без индекса |
| `pg-rrf` | SQL | RRF, k = 60, по top-100 каждого списка |
| `pg-weighted` | SQL | 0,5 · FTS + 0,5 · вектор, скоры нормированы min-max |
| `wv-bm25` | Weaviate 1.39 | BM25 по `body` |
| `wv-vector` | Weaviate | flat-индекс (точный перебор) |
| `wv-hybrid-rsf`, `wv-hybrid-rrf` | Weaviate | `hybrid`, alpha 0,5, relativeScoreFusion и rankedFusion |
| `rrf-bm25`, `rrf-fts-n1`, `rrf-fts-n2` | Go | RRF готовых прогонов: BM25 Weaviate или нормированный FTS + `pg-vector` |
| `rerank` | Python | `cross-encoder/ms-marco-MiniLM-L6-v2` поверх top-100 `pg-rrf` |

Оси: `quality` (все методы на обоих корпусах), `control` (метрики Go против
pytrec_eval; RRF в SQL, Go и Java — одна выдача), `signals` (точные термины;
масштаб скоров; парный bootstrap выигрыша RRF над вектором), `rerank`.

## Запуск

```bash
(cd ../dataset && python3 scripts/make-dataset.py)   # один раз
bash scripts/run-all.sh
```

Прогоны (top-100 на запрос, `запрос<TAB>документ<TAB>место`) — в `out/runs`.
Гипотезы — в `expected.json`, записаны до прогона, включая правило «точных
терминов» в запросах.

```bash
python3 -m unittest discover -s scripts -p 'test_*.py'
python3 scripts/sabotage.py
```
