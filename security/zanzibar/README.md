# zanzibar

Права как граф отношений по модели Zanzibar на SpiceDB и OpenFGA: проверка
на эталонной матрице, обратный индекс против перебора проверок,
согласованность после отзыва (new enemy problem) при квантовании ревизий и
с ZedToken, сравнение кортежей с материализованным списком доступа. Стенд к
статье [«Fine-grained authz: Zanzibar, SpiceDB и OpenFGA»](https://khorost.tech/security/authz-fine-grained-zanzibar-spicedb/)
серии «Контроль доступа».

## Повторение

Docker, Python 3 и свободное место (не меньше 2 ГБ на хосте и в Docker VM).
Запуск из этого каталога: `FRESH=1 bash scripts/run-all.sh` — два раза.
Сравнение сессий: `python3 scripts/run-manifest.py compare fixtures/manifests/A.json fixtures/manifests/B.json`.
Раннер поднимает сеть `sec-zanzibar-local`: PostgreSQL (данные в tmpfs),
миграцию и сервер SpiceDB с квантованием ревизий 5 с, OpenFGA с хранилищем в
памяти и контейнер `measure` с Go-программой; порты на хост не публикуются,
в конце всё удаляется. Образы — в `images.json`, зависимости — `go.mod` и
`go.sum`. `sec-gomod` и `sec-gocache` — общие кеши Go. Опыт с
согласованностью ждёт смены квантованной ревизии в каждой из 10 попыток,
поэтому прогон занимает несколько минут.

Версии: SpiceDB v1.56.2, OpenFGA v1.21.0, authzed-go v1.11.0, openfga
go-sdk v0.8.3, openfga/language v0.3.1.

## Модель и данные

Схемы — `go/schema/spicedb.zed` и `go/schema/openfga.fga`: папки и
документы с owner, editor, viewer и parent, группы с участниками; edit =
owner + editor + parent->edit, view = viewer + edit + parent->view. Малые
данные и масштабные (2000 документов, 2162 кортежа) — в `go/data.go`, там
же эталонный обход отношений обычным кодом.

## Проверки

| проверка | что мерит |
|---|---|
| `controls` | SpiceDB и OpenFGA отвечают; число проверок и разрешений эталона |
| `model` | 30 проверок SpiceDB и OpenFGA против эталона |
| `lookup` | LookupResources и ListObjects против перебора 2000 проверок Check |
| `consistency` | отзыв viewer, новая версия документа с ZedToken отзыва и чтение: minimize_latency, at_least_as_fresh с токеном из содержимого, fully_consistent; OpenFGA MINIMIZE_LATENCY |
| `group_removal` | удаление участника из группы, видевшей 2000 документов: LookupResources с квантованной ревизией и с токеном удаления |
| `materialization` | кортежи против строк списка доступа; новый участник группы |

## Контракт опыта

`expected.json` записан до первого прогона; расхождения пробы — в
`revision_after_probe` до сессий. Результат — `fixtures/checks.jsonl`,
точная команда в `cmd`, в конце COMPLETE. Время и счёт устаревших ответов
помечены `~` и вынесены рядом с `actual`; в `actual` — пороговые признаки.
Тесты держат ожидания независимо от `expected.json`; диверсии ломают каждую
проверку на копии стенда. Маркер ставит только `run-marker.py`.

## Границы

Задержки — на одной машине без нагрузки, это порядок величин. Квантование
задано явно (5 с); у SpiceDB есть и другие настройки свежести (кеши
диспетчеризации, доля допустимой устарелости), опыт их не перебирает.
После согласованного коммита удалить `out/`.
