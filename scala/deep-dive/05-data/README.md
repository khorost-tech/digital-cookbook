# Стенд статьи 5: данные — Doobie и Quill

Стенд к статье [«Данные в Scala: Doobie и Quill — типобезопасный доступ к БД»](https://khorost.tech/scala/scala-data-access-doobie-quill/).
Слои данных на Doobie 1.0.0-RC12 (`../service/doobie`, Cats Effect) и Quill 4.8.6 (`../service/quill`, ZIO) над одной базой
заказов в Postgres 18.6 с `pg_stat_statements`; схема и данные — `sql/schema.sql`.

| ось | что проверяет |
|---|---|
| `compile` | Quill: опечатка в поле, `Long` против `String`, SQL в выводе компилятора, динамический запрос, верное поле с отображением на несуществующий столбец; Doobie: опечатка в столбце и чужой тип компилируются |
| `doobie_check` | опечатка Doobie у живой базы; `analysis` против опечатки, чужого типа и верного запроса; неверное отображение Quill у базы |
| `transactions` | резерв двух товаров с нехваткой второго: откат первого в Doobie и Quill, причина отказа; отрицательное количество отвергается до `UPDATE` |
| `n_plus_one` | сто заказов, один без строк: запрос на заказ против `LEFT JOIN` — число операторов (`pg_stat_statements`), время (медиана после прогрева), совпадение результата; `INNER JOIN` теряет пустой заказ |
| `latency` | заказ по номеру через голый JDBC, Quill, Doobie по умолчанию и Doobie с `Strategy.void`; один пул и драйвер (HikariCP 7.0.2, pgjdbc 42.7.14), одинаковый `Order`; ABBA, прогрев не короче 20 серий |
| `conflict` | проект `conflict/` с ZIO-HTTP и Quill: отказ sbt без переопределения, сборка с `libraryDependencySchemes`, `jsonb` в Quill и HTTP-запрос с JSON через ZIO-HTTP в одном процессе с zio-json 1.0.0 |

## Запуск

Понадобятся Docker и Python 3.

```bash
scripts/run-all.sh
```

Полный прогон — минуты три. Скрипт собирает модули, проект `conflict/` и компилятор Scala (`../01-intro/toolchain`),
создаёт сеть `scala-data-stand` и контейнеры `scala-data-pg` (Postgres) и `scala-data-client` (2 CPU) и удаляет их по
этим именам в конце. Перед каждой пробой схема и данные создаются заново.

## Что учесть

- Времена помечены `~`: база на той же машине, один поток, сравнивать направление и порядок.
- Совместимость при переопределённой zio-json проверена на двух путях — `jsonb` в Quill и JSON-эндпоинт ZIO-HTTP.
- Гипотезы — в `expected.json`.
