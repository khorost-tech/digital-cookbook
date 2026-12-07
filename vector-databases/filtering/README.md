# vector-databases/filtering — фильтр по смыслу, арендаторы, удаления, согласованность

Стенд к статье [Фильтрация, метаданные и консистентность](https://khorost.tech/databases/vector-filtering-metadata-consistency/).
PostgreSQL 17 + pgvector 0.8.7 и Qdrant 1.19.2 рядом (образы по дайджесту),
корпус и истина — стенд `vector-databases/dataset` (Quora, 522 931 документ).

| ось | что меряет |
|---|---|
| `topics` | метка, связанная со смыслом: 10 тем k-means; фильтр по своей теме запроса и по «противоположной» — pgvector (итеративное сканирование) и Qdrant; та же выдача Qdrant из Java |
| `churn` | удалить 30% корпуса: pgvector — после DELETE, VACUUM, REINDEX, обратной вставки; Qdrant — сразу, после оптимизатора, после обратной вставки |
| `tenants` | 10 арендаторов: частичные индексы HNSW pgvector, графы по арендатору в Qdrant (m = 0, payload_m = 16, is_tenant) — против общего индекса |
| `consistency` | PostgreSQL как источник правды, Qdrant как копия: двойная запись со сбоями против outbox; несколько версий одного документа — доставка без порядка, по порядку с повторами и с версией и надгробием |

Истина для фильтра — точный перебор по срезу; после удалений — по тому, что
осталось. Темы — `out/topics.json` (`fbench topics`, k-means, seed 1).

## Запуск

```bash
(cd ../dataset && python3 scripts/make-dataset.py)   # один раз
bash scripts/run-all.sh
```

Гипотезы — в `expected.json`, записаны до прогона.

```bash
python3 -m unittest discover -s scripts -p 'test_*.py'
python3 scripts/sabotage.py
```
