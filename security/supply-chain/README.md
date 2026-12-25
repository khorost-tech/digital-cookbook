# Цепочка поставки: SBOM, скан, подпись, пиннинг, допуск в кластер

Стенд к статье [«Supply-chain безопасность: SBOM, подпись образов и скан зависимостей»](https://khorost.tech/security/backend-supply-chain-sbom-cosign/)
серии «Безопасность backend на практике».

Сканирование зависимостей в репозитории (Dependabot, OSV) разобрано в
стенде [`security/sca-snapshot`](../sca-snapshot/). Здесь — образ: что в нём
лежит, кто его собрал, что гарантирует подпись и как кластер отказывается
запускать неподписанное.

## Что нужно, чтобы повторить

- **Docker с buildx**, **Python 3.8+** и **интернет**: базы уязвимостей
  Trivy и Grype, keyless-проверка cosign (Fulcio, Rekor), ttl.sh для оси
  admission. Все инструменты — контейнерами по дайджесту из `images.json`:
  Syft 1.54.1, Trivy 0.75.0, Grype 0.120.1, cosign 3.1.3 и 2.6.5, crane,
  helm 4.3.0, BuildKit 0.34.0.
- **kubectl** и `KUBECONFIG` на кластер с выходом в интернет — для оси
  admission. Стенд ставит Sigstore policy-controller (chart 0.10.8, приложение
  0.13.1) в `cosign-system` **только на время прогона** — webhook проверяет
  лишь namespace с меткой `policy.sigstore.dev/include=true` — и в конце
  удаляет релиз, CRD, политику и namespace'ы. Образы для этой оси уходят в
  публичный ttl.sh с тегом `1h`: через час они исчезают.

```bash
bash scripts/run-all.sh                 # шесть осей, сводка, маркер
SKIP_K8S=1 bash scripts/run-all.sh      # без кластера: фикстура admission остаётся прошлой
FRESH=1 bash scripts/run-all.sh         # вторая сессия: пустой registry, базы и builder заново
python3 scripts/run-sign.py key         # один вариант, без записи фикстуры
```

## Предмет

`app/` — демо-сервис на Go с настоящими зависимостями (pgx, uuid), собранный
`-trimpath -ldflags "-s -w"` в два образа: на `distroless/static` и на
`debian:bookworm-slim`. Третий объект — публичный `python:3.11-slim-bookworm`
по дайджесту. Для SBOM и скана образы выгружаются в docker-archive, чтобы все
инструменты читали одно и то же.

## Оси

Гипотезы — в `expected.json` до прогонов; три пересмотрены после пробы, до
сессии 1 (`observed_vs_hypothesis`, `revision_after_probe`).

- **sbom** — Syft (CycloneDX и SPDX) и Trivy (CycloneDX): пакеты по purl,
  модули Go из бинарника против `go.mod`, файлы, которые Syft кладёт в
  CycloneDX как компоненты.
- **scan** — Trivy и Grype на трёх образах: множества находок, коэффициент
  Жаккара, Grype по SBOM против Grype по образу. Числа зависят от базы на
  день прогона — с `~`.
- **sign** — cosign с ключом без Rekor в локальном registry: подпись по
  дайджесту, перезапись тега, чужой ключ, неподписанный образ; keyless —
  проверка публичного образа cosign по identity.
- **pinning** — `-mod=readonly` против `-mod=mod` без нужного require,
  подменённый хеш в `go.sum`, тег против дайджеста в registry.
- **provenance** — `docker buildx build --provenance=mode=max --sbom=true`:
  что в SLSA provenance и SBOM BuildKit.
- **admission** — policy-controller на k8s-volga: подписанный cosign 2,
  подписанный cosign 3 (новым бандлом), неподписанный, namespace без метки,
  перезаписанный тег.

## Что где лежит

| путь | что |
|---|---|
| `app/` | демо-сервис и Dockerfile с двумя целями |
| `k8s/policy.yaml.tmpl` | ClusterImagePolicy стенда (глоб и ключ подставляет раннер) |
| `scripts/run-*.py` | раннеры осей; `run-all.sh` — полный прогон |
| `scripts/sbomlib.py` | разбор purl из CycloneDX и SPDX |
| `scripts/test_axes.py`, `sabotage.py` | проверки фикстур и поломки к ним |
| `fixtures/` | фикстуры JSONL (`cmd` — команда), сводки сессий, маркер |

Ключи cosign стенда создаются в `out/keys/` на каждый прогон, без пароля, и
в репозиторий не попадают.
