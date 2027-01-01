# Полный список примеров

Все стенды digital-cookbook со ссылками на статьи. Навигация по категориям — в [README.md](README.md).

## Architecture

| Пример | Описание | Статья |
|---|---|---|
| [`architecture/background-jobs`](architecture/background-jobs) | Фоновые задачи: очередь на PostgreSQL (аренда, SKIP LOCKED, LISTEN/NOTIFY, bloat, потолок), River, планировщик на advisory-локе, k8s CronJob | [статья](https://khorost.tech/architecture/task-queues-background-jobs/) |
| [`architecture/cqrs`](architecture/cqrs) | CQRS на практике: разделение чтения и записи | [статья](https://khorost.tech/architecture/cqrs-in-practice/) |
| [`architecture/distributed-config`](architecture/distributed-config) | etcd, ZooKeeper, Consul, Vault: watch, discovery, dynamic credentials | [статья](https://khorost.tech/architecture/distributed-configuration/) |
| [`architecture/event-coordination`](architecture/event-coordination) | Хореография vs оркестрация | [статья](https://khorost.tech/architecture/choreography-vs-orchestration/) |
| [`architecture/event-payload`](architecture/event-payload) | Notification vs event-carried state transfer | [статья](https://khorost.tech/architecture/event-notification-vs-state-transfer/) |
| [`architecture/event-sourcing`](architecture/event-sourcing) | Event Sourcing на практике: store, агрегаты, проекции | [статья](https://khorost.tech/architecture/event-sourcing-in-practice/) |
| [`architecture/event-sourcing-deep`](architecture/event-sourcing-deep) | Event store вглубь: Postgres, KurrentDB и Kafka на одном домене; границы агрегата, проекции с чекпоинтами, upcasting, given-when-then | [статья](https://khorost.tech/architecture/es-event-store-internals/) |
| [`architecture/grpc`](architecture/grpc) | gRPC на Go и Java перекрёстно, за Angie и Envoy: доходит ли deadline до нижнего звена, останавливается ли стрим после отмены, коды ошибок и паника, порядок интерсепторов, встроенные ретраи, keepalive и GOAWAY, балансировка долгого HTTP/2-соединения за L4 и L7, gRPC-Gateway — счётом исходов | [статья](https://khorost.tech/architecture/grpc-deep-dive/) |
| [`architecture/idempotency`](architecture/idempotency) | Гарантии доставки и идемпотентность (effectively-once) | [статья](https://khorost.tech/architecture/delivery-guarantees-idempotency/) |
| [`architecture/realtime`](architecture/realtime) | WebSocket, SSE и polling на Go и Java за Angie, fan-out через Redis и NATS: байты на событие, буферизация и таймауты прокси, доставка между инстансами, потери при разрыве и догон по Last-Event-ID, медленный клиент, память на соединение — счётом исходов | [статья](https://khorost.tech/architecture/realtime-websockets-sse/) |
| [`architecture/resilience`](architecture/resilience) | Backpressure и load shedding: bounded-очередь, AIMD-лимитер | [статья](https://khorost.tech/architecture/backpressure-load-shedding/) |
| [`architecture/saga`](architecture/saga) | Saga на практике: локальные транзакции + компенсации, оркестрация | [статья](https://khorost.tech/architecture/saga-in-practice/) |
| [`architecture/serialization-formats`](architecture/serialization-formats) | JSON, Avro, Protobuf и JSON Schema на одних и тех же записях: размер и сжатие, эволюция схемы (девять изменений, тихая порча против явного отказа), что нужно иметь под рукой для чтения (реестр схем), и перекрёстное чтение байтов между независимыми Go- и Java-реализациями | [статья](https://khorost.tech/architecture/serialization-formats-json-avro-protobuf/) |
| [`architecture/temporal`](architecture/temporal) | Temporal: durable execution вглубь | [статья](https://khorost.tech/architecture/temporal-durable-workflows/) |
| [`architecture/testing`](architecture/testing) | Тестирование: распределённые системы (Testcontainers), TDD/BDD, flaky-тесты | [статья](https://khorost.tech/architecture/flaky-tests-diagnose-and-fix/) |
| [`architecture/schema-migrators`](architecture/schema-migrators) | goose, Flyway, Liquibase, Atlas и Alembic против PostgreSQL, CockroachDB и Picodata: журнал версий, применение, интроспекция и откат с проверкой состояния базы SQL-запросом; обходные пути для CockroachDB | [статья](https://khorost.tech/architecture/schema-migrators-across-databases/) |
| [`architecture/text-unicode`](architecture/text-unicode) | Одни и те же строки в Go, Rust, Java, Python, Node и C#: что возвращает встроенная «длина» (байты, UTF-16 или code points), графемы эмодзи и хинди, NFC против NFD, турецкая I и ß, наивная обрезка (битый UTF-8, паника Rust, одиночный суррогат), дубли имён без нормализации и гомоглифы; длина и уникальность в PostgreSQL | [статья](https://khorost.tech/architecture/text-unicode-across-languages/) |
| [`architecture/web-frameworks`](architecture/web-frameworks) | Двенадцать приложений с одним API — пары «минимальный — полный» в Go, Rust, Python, Node, Java и C# (net/http и Gin, axum и actix-web, Flask и FastAPI, Express и NestJS, Javalin и Spring Boot, Minimal API и MVC): поведение по умолчанию — 405 или 404, слэш в конце пути, валидация тела, лимит размера, исключение в обработчике и утечка стека, заголовки сервера, соотношение времени старта | [статья](https://khorost.tech/architecture/web-frameworks-across-languages/) |
| [`architecture/api-gateway`](architecture/api-gateway) | API gateway — поведение по умолчанию: Envoy, Kong, Traefik, APISIX и Angie как контроль с одной политикой — нормализация пути, проверка JWT и проброс личности, подделанные заголовки, коды отказа по лимиту, таймауты, X-Forwarded-For | [статья](https://khorost.tech/architecture/api-gateway-patterns/) |

## Databases

| Пример | Описание | Статья |
|---|---|---|
| [`databases/citus`](databases/citus) | Шардирование PostgreSQL через Citus: scatter-gather, колокация против репартиции, референсные таблицы, пагинация, ребаланс | [статья](https://khorost.tech/databases/sharding-in-production/) |
| [`databases/clickhouse`](databases/clickhouse) | ClickHouse и аналитические БД: MergeTree, MV, кластер, S3 | [статья](https://khorost.tech/databases/clickhouse-when-olap/) |
| [`databases/cockroachdb`](databases/cockroachdb) | Распределённый SQL вживую: диапазоны и Raft, HLC и uncertainty, contention и retry, DistSQL-планы, survival goals, апгрейд и миграция с PostgreSQL | [статья](https://khorost.tech/databases/cockroachdb-architecture-ranges-raft/) |
| [`databases/distributed-sql`](databases/distributed-sql) | CockroachDB, YugabyteDB, TiDB и OceanBase под одними замерами: цена операции в раунд-трипах при назначенном RTT между узлами, write skew под уровнем по умолчанию и SERIALIZABLE, совместимость штатным драйвером, отказ узла с лидером | [статья](https://khorost.tech/databases/distributed-sql-newsql/) |
| [`databases/data-access`](databases/data-access) | Сырой SQL и ORM в пяти экосистемах (pgx/GORM, JDBC/Hibernate, Dapper/EF Core, psycopg/SQLAlchemy, pg/Prisma) над одной PostgreSQL: запросы по журналу базы — N+1, пустые связи, UPDATE всех столбцов, частичная запись без транзакции, типы bigint и numeric | [статья](https://khorost.tech/databases/data-access-across-languages/) |
| [`databases/db-indexes`](databases/db-indexes) | Индексы в БД: PostgreSQL, MongoDB, Tarantool | [статья](https://khorost.tech/databases/) |
| [`databases/graph`](databases/graph) | Графовые БД и Go: один и тот же граф платформы в трёх углах (Neo4j, Apache AGE, baseline на PostgreSQL) и одинаковые графовые запросы к каждому | [статья](https://khorost.tech/databases/graph-databases-and-go/) |
| [`databases/identifiers`](databases/identifiers) | Идентификаторы: локальность и bloat UUIDv4/UUIDv7/bigint в PostgreSQL, распределение в Mongo/Scylla, генерация в Go/Java/Rust | [статья](https://khorost.tech/databases/identifiers-index-locality-bloat/) |
| [`databases/mongodb`](databases/mongodb) | MongoDB: глубокое погружение (модель, индексы, репликация, шардирование) | [статья](https://khorost.tech/databases/) |
| [`databases/opensearch`](databases/opensearch) | OpenSearch: кластер, индексы, ingest, полнотекст, ISM, семантика, Dashboards | [статья](https://khorost.tech/infrastructure/opensearch-cluster-ansible/) |
| [`databases/picodata`](databases/picodata) | Picodata: распределённая СУБД на форке ядра Tarantool — плагин на Rust, PostgreSQL wire protocol, вычисления рядом с данными | [статья](https://khorost.tech/databases/picodata-architecture-fork-vs-product/) |
| [`databases/postgres`](databases/postgres) | Клиенты Go/Java/Rust к PostgreSQL: primary+replica+pgbouncer, failover | [статья](https://khorost.tech/databases/postgres-clients-reliability-go-java-rust/) |
| [`databases/postgres-ops`](databases/postgres-ops) | PostgreSQL в проде: репликация и HA на Patroni, пулинг через PgBouncer, партиционирование и bloat, разбор планов; плюс прод-кейс TimescaleDB | [статья](https://khorost.tech/databases/postgres-ha-patroni-replication/) |
| [`databases/redis/client-resilience`](databases/redis/client-resilience) | Клиенты Go/Java/Rust к Redis: Cluster/Sentinel, reconnect и failover | [статья](https://khorost.tech/databases/redis-clients-go-java-rust/) |
| [`databases/redis/deep-dive`](databases/redis/deep-dive) | Redis/Valkey: глубокое погружение (кодировки, event loop, персистентность, Cluster/Sentinel, память, streams/Lua, эксплуатация) | [статья](https://khorost.tech/databases/) |
| [`databases/manticore-vs-opensearch`](databases/manticore-vs-opensearch) | Manticore Search против OpenSearch на одном реальном русском корпусе: совпадение результатов по всему словарю, морфология, ранжирование, латентность с контролем прогрева JVM и порога клиента, память и диск, модель запросов и MySQL-протокол, сохранность записей после SIGKILL | [статья](https://khorost.tech/databases/manticore-search-vs-opensearch/) |
| [`databases/scylladb`](databases/scylladb) | ScyllaDB: глубокое погружение (топология, компакция, LWT, драйверы) | [статья](https://khorost.tech/databases/) |
| [`databases/sqlite`](databases/sqlite) | SQLite против Postgres: цена сетевого хопа, граница одного писателя, litestream и DuckDB | [статья](https://khorost.tech/databases/sqlite-embedded-databases/) |
| [`databases/timeseries`](databases/timeseries) | TimescaleDB, Prometheus и VictoriaMetrics на одних рядах: отсечение чанков, continuous aggregate на свежих, опоздавших и удалённых данных, байт на точку, память на ряд, increase() в двух системах, бесплатные сборки | [статья](https://khorost.tech/databases/timeseries-databases/) |
| [`databases/transactions`](databases/transactions) | Транзакции и изоляция: реляционные, KV/документные, брокеры, мульти-хранилище | [статья](https://khorost.tech/databases/transactions-brokers-rabbitmq-kafka/) |
| [`databases/wal`](databases/wal) | WAL и его аналоги: PostgreSQL, MySQL, MongoDB, SQLite, Redis, CDC/Debezium | [статья](https://khorost.tech/databases/) |
| [`databases/ydb`](databases/ydb) | YDB 26.2: один узел и кластер mirror-3-dc на Kubernetes — таблетки и поколения, деление таблиц, Distributed Storage, отказ вычислительного узла, потеря зоны; дальше — транзакции, YQL, row/column, топики и CDC, эксплуатация | [статья](https://khorost.tech/databases/ydb-architecture-tablets-storage/) |

## Vector databases

| Пример | Описание | Статья |
|---|---|---|
| [`vector-databases/dataset`](vector-databases/dataset) | Общий датасет серии о векторных БД: BEIR Quora (523 тыс. текстов) и FiQA, эмбеддинги self-hosted моделью multilingual-e5-small в контейнере, истина точного перебора top-100 на Go; сборка сверяется с эталонной выборкой по косинусу | [статья](https://khorost.tech/databases/vector-ann-algorithms-deep/) |
| [`vector-databases/ann`](vector-databases/ann) | Алгоритмы приближённого поиска на 523 тыс. эмбеддингов против точного перебора: своя HNSW, IVF-Flat, SQ8 и PQ на Go — recall@10, время, число расстояний и память по ручкам M, ef, nlist, nprobe, m; сверка с Faiss и jvector (Java); недостижимые узлы графа, нерепрезентативное обучение IVF, метрики на ненормированных векторах | [статья](https://khorost.tech/databases/vector-ann-algorithms-deep/) |
| [`vector-databases/pgvector`](vector-databases/pgvector) | pgvector 0.8.7 в PostgreSQL 17 на 523 тыс. эмбеддингов против истины точного перебора: HNSW и IVFFlat (recall, время, размер, maintenance_work_mem), операторы и класс индекса в EXPLAIN, фильтр WHERE при разной селективности с hnsw.iterative_scan и B-tree рядом, halfvec и битовая квантизация с пересчётом; та же выдача через JDBC (Java) | [статья](https://khorost.tech/databases/vector-pgvector-deep/) |
| [`vector-databases/dedicated`](vector-databases/dedicated) | Qdrant 1.19, Milvus 2.6 и Weaviate 1.39 на 523 тыс. эмбеддингов против истины точного перебора: одна конфигурация HNSW — загрузка, индексация, память, recall от ef; фильтр при разной доле (перебор среза против обхода графа, ACORN и sweeping), квантизация int8 в Qdrant, видимость только что вставленных документов (сегменты, Bounded и Strong в Milvus); та же выдача через официальные Java-клиенты | [статья](https://khorost.tech/databases/vector-dedicated-engines/) |
| [`vector-databases/hybrid`](vector-databases/hybrid) | Гибридный поиск на BEIR FiQA и Quora по разметке (nDCG@10, recall@100): FTS PostgreSQL и BM25 Weaviate, вектор e5-small, RRF и взвешенная сумма в SQL, встроенный hybrid Weaviate, cross-encoder поверх RRF; запросы с точными терминами, зависимость суммы скоров от масштаба; метрики сверены с trec_eval, RRF — в SQL, Go и Java | [статья](https://khorost.tech/databases/vector-hybrid-search/) |
| [`vector-databases/filtering`](vector-databases/filtering) | Фильтр, связанный со смыслом запроса (темы k-means), в pgvector и Qdrant; арендаторы — частичные индексы HNSW и графы по арендатору (is_tenant); удаление 30% корпуса — DELETE, VACUUM, REINDEX и оптимизатор Qdrant; согласованность PostgreSQL и Qdrant — двойная запись со сбоями против outbox; та же выдача Qdrant из Java | [статья](https://khorost.tech/databases/vector-filtering-metadata-consistency/) |
| [`vector-databases/operations`](vector-databases/operations) | Эксплуатация pgvector и Qdrant на 523 тыс. эмбеддингов: REINDEX и REINDEX CONCURRENTLY под потоком запросов, переключение алиаса коллекции, pg_dump и снапшот Qdrant с recall после восстановления, мониторинг recall контрольным набором с тремя регрессиями, векторы двух моделей в одной колонке; recall монитора из Java | [статья](https://khorost.tech/databases/vector-operations-and-decision/) |

## Data engineering

| Пример | Описание | Статья |
|---|---|---|
| [`data-engineering/pipelines`](data-engineering/pipelines) | Батч-пайплайн Airflow 3 + dbt + PostgreSQL против эталона генератора: ETL против ELT при смене правила, идемпотентность загрузки и падение посреди неё, интервал данных и ручной запуск в Airflow 3, backfill и depends_on_past, поздние данные и окно пересмотра, повторы задач | [статья](https://khorost.tech/databases/data-batch-pipelines-orchestration/) |
| [`data-engineering/dimensional`](data-engineering/dimensional) | Звёздная схема на dbt + PostgreSQL против эталона генератора: SCD1/2/3 на переездах клиентов (dbt snapshot), гранулярность факта и двойной счёт, полуаддитивные и неаддитивные меры, поздний клиент и переиспользованный id | [статья](https://khorost.tech/databases/dimensional-modeling-warehouse/) |
| [`data-engineering/iceberg`](data-engineering/iceberg) | «Паркет в папке» против Iceberg на одном S3 (SeaweedFS, REST-каталог, Spark и PyIceberg): два писателя, читатель во время записи, удаление строки copy-on-write и merge-on-read, time travel, переименование и повторное добавление колонки, эволюция и скрытое партиционирование, мелкие файлы и обслуживание | [статья](https://khorost.tech/databases/open-table-formats-iceberg-delta/) |
| [`data-engineering/quality`](data-engineering/quality) | Качество данных на dbt + Great Expectations + PostgreSQL против эталона генератора: восемь видов дефектов партии и что каждый набор проверок ловит, fail / warn / карантин — сколько плохих и хороших строк доходит до витрины, контракт модели dbt против смены типа, удаления колонки и смены единиц | [статья](https://khorost.tech/databases/data-quality-contracts/) |
| [`data-engineering/observability`](data-engineering/observability) | Наблюдаемость данных на dbt + OpenLineage (dbt-ol) + Marquez + PostgreSQL против эталона генератора: затронутое ниже по потоку на уровне таблиц и колонок, восемь детекторов (объём, свежесть, схема, распределение; постоянные пороги и пороги по истории) на 14 днях с четырьмя подсаженными инцидентами — пойманные, пропущенные и ложные тревоги; затянувшийся сбой, который детектор по истории выучивает как норму | [статья](https://khorost.tech/databases/data-observability-lineage/) |

## AI / ML

| Пример | Описание | Статья |
|---|---|---|
| [`ai/ml-dataset`](ai/ml-dataset) | Общий датасет серии «Классический ML в проде»: детерминированный поток платежей (2000 пользователей, 120 дней) с захватами аккаунта, новым сегментом трафика с дня 100 и новой схемой мошенничества с дня 105, разметка с задержкой chargeback; эталон признаков «до платежа» и базовая модель | [статья](https://khorost.tech/ai/ml-feature-store-and-skew/) |
| [`ai/ml-features`](ai/ml-features) | Train/serve skew на PostgreSQL и Feast 0.66: батч-признаки SQL против онлайн-кода по той же спецификации — доли расхождений и перевёрнутых решений при нуле ошибок, атрибуция по источникам; граница PIT в Feast, ttl онлайн против офлайн, отставание материализации, утечка будущего при сборке выборки, один путь без feature store | [статья](https://khorost.tech/ai/ml-feature-store-and-skew/) |
| [`ai/ml-registry`](ai/ml-registry) | Реестр моделей на MLflow 3.16 с PostgreSQL и DVC 3.67: какая из пяти частей версии переворачивает решения (срез данных, версия признака, препроцессинг вне артефакта), артефакт skops под тремя старыми scikit-learn, стадии против алиасов, алиас перенесён — запущенный сервинг обслуживает старую версию, сверка «загружено против реестра»; данные в DVC и прямо в git | [статья](https://khorost.tech/ai/ml-model-registry-versioning/) |
| [`ai/ml-serving`](ai/ml-serving) | Онлайн-инференс на BentoML 1.4: модель в процессе против сервиса по HTTP, холодный старт и запросы до готовности, адаптивный батчинг при 1, 8 и 64 клиентах (выигрыш и отказы 503), воркеры против GIL, три политики клиента при медленной модели — ноль вместо оценки, запасное правило, явная ошибка; соотношения, а не миллисекунды | [статья](https://khorost.tech/ai/ml-online-inference-serving/) |
| [`ai/ml-drift`](ai/ml-drift) | Дрейф данных на модели серии: PSI признаков и оценок, доля флагов, значения вне диапазона и качество по разметке с задержкой на днях 75–119 с заложенными сдвигами; ложные тревоги от опорного окна с прогревом и от сезонности (Evidently 0.7 по умолчанию против опорного окна того же дня недели); метрики в Prometheus 3.15 и тревога по PromQL | [статья](https://khorost.tech/ai/ml-data-drift-monitoring/) |
| [`ai/ml-retraining`](ai/ml-retraining) | Переобучение модели серии на Airflow 3.3 (задачи обучения в отдельном окружении): триггеры расписания, дрейфа и разметки против дня, когда новую схему мошенничества можно выучить; кандидат лучше в среднем и хуже на захватах аккаунта при бюджете флагов 1 %, ворота по среднему и по сегментам, тень и канарейка с задержкой разметки; воспроизводимость прогона и откат модели без признаков | [статья](https://khorost.tech/ai/ml-retraining-pipeline/) |

## Messaging

| Пример | Описание | Статья |
|---|---|---|
| [`messaging/data-streaming`](messaging/data-streaming) | Сквозной пайплайн: PostgreSQL → Debezium/Kafka Connect → Kafka → Kafka Streams → ClickHouse | [статья](https://khorost.tech/messaging/streaming-pipeline-cdc-to-clickhouse/) |
| [`messaging/flink`](messaging/flink) | Apache Flink 1.20 через Flink SQL: event-time, state, exactly-once | [статья](https://khorost.tech/messaging/flink-model-event-time-watermarks/) |
| [`messaging/kafka`](messaging/kafka) | Kafka: глубокое погружение (клиенты, ecosystem, MM2, ops, EOS) | [статья](https://khorost.tech/messaging/) |
| [`messaging/nats`](messaging/nats) | NATS 2.12: Core, JetStream, кластер, гео, безопасность, клиенты | [статья](https://khorost.tech/messaging/nats-core-subjects-request-reply/) |
| [`messaging/rabbitmq`](messaging/rabbitmq) | RabbitMQ 4.x: HA-кластер (quorum, DLQ, federation) и Streams | [статья](https://khorost.tech/messaging/rabbitmq-ha-cluster-quorum-failover/) |

## Go

| Пример | Описание | Статья |
|---|---|---|
| [`go/asm`](go/asm) | Go assembly: dot product на AVX2/NEON, avo, ускорение ×3.88 | [статья](https://khorost.tech/go/) |
| [`go/concurrency`](go/concurrency) | Конкурентность в Go: горутины/каналы, sync, модель памяти, паттерны, отладка гонок | [статья](https://khorost.tech/go/go-concurrency-goroutines-channels/) |
| [`go/context`](go/context) | Контекст в Go: отмена, дедлайны, WithCancelCause, request-scoped values | [статья](https://khorost.tech/go/go-context/) |
| [`go/fundamentals`](go/fundamentals) | Основы Go вглубь: ошибки, интерфейсы, слайсы/карты, методы/ресиверы | [статья](https://khorost.tech/go/go-interfaces/) |
| [`go/generics`](go/generics) | Дженерики Go на бенчмарках: generic vs interface{} vs рукопись, dispatch, размер бинаря | [статья](https://khorost.tech/go/go-generics/) |
| [`go/golangci-lint`](go/golangci-lint) | golangci-lint v2 счётом находок по размеченным дефектам: набор по умолчанию, курируемый конфиг, обрезка вывода, исключения, //nolint, new-from-rev, своё правило как module plugin; тренажёр L1–L4 | [статья](https://khorost.tech/go/go-golangci-lint/) |
| [`go/goroutine-leak-profile`](go/goroutine-leak-profile) | Пять классов утечек горутин и инструменты диагностики: pprof/goroutine, профиль goroutineleak из Go 1.27 и goleak; трейсбеки с pprof-метками | [статья](https://khorost.tech/go/go-goroutine-leak-profile/) |
| [`go/iterators`](go/iterators) | Итераторы Go 1.23: iter.Seq/Seq2, iter.Pull, cleanup при break, бенчи | [статья](https://khorost.tech/go/go-iterators/) |
| [`go/json-v2`](go/json-v2) | Три конфигурации JSON-движка Go 1.27 на одном payload: прежний движок (nojsonv2), encoding/json поверх v2 без правок кода и явный encoding/json/v2; строгость и стриминг через jsontext | [статья](https://khorost.tech/go/go-json-v2/) |
| [`go/memory`](go/memory) | Память Go: escape-анализ (go build -gcflags=-m), стек vs куча | [статья](https://khorost.tech/go/go-memory-stack-heap-escape/) |
| [`go/net-http`](go/net-http) | Сервисы на стандартном net/http: роутинг 1.22, middleware, таймауты, graceful shutdown | [статья](https://khorost.tech/go/go-net-http/) |
| [`go/orm-gorm-vs-jet`](go/orm-gorm-vs-jet) | ORM в Go: GORM vs go-jet | [статья](https://khorost.tech/go/go-orm-gorm-vs-go-jet/) |
| [`go/reflect`](go/reflect) | Цена рефлексии: три «закона», чтение/запись полей, теги, бенчи | [статья](https://khorost.tech/go/go-reflect/) |
| [`go/slog`](go/slog) | Структурированное логирование log/slog: хендлеры, группы, ContextHandler, бенчи | [статья](https://khorost.tech/go/go-slog/) |
| [`go/testing`](go/testing) | Тестирование в Go: ручные фейки, httptest, интеграционные тесты через testcontainers-go (Postgres + Redis), детектор гонок | [статья](https://khorost.tech/go/go-testing/) |

## Java

| Пример | Описание | Статья |
|---|---|---|
| [`java/deep-dive`](java/deep-dive) | Java: глубокое погружение (JDK 25): virtual threads, Spring/Quarkus, GraalVM, JFR, Kafka EOS | [статья](https://khorost.tech/java/java-backend-and-containers-introduction/) |

## Scala

| Пример | Описание | Статья |
|---|---|---|
| [`scala/deep-dive`](scala/deep-dive) | Scala 3.9: сервис заказов на JDK-сервере, Cats Effect + http4s и ZIO + ZIO-HTTP; близнецы на Java и Kotlin — что ловит компилятор, размер рантайма, время компиляции, старт и память | [статья](https://khorost.tech/scala/scala-jvm-and-functional-backend/) |

## Performance

| Пример | Описание | Статья |
|---|---|---|
| [`performance/compression`](performance/compression) | Кодеки сжатия на общем корпусе и нескольких профилях раскладки данных (NDJSON, поток мелких сообщений): размер против скорости | [статья](https://khorost.tech/performance/compression-tradeoffs/) |
| [`performance/crypto-rsa-regression`](performance/crypto-rsa-regression) | Регрессия crypto/rsa в Go 1.20: одинаковые бенчмарки на шести версиях Go, просадка публичных verify/encrypt в 5–7 раз, benchstat и CI-гейт | [статья](https://khorost.tech/performance/go-crypto-rsa-regression/) |
| [`performance/highload-lowlatency`](performance/highload-lowlatency) | Highload под SLA < 300 мс: HAProxy L7 (h2c) + пул Go/Java-бэкендов, L4 vs L7 | [статья](https://khorost.tech/performance/latency-budget-and-transport/) |
| [`performance/inmemory`](performance/inmemory) | Вычисления в оперативной памяти: Redis, Tarantool, Picodata, Aerospike, Ignite и etcd на общем наборе сценариев | [статья](https://khorost.tech/performance/inmemory-computing-landscape-tradeoffs/) |
| [`performance/memory-management`](performance/memory-management) | Управление памятью поперёк языков: куча и стек, сборка мусора против ручного управления — на одной задаче | [статья](https://khorost.tech/performance/memory-management-across-languages/) |
| [`performance/probabilistic`](performance/probabilistic) | Вероятностные структуры: Bloom и родственники | [статья](https://khorost.tech/performance/bloom-filters-probabilistic-structures/) |
| [`performance/testcontainers-template-db`](performance/testcontainers-template-db) | Шаблонная база вместо контейнера на каждый тест: CREATE DATABASE ... TEMPLATE, замеры ×10 и ×36, границы приёма (права, FORCE, размер шаблона) | [статья](https://khorost.tech/performance/testcontainers-template-db/) |
| [`performance/load-testing`](performance/load-testing) | Нагрузочное тестирование и хаос: k6, Gatling, Locust, wrk, wrk2, vegeta, oha, hey против сервиса-эталона — открытая и закрытая модель, coordinated omission, виды тестов, потолок генераторов, Toxiproxy | [статья](https://khorost.tech/performance/load-testing-chaos/) |
| [`performance/data-oriented`](performance/data-oriented) | Data-oriented design и CPU-кэши: одни и те же ядра на C и Go на Apple M5 и AMD Zen 4 — ступени иерархии кэшей, AoS против SoA и среза указателей, false sharing по расстоянию, ветвления и cmov, аппаратные счётчики perf | [статья](https://khorost.tech/performance/data-oriented-design-cpu-cache/) |

## Infrastructure

| Пример | Описание | Статья |
|---|---|---|
| [`infrastructure/ansible`](infrastructure/ansible) | Деплой Docker Compose стека через Ansible: docker_compose_v2, vault | [статья](https://khorost.tech/infrastructure/ansible-docker-compose-deploy/) |
| [`infrastructure/cicd`](infrastructure/cicd) | CI-пайплайн (кэш, reusable workflows, matrix, OIDC), zero-downtime миграции (expand-contract, блокирующий DDL) и release engineering (semver/changelog, DORA) | [статья](https://khorost.tech/infrastructure/ci-pipeline-github-actions/) |
| [`infrastructure/proxmox`](infrastructure/proxmox) | Terraform для Proxmox: VM/LXC, cloud-init, for_each | [статья](https://khorost.tech/infrastructure/proxmox-terraform-vm-automation/) |
| [`infrastructure/terraform`](infrastructure/terraform) | Стык Terraform → Ansible: docker-хост + firewall + inventory | [статья](https://khorost.tech/infrastructure/terraform-docker-hosts-and-networks/) |

## eBPF

| Пример | Описание | Статья |
|---|---|---|
| [`ebpf/fundamentals`](ebpf/fundamentals) | Основы eBPF на cilium/ebpf (Go) и bpftrace против счёта нагрузки: tracepoint, kprobe, fentry, uprobe и uretprobe (ловушки Go — двойной uprobe и падение uretprobe при росте стека), карты под конкуренцией (гонка в hash, per-CPU, потери ring buffer), вердикты verifier на 12 программах, CO-RE на переименованном поле task_struct | [статья](https://khorost.tech/infrastructure/ebpf-fundamentals/) |
| [`ebpf/observability`](ebpf/observability) | Наблюдаемость через eBPF против эталона генератора: Beyla против OTEL SDK на Go-сервисе (маршруты, статусы, gRPC, SQL, имена маршрутов без шаблона, связь спанов, прогрев после прицепления), eBPF-профилировщик Alloy → Pyroscope против заданной доли CPU (Go 1.26 и 1.27, с символами и без, потеря вызывающего у листовой функции на arm64), цена — счётчики ядра программ Beyla | [статья](https://khorost.tech/infrastructure/ebpf-observability/) |
| [`ebpf/network-security`](ebpf/network-security) | eBPF на сетевом пути против счёта пакетов и сервисов: блокировка адресов через XDP (native и generic), tc ingress и iptables на cilium/ebpf (Go) — дошедшие пакеты, счётчики программы, что видит tcpdump, обновление карты на лету; Cilium в kind с заменой kube-proxy против kube-proxy — карта балансировщика, правила iptables, eBPF-программы на интерфейсах | [статья](https://khorost.tech/infrastructure/ebpf-network-security/) |

## Rust

| Пример | Описание | Статья |
|---|---|---|
| [`rust/docker-minimal`](rust/docker-minimal) | Rust: минимальные Docker-образы | [статья](https://khorost.tech/rust/rust-docker-minimal-images/) |
| [`rust/production`](rust/production) | Rust в production: каркас надёжного сервиса | [статья](https://khorost.tech/rust/rust-production-patterns/) |
| [`rust/testing`](rust/testing) | Тестирование в Rust: шесть приёмов на том же домене, что и стенд across-languages — сравнение с Go, Java и Python напрямую | [статья](https://khorost.tech/rust/rust-testing/) |
| [`rust/tokio`](rust/tokio) | Rust async: Tokio на практике | [статья](https://khorost.tech/rust/rust-async-tokio/) |
| [`rust/web-frameworks`](rust/web-frameworks) | Rust web-фреймворки: Axum vs Actix | [статья](https://khorost.tech/rust/rust-web-frameworks/) |

## Docker

| Пример | Описание | Статья |
|---|---|---|
| [`docker/rootless`](docker/rootless) | Rootful vs rootless Docker на живом стенде | [статья](https://khorost.tech/docker/rootless-docker/) |

## Observability

| Пример | Описание | Статья |
|---|---|---|
| [`observability/log-backends`](observability/log-backends) | Три бэкенда логов на одном потоке: Loki, OpenSearch и VictoriaLogs получают одно и то же событие через один Vector с тремя синками. Замеры объёма на диске, памяти в покое и под нагрузкой, поведения при высококардинальном поле (Loki упирается в лимит потоков и отвечает 429) и разницы между значениями по умолчанию и настроенной конфигурацией | [статья](https://khorost.tech/observability/log-backends-loki-opensearch-victorialogs/) |
| [`observability/practice-stack`](observability/practice-stack) | Четыре сигнала на одном стенде: OTel-инструментирование Go и Java, распределённый трейсинг, корреляция логов, метрики RED/USE с правилами записи, SLO с multi-window burn-rate алертами и Alertmanager, непрерывное профилирование в Pyroscope — девять самопроверок с точными критериями | [статья](https://khorost.tech/observability/otel-instrumentation-go-java/) |
| [`observability/vector-pipeline`](observability/vector-pipeline) | Сквозной контур логов на Vector 0.57: file source с checkpoints, VRL-парсинг и фильтрация, транспорт NATS/Kafka, доставка в OpenSearch 3.5.0, дисковые буферы и подтверждения; семь замеров со скриптами | [статья](https://khorost.tech/observability/vector-data-pipeline/) |
| [`observability/vector-vs-collector`](observability/vector-vs-collector) | Vector, OpenTelemetry Collector и Fluent Bit на одном потоке логов: конфигурация, поведение под нагрузкой, сравнение | [статья](https://khorost.tech/observability/vector-vs-otel-collector/) |

## Zig

| Пример | Описание | Статья |
|---|---|---|
| [`zig/hello-comptime`](zig/hello-comptime) | Zig: comptime и позиционирование среди C/Rust/C++ | [статья](https://khorost.tech/zig/zig-positioning-among-c-rust-cpp/) |

## C++

| Пример | Описание | Статья |
|---|---|---|
| [`cpp/build-and-package`](cpp/build-and-package) | Сборка и упаковка сервиса на C++: vcpkg против Conan против системного пакета, воспроизводимость сборки, статическая линковка и разрешение имён, размеры бинарника и образа рядом с Go и Rust | [статья](https://khorost.tech/cpp/cpp-modern-backend-and-systems/) |
| [`cpp/service-and-postgres`](cpp/service-and-postgres) | Три слоя HTTP над одним сервисом на C++ (Boost.Beast на корутинах, Drogon, Crow) и PostgreSQL: занимает ли рабочую единицу ожидание в базе, сколько соединений открыто на самом деле при названном размере пула, что из запроса видно снаружи — параметр или вклеенная величина, переживает ли запрос уход клиента, и почему занятость приходится читать счётчиком, а не выводить из времени ответа | [статья](https://khorost.tech/cpp/cpp-async-coroutines-asio/) |
| [`cpp/correctness-and-operations`](cpp/correctness-and-operations) | Засеянные дефекты против санитайзеров, valgrind и фаззера; бенчмарк, у которого компилятор выкинул измеряемую работу; корректное завершение по SIGTERM и отказ на старте при битой конфигурации; дескрипторы на пути ошибки, JSON-логи и покрытие строк при живой ошибке — счёт исходов, без замеров скорости | [статья](https://khorost.tech/cpp/cpp-production-patterns/) |

## Kubernetes

| Пример | Описание | Статья |
|---|---|---|
| [`kubernetes/architecture`](kubernetes/architecture) | Архитектура Kubernetes на живом кластере: из чего состоит control plane, кто ведущий, что происходит между kubectl apply и запущенным контейнером | [статья](https://khorost.tech/kubernetes/k8s-architecture-control-plane/) |
| [`kubernetes/autoscaling`](kubernetes/autoscaling) | Автоскейлинг: HPA, VPA и KEDA на управляемой бизнес-метрике — от источника метрики до решения о масштабировании | [статья](https://khorost.tech/kubernetes/k8s-autoscaling-hpa-vpa-keda/) |
| [`kubernetes/gitops`](kubernetes/gitops) | GitOps с ArgoCD: sync, self-heal и progressive delivery — со своим ArgoCD и своим git-сервером как источником правды | [статья](https://khorost.tech/kubernetes/k8s-gitops-argocd-progressive/) |
| [`kubernetes/hardening`](kubernetes/hardening) | Hardening подов на контрасте уровней: securityContext, Linux capabilities, Pod Security Standards, seccomp, user namespaces | [статья](https://khorost.tech/kubernetes/k8s-pod-security-hardening/) |
| [`kubernetes/networking`](kubernetes/networking) | Сеть в Kubernetes: датаплейн Cilium без kube-proxy, сетевые политики L3/L4 и L7, наблюдаемость через Hubble | [статья](https://khorost.tech/kubernetes/k8s-networking-cilium-mesh/) |
| [`kubernetes/operators`](kubernetes/operators) | Операторы и CRD на живом production-операторе cert-manager: цепочка Certificate → CertificateRequest → Secret и поддержание желаемого состояния | [статья](https://khorost.tech/kubernetes/k8s-operators-crd/) |
| [`kubernetes/resources`](kubernetes/resources) | Ресурсы и QoS: requests/limits, throttling и OOMKill, ограждения namespace (ResourceQuota, LimitRange), рекомендации VPA | [статья](https://khorost.tech/kubernetes/k8s-resources-requests-limits-qos/) |
| [`kubernetes/scheduling`](kubernetes/scheduling) | Планирование подов: фильтрация и скоринг узлов, affinity, тейнты и приоритеты — продолжение стенда architecture | [статья](https://khorost.tech/kubernetes/k8s-pod-scheduling-affinity-taints/) |
| [`kubernetes/secrets`](kubernetes/secrets) | Секреты в Kubernetes: чем base64 не является, и какие механизмы закрывают разрыв — Sealed Secrets и External Secrets | [статья](https://khorost.tech/kubernetes/k8s-secrets-sealed-external/) |
| [`kubernetes/stateful`](kubernetes/stateful) | StatefulSet и хранилище: собственный том на реплику, стабильная идентичность подов, изоляция данных между репликами | [статья](https://khorost.tech/kubernetes/k8s-stateful-storage/) |

## Security

| Пример | Описание | Статья |
|---|---|---|
| [`security/auth`](security/auth) | Авторизация: opaque-сессии против JWT, refresh и ротация, вход с нескольких устройств, OIDC-потоки, TOTP и WebAuthn | [статья](https://khorost.tech/security/auth-session-models-opaque-vs-jwt/) |
| [`security/keycloak`](security/keycloak) | Keycloak как готовый IdP: realms и clients, потоки аутентификации, деплой и интеграция сервисов | [статья](https://khorost.tech/security/keycloak-when-to-use-idp/) |
| [`security/pixelsmash`](security/pixelsmash) | CVE-2026-8461 в декодерах FFmpeg: оборонительный стенд — аудит-скрипты и песочница для декодирования недоверенного видео | [статья](https://khorost.tech/security/pixelsmash-ffmpeg/) |
| [`security/tls-fundamentals`](security/tls-fundamentals) | Фундамент TLS: матрица сломов цепочки доверия на четырёх клиентах, взаимное рукопожатие, имя сервера открытым текстом до шифрования, метка о понижении версии, число сообщений в 1.2 против 1.3 | [статья](https://khorost.tech/security/tls-fundamentals/) |
| [`security/mtls`](security/mtls) | mTLS между сервисами на Go и Java: identity по SPIFFE ID против проверки одной цепочки, отзыв по CRL и просроченный CRL, ротация серверного сертификата без перезапуска, обновление cert-manager и когда его видит под | [статья](https://khorost.tech/security/backend-mtls-certificates/) |
| [`security/vault`](security/vault) | Vault 2.1 на практике: где остаётся секрет из env и слоя образа, версии KV, креды PostgreSQL с lease и отзывом при открытом соединении, transit с ротацией ключа, AppRole, Kubernetes auth против JWT auth при удалённом ServiceAccount, Vault Agent и приложение, которое не перечитывает креды | [статья](https://khorost.tech/security/backend-secrets-vault/) |
| [`security/supply-chain`](security/supply-chain) | Цепочка поставки на практике: SBOM от Syft и Trivy и модули Go из бинарника, Trivy против Grype на одних образах, подпись cosign по дайджесту и перезаписанный тег, go.sum и -mod=readonly, provenance BuildKit, Sigstore policy-controller в кластере и подпись cosign 3, которую он не видит | [статья](https://khorost.tech/security/backend-supply-chain-sbom-cosign/) |
| [`security/untrusted-input`](security/untrusted-input) | Недоверенный ввод: инвентаризация источников, обнаружение тихого повреждения данных и трёхролевой конвейер обработки файлов с изоляцией | [статья](https://khorost.tech/security/vendored-dependencies-blind-spot/) |
| [`security/owasp-api`](security/owasp-api) | Контракт авторизации, DTO, границы ресурсов и инвентаризация API | 🔜 скоро |
| [`security/authz-models`](security/authz-models) | RBAC, ABAC и ReBAC на одних сценариях, забытая проверка против RLS, изоляция арендаторов в PostgreSQL и настройка сессии в пуле | [статья](https://khorost.tech/security/authz-models-rbac-abac-rebac/) |
| [`security/policy-engines`](security/policy-engines) | Одна политика на OPA, Casbin и Cedar: совпадение с эталоном, задержка библиотеки и сервера, свежесть при bundle, push и кеше, отказ PDP, опечатка в политике со схемой и без | [статья](https://khorost.tech/security/authz-policy-engines-opa-casbin-cedar/) |
| [`security/zanzibar`](security/zanzibar) | SpiceDB и OpenFGA на одной модели: проверка против эталона, обратный индекс, new enemy при квантовании ревизий и с ZedToken, кортежи против материализованного списка доступа | [статья](https://khorost.tech/security/authz-fine-grained-zanzibar-spicedb/) |

## Languages

| Пример | Описание | Статья |
|---|---|---|
| [`lang/brainfuck`](lang/brainfuck) | Интерпретатор brainfuck на Go (~110 строк) как универсальная машина размером с экран — и замер разрыва выразительности | [статья](https://khorost.tech/lang/turing-completeness-and-expressiveness/) |

## Python

| Пример | Описание | Статья |
|---|---|---|
| [`python/concurrency`](python/concurrency) | GIL, asyncio, потоки и процессы: где GIL связывает счётную задачу, что даёт сборка без GIL и чем за неё платят; профилирование cProfile против py-spy | [статья](https://khorost.tech/python/python-asyncio-and-gil/) |
| [`python/data-access`](python/data-access) | SQLAlchemy 2.0 против голого asyncpg: сколько стоит каждый слой доступа и когда эта цена перестаёт существовать; N+1 в запросах, а не в миллисекундах; что видит автогенерация Alembic и возвращает ли откат схему назад | [статья](https://khorost.tech/python/python-data-access-sqlalchemy/) |
| [`python/tooling`](python/tooling) | uv, Poetry и pip на одном наборе зависимостей в трёх состояниях кэша; шесть стратегий сборки образа при побайтово одинаковом ответе; кто ловит подсунутый дефект — моки, фейк на SQLite, настоящая база в контейнере и property-based тест | [статья](https://khorost.tech/python/python-packaging-uv-poetry/) |
| [`python/typing-and-data`](python/typing-and-data) | Кто ловит подсунутый дефект — mypy, mypy --strict, pyright, pydantic на границе и голое выполнение; и кто не полез в данные, которые ответу не нужны: лишние разделы Parquet сделаны нечитаемыми, дошедший до ответа тем самым доказал, что в них не заглядывал. Времени этот стенд не меряет вовсе | [статья](https://khorost.tech/python/python-modern-typing/) |
| [`python/web`](python/web) | FastAPI, Django и Flask на побайтово одинаковых ответах: во что обходится сам фреймворк и когда это перестаёт быть заметно; воркеры, корректное завершение, отказ на старте | [статья](https://khorost.tech/python/python-web-frameworks/) |

## Capstone

| Пример | Описание | Статья |
|---|---|---|
| [`capstone/shortlinks`](capstone/shortlinks) | Сервис коротких ссылок (Go) и consumer аналитики (Java) от кода до кластера: валидация конфигурации, graceful shutdown, singleflight против залпа промахов кэша; брокер недоступен, outbox против прямой публикации, идемпотентный consumer при падении до ack; distroless, воспроизводимая сборка, SBOM fat-jar, подпись cosign, Trivy; выкатка без потерь, KEDA по лагу JetStream и self-heal ArgoCD на k8s-volga; трейс Go → NATS → Java, burn-rate SLO и насыщение пула соединений под нагрузкой | [статья](https://khorost.tech/capstone/capstone-service-overview-and-code/) |

