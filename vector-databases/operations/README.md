# vector-databases/operations — эксплуатация pgvector и Qdrant

Стенд к статье [Эксплуатация и карта выбора](https://khorost.tech/databases/vector-operations-and-decision/).
PostgreSQL 17 + pgvector 0.8.7 и Qdrant 1.19.2 (образы по дайджесту), корпус и
истина — стенд `vector-databases/dataset` (Quora, 522 931 документ, e5-small).

| ось | что меряет |
|---|---|
| `rebuild` | REINDEX и REINDEX CONCURRENTLY под потоком запросов; новая коллекция Qdrant (создание, загрузка, индексация) и переключение алиаса — ошибки и задержка на всё время перестройки |
| `backup` | pg_dump / pg_restore и снапшот Qdrant — время, размер, recall после восстановления |
| `monitor` | контрольный набор из 100 запросов с истиной и три регрессии: ef_search 10, не тот класс операторов, устаревшая истина после удалений; тот же recall из Java |
| `model` | вторая модель (all-MiniLM-L6-v2, тоже 384 измерения) на первых 100 000 документах: запрос чужой моделью и смешанная колонка |

## Запуск

```bash
(cd ../dataset && python3 scripts/make-dataset.py)   # один раз
bash scripts/run-all.sh
```

Векторы второй модели считает контейнер `embed/` (около 10 минут на CPU), они
кешируются в `out/model-b`. Гипотезы — в `expected.json`, записаны до прогона.

```bash
python3 -m unittest discover -s scripts -p 'test_*.py'
python3 scripts/sabotage.py
```
