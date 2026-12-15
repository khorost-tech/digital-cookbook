# Vector databases — примеры

Векторный поиск: алгоритмы ANN, pgvector, выделенные движки (Qdrant, Milvus, Weaviate), гибридный поиск, фильтрация и эксплуатация — на общем датасете и истине точного перебора.

| Стенд | Описание | Статья |
|---|---|---|
| [`dataset/`](dataset/) | Общий датасет серии о векторных БД: BEIR Quora (523 тыс. текстов) и FiQA, эмбеддинги self-hosted моделью multilingual-e5-small в контейнере, истина точного перебора top-100 на Go; сборка сверяется с эталонной выборкой по косинусу | [статья](https://khorost.tech/databases/vector-ann-algorithms-deep/) |
| [`ann/`](ann/) | Алгоритмы приближённого поиска на 523 тыс. эмбеддингов против точного перебора: своя HNSW, IVF-Flat, SQ8 и PQ на Go — recall@10, время, число расстояний и память по ручкам M, ef, nlist, nprobe, m; сверка с Faiss и jvector (Java); недостижимые узлы графа, нерепрезентативное обучение IVF, метрики на ненормированных векторах | [статья](https://khorost.tech/databases/vector-ann-algorithms-deep/) |
| [`pgvector/`](pgvector/) | pgvector 0.8.7 в PostgreSQL 17 на 523 тыс. эмбеддингов против истины точного перебора: HNSW и IVFFlat (recall, время, размер, maintenance_work_mem), операторы и класс индекса в EXPLAIN, фильтр WHERE при разной селективности с hnsw.iterative_scan и B-tree рядом, halfvec и битовая квантизация с пересчётом; та же выдача через JDBC (Java) | [статья](https://khorost.tech/databases/vector-pgvector-deep/) |
| [`dedicated/`](dedicated/) | Qdrant 1.19, Milvus 2.6 и Weaviate 1.39 на 523 тыс. эмбеддингов против истины точного перебора: одна конфигурация HNSW — загрузка, индексация, память, recall от ef; фильтр при разной доле (перебор среза против обхода графа, ACORN и sweeping), квантизация int8 в Qdrant, видимость только что вставленных документов (сегменты, Bounded и Strong в Milvus); та же выдача через официальные Java-клиенты | [статья](https://khorost.tech/databases/vector-dedicated-engines/) |
| [`hybrid/`](hybrid/) | Гибридный поиск на BEIR FiQA и Quora по разметке (nDCG@10, recall@100): FTS PostgreSQL и BM25 Weaviate, вектор e5-small, RRF и взвешенная сумма в SQL, встроенный hybrid Weaviate, cross-encoder поверх RRF; запросы с точными терминами, зависимость суммы скоров от масштаба; метрики сверены с trec_eval, RRF — в SQL, Go и Java | [статья](https://khorost.tech/databases/vector-hybrid-search/) |
| [`filtering/`](filtering/) | Фильтр, связанный со смыслом запроса (темы k-means), в pgvector и Qdrant; арендаторы — частичные индексы HNSW и графы по арендатору (is_tenant); удаление 30% корпуса — DELETE, VACUUM, REINDEX и оптимизатор Qdrant; согласованность PostgreSQL и Qdrant — двойная запись со сбоями против outbox; та же выдача Qdrant из Java | [статья](https://khorost.tech/databases/vector-filtering-metadata-consistency/) |
| [`operations/`](operations/) | Эксплуатация pgvector и Qdrant на 523 тыс. эмбеддингов: REINDEX и REINDEX CONCURRENTLY под потоком запросов, переключение алиаса коллекции, pg_dump и снапшот Qdrant с recall после восстановления, мониторинг recall контрольным набором с тремя регрессиями, векторы двух моделей в одной колонке; recall монитора из Java | [статья](https://khorost.tech/databases/vector-operations-and-decision/) |

---

Навигация: [все категории](../README.md) · [полный список примеров](../INDEX.md)
