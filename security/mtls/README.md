# mTLS между сервисами: identity, отзыв, ротация, cert-manager

Стенд к статье [«mTLS между сервисами и управление сертификатами»](https://khorost.tech/security/backend-mtls-certificates/)
серии «Безопасность backend на практике».

Само рукопожатие и то, как клиенты сообщают о сломанной цепочке, разобраны
в стенде [`security/tls-fundamentals`](../tls-fundamentals/). Здесь — то, что
начинается после рукопожатия: кого именно пустил сервер, что он делает с
отозванным сертификатом и как сменить сертификат, не уронив запросы.

## Что нужно, чтобы повторить

- **Docker** и **Python 3.8+** — для осей identity, revocation, rotation, stream. Go и
  JDK на хосте не нужны: `mtlsbench` (Go 1.27) и Java-сервер (JDK 25)
  собираются и работают в контейнерах с образами по дайджесту из
  `images.json`.
- **kubectl** и `KUBECONFIG` на кластер с cert-manager — для оси
  certmanager. Стенд создаёт namespace `cookbook-sec-mtls` (Issuer'ы,
  сертификаты, два Deployment, под-пробу) и удаляет его в конце; кластерных
  объектов не создаёт. Проверено на Kubernetes 1.36 и cert-manager 1.17.2;
  ноды должны тянуть `golang:1.27` — сервер собирается в поде из исходника
  стенда (ConfigMap) с тегом `nogrpc`: gRPC-часть в поде не нужна, и модули
  из сети сборка не тянет.

```bash
bash scripts/run-all.sh                 # все пять осей, сводка, маркер
SKIP_K8S=1 bash scripts/run-all.sh      # без кластера: фикстура certmanager остаётся прошлой
FRESH=1 bash scripts/run-all.sh         # вторая сессия: пересборка и новый PKI
python3 scripts/run-identity.py go-san  # один вариант, без записи фикстуры
```

## PKI стенда

`mtlsbench pki` выпускает заново на каждый прогон (ECDSA P-256): корень →
выпускающий CA → листы. Identity сервиса — URI SAN в форме SPIFFE ID
`spiffe://cookbook.test/ns/shop/sa/<сервис>`. Сервер доверяет только корню.

| клиент | что это |
|---|---|
| `none` | без сертификата |
| `foreign` | тот же SPIFFE ID orders, но от чужого корня |
| `expired` | orders, срок истёк сутки назад |
| `billing` | другой сервис, тот же CA |
| `orders` | сервис, которого ждут |
| `revoked` | orders, серийный номер в CRL выпускающего CA |

## Оси

Гипотезы записаны в `expected.json` до первого прогона; у каждой оси есть
контроль, у каждой проверки в `scripts/test_axes.py` — поломка в
`scripts/sabotage.py`, которая обязана её уронить.

- **identity** (`fixtures/identity.jsonl`) — пять клиентов против Go- и
  Java-сервера, каждый в двух режимах: только цепочка
  (`RequireAndVerifyClientCert` / `setNeedClientAuth`) и цепочка плюс
  проверка SPIFFE ID по списку.
- **revocation** (`fixtures/revocation.jsonl`) — revoked и orders: без
  проверки отзыва, с CRL, с CRL, у которого `nextUpdate` в прошлом. У Go
  проверка CRL — свой код в `VerifyConnection` (`crypto/tls` отзыв не
  проверяет); у Java — `PKIXRevocationChecker` (только лист, только CRL).
- **rotation** (`fixtures/rotation.jsonl`) — серверный сертификат на 20 с,
  на 5-й секунде 30-секундной нагрузки файлы заменяются сертификатом на 1 ч.
  Сервер с сертификатом, загруженным при старте, против перечитывающего
  файлы; замена атомарная (переименование) и рваная (сертификат, 0,5 с,
  ключ).
- **stream** (`fixtures/stream.jsonl`) — долгий gRPC-stream поверх mTLS
  (grpc-go, сервис health: `Watch` — серверный stream, `Check` — unary).
  Клиент orders выпускает себе сертификат на 5 с, держит `Watch` 30 с и раз
  в секунду вызывает `Check` через тот же `ClientConn`. Сервер без
  `MaxConnectionAge`, с одним `MaxConnectionAge` 10 с, с ним и
  `MaxConnectionAgeGrace` 5 с; контроль — те же пределы и сертификат на 1 ч.
  Время жизни соединения на стороне сервера — по его журналу.
- **certmanager** (`fixtures/certmanager.jsonl`) — `Certificate` с
  `duration: 1h`, `renewBefore: 58m`: когда обновился Secret, когда файл
  сменился в томе пода, когда сервер начал отдавать новый сертификат — у
  пода без перечитывания и с ним. Опрос раз в 5 с.

## Что где лежит

| путь | что |
|---|---|
| `go/cmd/mtlsbench` | PKI, mTLS-сервер на Go, пробы, нагрузка с заменой сертификата, gRPC-сервер и клиент долгого stream |
| `java/src/mtls/MtlsServer.java` | mTLS-сервер на JDK без зависимостей (`HttpsServer`) |
| `k8s/` | Issuer'ы и сертификаты cert-manager, серверы и проба |
| `scripts/run-*.py` | раннеры осей; `run-all.sh` — полный прогон |
| `scripts/test_axes.py`, `sabotage.py` | проверки фикстур и поломки к ним |
| `fixtures/` | фикстуры JSONL (строка `cmd` — команда, давшая строку), сводки сессий, маркер |

## Как устроены проверки

Фикстура пишется только полным прогоном оси (без аргументов) и
заканчивается строкой `COMPLETE`. `run-manifest.py` сводит опубликованные
величины в `fixtures/manifests/<сессия>.json`; соседние сессии обязаны
совпасть, шумные поля (с `~`: время, число запросов, хронология) в
сравнение не идут. `run-marker.py` ставит `fixtures/RUN-COMPLETE` с
хешами фикстур, числом проверок и поломок — только если всё зелёное.
