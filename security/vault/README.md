# Vault на практике: где течёт секрет, lease, отзыв, вход приложения

Стенд к статье [«Управление секретами: Vault на практике»](https://khorost.tech/security/backend-secrets-vault/)
серии «Безопасность backend на практике».

Sealed Secrets, External Secrets Operator и то, что base64 в `Secret` — не
шифрование, разобраны в стенде [`kubernetes/secrets`](../../kubernetes/secrets/).
Здесь — сам Vault: что он даёт сверх «положить значение и прочитать», и где
его поведение расходится с ожиданием.

## Что нужно, чтобы повторить

- **Docker** и **Python 3.8+** — для всех осей, кроме k8sauth. Vault 2.1.2,
  PostgreSQL 18.4 и `vaultbench` (Go 1.27, `hashicorp/vault/api`) работают в
  контейнерах с образами по дайджесту из `images.json`.
- **kubectl** и `KUBECONFIG` на кластер — для оси k8sauth. Стенд создаёт
  namespace `cookbook-sec-vault` с тремя ServiceAccount и **один кластерный
  объект** — `ClusterRoleBinding cookbook-sec-vault-tokenreview` на
  `system:auth-delegator` (без него Vault не может спросить кластер
  TokenReview); удаляет всё в конце. Vault в контейнере должен доставать до
  API-сервера кластера по адресу из kubeconfig.

```bash
bash scripts/run-all.sh                 # все семь осей, сводка, маркер
SKIP_K8S=1 bash scripts/run-all.sh      # без кластера: фикстура k8sauth остаётся прошлой
FRESH=1 bash scripts/run-all.sh         # вторая сессия: пустые тома, пересборка
python3 scripts/run-dynamic.py terminate  # один вариант, без записи фикстуры
```

Vault здесь в режиме **server**, не dev: файловое хранилище, `vaultbench init`
инициализирует его одним ключом (в проде — несколько частей и порог) и
распечатывает. Ключ и root-токен лежат в `out/vault-init.json` — только для
стенда; root-токеном стенд настраивает движки и роли, приложения ходят своими
токенами с политиками. Листенер без TLS, потому что Vault доступен только
внутри сети compose.

## Оси

Гипотезы записаны в `expected.json` до прогонов. Две пересмотрены после
пробы, до сессии 1, — это видно в `observed_vs_hypothesis` и
`revision_after_probe`.

- **leaks** — без Vault: случайная строка стенда как пароль в `-e`, в файле на
  tmpfs и в файле, скопированном в образ и удалённом следующим `RUN`
  (`leak/Dockerfile`). Где её потом видно.
- **kv** — KV v2: версии, check-and-set, `delete`/`undelete`, `destroy`,
  `max_versions`.
- **dynamic** — database secrets engine: креды PostgreSQL с TTL 20 с и
  max_ttl 40 с; продление, отзыв, судьба уже открытого соединения — с отзывом
  по умолчанию и с `pg_terminate_backend`. Роль Vault в базе без
  суперпользователя (`restricted`) и с одним `CREATEROLE` (`nogrant`).
  Аварийный отзыв lease задолго до `VALID UNTIL` при работающем пуле
  соединений — с разрывом сессий и без (`emergency`, `emergency_soft`);
  отзыв синхронный (`sync=true`, как `vault lease revoke -sync`).
- **transit** — версии ключа в шифротексте, `rotate`, `rewrap`,
  `min_decryption_version`, отказ в экспорте.
- **approle** — одноразовый `secret_id`, вход без `secret_id`, предел
  продления токена, и сколько живёт `secret_id` после своего TTL.
- **k8sauth** — токен ServiceAccount: Kubernetes auth (TokenReview) против
  JWT auth (подпись по ключам кластера, офлайн); чужой ServiceAccount; что
  происходит после удаления ServiceAccount — опрос раз в секунду 60 с, вместе
  с прямым TokenReview.
- **agent** — Vault Agent (AppRole, шаблон кредов) и два приложения по 120 с:
  одно прочитало файл при старте, другое перечитывает перед подключением.

## Что где лежит

| путь | что |
|---|---|
| `go/cmd/vaultbench` | init/unseal, настройка, опыты осей, приложение на кредах агента |
| `config/` | `vault.hcl`, `agent.hcl`, схема PostgreSQL |
| `leak/Dockerfile` | образ с «удалённым» секретом |
| `k8s/10-accounts.yaml` | ServiceAccount'ы и ClusterRoleBinding для TokenReview |
| `scripts/run-*.py` | раннеры осей; `run-all.sh` — полный прогон |
| `scripts/test_axes.py`, `sabotage.py` | проверки фикстур и поломки к ним |
| `fixtures/` | фикстуры JSONL (`cmd` — команда), сводки сессий, маркер |

## Как устроены проверки

Как в остальных стендах серии: фикстура пишется только полным прогоном оси и
заканчивается `COMPLETE`; сводки соседних сессий обязаны совпасть (поля с `~`
— время, ряды опроса, ошибки — в сравнение не идут); маркер
`fixtures/RUN-COMPLETE` ставится, только если проверки зелёные и каждая
поломка из `sabotage.py` их роняет.
