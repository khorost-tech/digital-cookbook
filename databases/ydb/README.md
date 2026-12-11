# Стенд: YDB — глубокое погружение

Стенд к серии [«YDB: глубокое погружение»](https://khorost.tech/databases/ydb-architecture-tablets-storage/) на
khorost.tech. Каждая статья — свой подкаталог со своими осями, гипотезами и фикстурами; общие части — в корне.

| каталог | статья | что внутри |
|---|---|---|
| `01-architecture` | Архитектура: tablets, Distributed Storage и дезагрегация | таблетки DataShard на партицию, перезапуск и поколение, деление по размеру, хранилище; кластер: mirror-3-dc, отказ вычислительного узла, потеря зоны |
| `02-transactions` | Транзакции: план координатора, оптимистичные блокировки | TLI интерактивных транзакций, write skew в serializable и snapshot isolation, счётчик под конкуренцией, переводы между шардами, порядок записей в два шарда, счётчик координатора; клиент на Go (`client/`) |
| `03-yql` | YQL: строгие типы, неявные приведения и планы | ошибки типизации до исполнения, NULL вместо ошибки, неявные приведения и bitcast знаковых и беззнаковых, планы и объём чтения по партициям, вторичные индексы на чтении и записи, соединения по ключу и по колонке; только YDB CLI |
| `04-htap` | Row и column таблицы: одна аналитика, две раскладки и границы HTAP | одни данные в строковой и колоночной таблице: размер по колонкам, план и статистика одной аналитики (pushdown фильтра, поиск по ключу), однострочная и пакетная запись в колоночную таблицу (координатор, порции, компакция), запрет смешанной записи; только YDB CLI |
| `05-cdc` | Топики и CDC: поток изменений, барьеры и трансфер в колоночную таблицу | формат записей changefeed и начальное сканирование, связь с транзакциями и порядок по ключу, читатели и коммит, восстановление копии после двух сбоев обработчика (проверка позиции и владельца в транзакции, подтверждение после записи, против защиты по метке и подтверждения до записи), поздняя запись старого экземпляра, барьеры, граница полноты потока и копии (пауза трансфера), трансфер в колоночную таблицу и удаления; только YDB CLI |
| `06-operations` | Эксплуатация, PostgreSQL-режим и карта выбора | один узел (свой `compose.yaml`): PostgreSQL-режим YDB против PostgreSQL 16.15 — включение, матрица конструкций, конструкции «принимается, но значит другое» (точка сохранения, `READ COMMITTED`, `FOR UPDATE`, advisory-блокировка), перенос через `pg_dump` → `pg-convert`; кластер: пересоздание на 26.1.1.22 и обновление до 26.2.1.14 под нагрузкой, healthcheck, VDisk, метрики; перезапуск узлов хранения как StatefulSet против `ydbops` через CMS (`k8s/ydbops.yaml`) |
| `compose.yaml` | общий | один узел YDB 26.2.1.14 (`local-ydb`) и клиент статьи 02 (`txclient`, профиль `client`) |
| `k8s/` | общий | кластер на Kubernetes через YDB Operator 0.8.0: `storage.yaml`, `database.yaml`, `isolate-az0.yaml` |

## Версии

YDB 26.2.1.14 — последний стабильный выпуск на 29.10.2026 (образ `local-ydb` собран 11.09, только amd64 — на
Apple Silicon идёт под эмуляцией). Кластер — образ `cr.yandex/crptqonuodf51kdj7a7d/ydb:26.2.1.14`, YDB Operator 0.8.0
(Helm-чарт `ydb/ydb-operator`). Время в фикстурах помечено `~` и в статьях не публикуется: эмуляция на Mac, диски
кластера — файлы на NFS.

## Один узел

```bash
cd 01-architecture && scripts/run-all.sh      # нужен ещё кластер — см. ниже; без него: python3 scripts/run-checks.py tablets
```

Статья 02 — только один узел; клиент собирается в контейнере (ydb-go-sdk v3.155.1, Go 1.26.9), Go на хосте не нужен:

```bash
cd 02-transactions && scripts/run-all.sh
```

Запись в snapshot isolation в 26.2 выключена по умолчанию — стенд включает её на лету из
`02-transactions/dynconfig.yaml` (`ydb admin config replace`).

Статья 03 — тоже один узел, без клиента: все запросы идут через YDB CLI внутри контейнера узла, и любой из них
можно повторить командой из листингов статьи (`docker compose exec ydb /ydb -e grpc://localhost:2136 -d /local sql ...`):

```bash
cd 03-yql && scripts/run-all.sh
```

Статья 04 — так же, один узел и YDB CLI; опыт с порциями ждёт фоновую компакцию (до нескольких минут):

```bash
cd 04-htap && scripts/run-all.sh
```

Статья 05 — один узел и YDB CLI; обработчик опыта с восстановлением копии — в `05-cdc/stand/probe.py`:

```bash
cd 05-cdc && scripts/run-all.sh
```

Статья 06 — свой `compose.yaml` в `06-operations` (YDB с PostgreSQL-входом и PostgreSQL 16.15) и кластер. Кластерная
часть пересоздаёт кластер в `cookbook-ydb` на 26.1.1.22 из манифестов `k8s/` (меняется только образ) и обновляет до
26.2.1.14; тома хранилища перед удалением очищаются — класс `nfs-csi` хранит их с политикой `Retain`. Для сравнения перезапусков
проба скачивает `ydbops` v0.0.28 из релиза GitHub (sha256 сверяется) и запускает его в поде клиента:

```bash
cd 06-operations && scripts/run-all.sh
```

## Кластер

Понадобятся Kubernetes с cert-manager и Helm. В стенде — k8s-volga (Talos, Cilium, хранилище `nfs-csi`).

```bash
kubectl create namespace cookbook-ydb
kubectl label ns cookbook-ydb pod-security.kubernetes.io/enforce=privileged   # оператор всегда добавляет SYS_RAWIO
helm repo add ydb https://charts.ydb.tech
helm install ydb-operator ydb/ydb-operator --version 0.8.0 -n cookbook-ydb \
    --set webhook.patch.enabled=false --set webhook.certManager.enabled=true --set webhook.certManager.injectCA=true
kubectl apply -f k8s/storage.yaml
# PDisk — файл на томе: ydbd его не создаёт, а init-контейнер оператор подставит и в задание инициализации
for i in $(seq 0 8); do kubectl -n cookbook-ydb exec ydb-storage-$i -- truncate -s 16G /data/pdisk; done
kubectl -n cookbook-ydb delete pod -l app.kubernetes.io/instance=ydb-storage
kubectl apply -f k8s/database.yaml
```

Пробы кластера ходят в него через `kubectl` (`KUBECONFIG_VOLGA`, по умолчанию `~/Projects/khorost/kubeconfig-volga`).

## Уборка

```bash
docker compose down -v
kubectl delete namespace cookbook-ydb
helm uninstall ydb-operator -n cookbook-ydb   # до удаления namespace; CRD ydb.tech удалить отдельно
```
