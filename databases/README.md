# Databases — примеры

Реляционные, документные, колоночные и KV-хранилища, поиск, индексы, транзакции, WAL.

| Стенд | Описание | Статья |
|---|---|---|
| [`citus/`](citus/) | Шардирование PostgreSQL через Citus: scatter-gather, колокация против репартиции, референсные таблицы, пагинация, ребаланс | [статья](https://khorost.tech/databases/sharding-in-production/) |
| [`clickhouse/`](clickhouse/) | ClickHouse и аналитические БД: MergeTree, MV, кластер, S3 | [статья](https://khorost.tech/databases/clickhouse-when-olap/) |
| [`cockroachdb/`](cockroachdb/) | Распределённый SQL вживую: диапазоны и Raft, HLC и uncertainty, contention и retry, DistSQL-планы, survival goals, апгрейд и миграция с PostgreSQL | [статья](https://khorost.tech/databases/cockroachdb-architecture-ranges-raft/) |
| [`distributed-sql/`](distributed-sql/) | CockroachDB, YugabyteDB, TiDB и OceanBase под одними замерами: цена операции в раунд-трипах при назначенном RTT между узлами, write skew под уровнем по умолчанию и SERIALIZABLE, совместимость штатным драйвером, отказ узла с лидером | [статья](https://khorost.tech/databases/distributed-sql-newsql/) |
| [`data-access/`](data-access/) | Сырой SQL и ORM в пяти экосистемах (pgx/GORM, JDBC/Hibernate, Dapper/EF Core, psycopg/SQLAlchemy, pg/Prisma) над одной PostgreSQL: запросы по журналу базы — N+1, пустые связи, UPDATE всех столбцов, частичная запись без транзакции, типы bigint и numeric | [статья](https://khorost.tech/databases/data-access-across-languages/) |
| [`db-indexes/`](db-indexes/) | Индексы в БД: PostgreSQL, MongoDB, Tarantool | [статья](https://khorost.tech/databases/) |
| [`graph/`](graph/) | Графовые БД и Go: один и тот же граф платформы в трёх углах (Neo4j, Apache AGE, baseline на PostgreSQL) и одинаковые графовые запросы к каждому | [статья](https://khorost.tech/databases/graph-databases-and-go/) |
| [`identifiers/`](identifiers/) | Идентификаторы: локальность и bloat UUIDv4/UUIDv7/bigint в PostgreSQL, распределение в Mongo/Scylla, генерация в Go/Java/Rust | [статья](https://khorost.tech/databases/identifiers-index-locality-bloat/) |
| [`mongodb/`](mongodb/) | MongoDB: глубокое погружение (модель, индексы, репликация, шардирование) | [статья](https://khorost.tech/databases/) |
| [`opensearch/`](opensearch/) | OpenSearch: кластер, индексы, ingest, полнотекст, ISM, семантика, Dashboards | [статья](https://khorost.tech/infrastructure/opensearch-cluster-ansible/) |
| [`picodata/`](picodata/) | Picodata: распределённая СУБД на форке ядра Tarantool — плагин на Rust, PostgreSQL wire protocol, вычисления рядом с данными | [статья](https://khorost.tech/databases/picodata-architecture-fork-vs-product/) |
| [`postgres/`](postgres/) | Клиенты Go/Java/Rust к PostgreSQL: primary+replica+pgbouncer, failover | [статья](https://khorost.tech/databases/postgres-clients-reliability-go-java-rust/) |
| [`postgres-ops/`](postgres-ops/) | PostgreSQL в проде: репликация и HA на Patroni, пулинг через PgBouncer, партиционирование и bloat, разбор планов; плюс прод-кейс TimescaleDB | [статья](https://khorost.tech/databases/postgres-ha-patroni-replication/) |
| [`redis/client-resilience/`](redis/client-resilience/) | Клиенты Go/Java/Rust к Redis: Cluster/Sentinel, reconnect и failover | [статья](https://khorost.tech/databases/redis-clients-go-java-rust/) |
| [`redis/deep-dive/`](redis/deep-dive/) | Redis/Valkey: глубокое погружение (кодировки, event loop, персистентность, Cluster/Sentinel, память, streams/Lua, эксплуатация) | [статья](https://khorost.tech/databases/) |
| [`manticore-vs-opensearch/`](manticore-vs-opensearch/) | Manticore Search против OpenSearch на одном реальном русском корпусе: совпадение результатов по всему словарю, морфология, ранжирование, латентность с контролем прогрева JVM и порога клиента, память и диск, модель запросов и MySQL-протокол, сохранность записей после SIGKILL | [статья](https://khorost.tech/databases/manticore-search-vs-opensearch/) |
| [`scylladb/`](scylladb/) | ScyllaDB: глубокое погружение (топология, компакция, LWT, драйверы) | [статья](https://khorost.tech/databases/) |
| [`sqlite/`](sqlite/) | SQLite против Postgres: цена сетевого хопа, граница одного писателя, litestream и DuckDB | [статья](https://khorost.tech/databases/sqlite-embedded-databases/) |
| [`timeseries/`](timeseries/) | TimescaleDB, Prometheus и VictoriaMetrics на одних рядах: отсечение чанков, continuous aggregate на свежих, опоздавших и удалённых данных, байт на точку, память на ряд, increase() в двух системах, бесплатные сборки | [статья](https://khorost.tech/databases/timeseries-databases/) |
| [`transactions/`](transactions/) | Транзакции и изоляция: реляционные, KV/документные, брокеры, мульти-хранилище | [статья](https://khorost.tech/databases/transactions-brokers-rabbitmq-kafka/) |
| [`wal/`](wal/) | WAL и его аналоги: PostgreSQL, MySQL, MongoDB, SQLite, Redis, CDC/Debezium | [статья](https://khorost.tech/databases/) |
| [`ydb/`](ydb/) | YDB 26.2: один узел и кластер mirror-3-dc на Kubernetes — таблетки и поколения, деление таблиц, Distributed Storage, отказ вычислительного узла, потеря зоны; дальше — транзакции, YQL, row/column, топики и CDC, эксплуатация | [статья](https://khorost.tech/databases/ydb-architecture-tablets-storage/) |

---

Навигация: [все категории](../README.md) · [полный список примеров](../INDEX.md)
