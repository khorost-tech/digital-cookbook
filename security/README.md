# Security — примеры

Авторизация и готовый IdP, недоверенный ввод, аудит уязвимостей и изоляция декодеров.

| Стенд | Описание | Статья |
|---|---|---|
| [`auth/`](auth/) | Авторизация: opaque-сессии против JWT, refresh и ротация, вход с нескольких устройств, OIDC-потоки, TOTP и WebAuthn | [статья](https://khorost.tech/security/auth-session-models-opaque-vs-jwt/) |
| [`keycloak/`](keycloak/) | Keycloak как готовый IdP: realms и clients, потоки аутентификации, деплой и интеграция сервисов | [статья](https://khorost.tech/security/keycloak-when-to-use-idp/) |
| [`pixelsmash/`](pixelsmash/) | CVE-2026-8461 в декодерах FFmpeg: оборонительный стенд — аудит-скрипты и песочница для декодирования недоверенного видео | [статья](https://khorost.tech/security/pixelsmash-ffmpeg/) |
| [`tls-fundamentals/`](tls-fundamentals/) | Фундамент TLS: матрица сломов цепочки доверия на четырёх клиентах, взаимное рукопожатие, имя сервера открытым текстом до шифрования, метка о понижении версии, число сообщений в 1.2 против 1.3 | [статья](https://khorost.tech/security/tls-fundamentals/) |
| [`mtls/`](mtls/) | mTLS между сервисами на Go и Java: identity по SPIFFE ID против проверки одной цепочки, отзыв по CRL и просроченный CRL, ротация серверного сертификата без перезапуска, обновление cert-manager и когда его видит под | [статья](https://khorost.tech/security/backend-mtls-certificates/) |
| [`vault/`](vault/) | Vault 2.1 на практике: где остаётся секрет из env и слоя образа, версии KV, креды PostgreSQL с lease и отзывом при открытом соединении, transit с ротацией ключа, AppRole, Kubernetes auth против JWT auth при удалённом ServiceAccount, Vault Agent и приложение, которое не перечитывает креды | [статья](https://khorost.tech/security/backend-secrets-vault/) |
| [`supply-chain/`](supply-chain/) | Цепочка поставки на практике: SBOM от Syft и Trivy и модули Go из бинарника, Trivy против Grype на одних образах, подпись cosign по дайджесту и перезаписанный тег, go.sum и -mod=readonly, provenance BuildKit, Sigstore policy-controller в кластере и подпись cosign 3, которую он не видит | [статья](https://khorost.tech/security/backend-supply-chain-sbom-cosign/) |
| [`untrusted-input/`](untrusted-input/) | Недоверенный ввод: инвентаризация источников, обнаружение тихого повреждения данных и трёхролевой конвейер обработки файлов с изоляцией | [статья](https://khorost.tech/security/vendored-dependencies-blind-spot/) |
| [`owasp-api/`](owasp-api/) | Контракт авторизации, DTO, границы ресурсов и инвентаризация API | 🔜 скоро |
| [`authz-models/`](authz-models/) | RBAC, ABAC и ReBAC на одних сценариях, забытая проверка против RLS, изоляция арендаторов в PostgreSQL и настройка сессии в пуле | [статья](https://khorost.tech/security/authz-models-rbac-abac-rebac/) |
| [`policy-engines/`](policy-engines/) | Одна политика на OPA, Casbin и Cedar: совпадение с эталоном, задержка библиотеки и сервера, свежесть при bundle, push и кеше, отказ PDP, опечатка в политике со схемой и без | [статья](https://khorost.tech/security/authz-policy-engines-opa-casbin-cedar/) |
| [`zanzibar/`](zanzibar/) | SpiceDB и OpenFGA на одной модели: проверка против эталона, обратный индекс, new enemy при квантовании ревизий и с ZedToken, кортежи против материализованного списка доступа | [статья](https://khorost.tech/security/authz-fine-grained-zanzibar-spicedb/) |

---

Навигация: [все категории](../README.md) · [полный список примеров](../INDEX.md)
