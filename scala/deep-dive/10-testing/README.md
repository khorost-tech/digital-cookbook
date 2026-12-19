# Стенд статьи 10: тестирование в Scala

Стенд к статье [«Тестирование в Scala: ScalaTest, MUnit, ScalaCheck, Testcontainers»](https://khorost.tech/scala/scala-testing/).
Проект `app/`: модули `effects`, `props`, `time`, `speed`, `doubles`, `db`, `sparktest`. Итоги читаются из отчётов JUnit XML.
Часть тестов красная намеренно: это и есть проверяемый результат.

| ось | что проверяет |
|---|---|
| `forgotten` | упавший эффект в ScalaTest, MUnit, munit-cats-effect, Weaver, zio-test |
| `properties` | ScalaCheck: встроенная ошибка, зерно, шринк вне генератора, редкий фильтр |
| `virtual_time` | TestControl и TestClock: сутки ожидания, дедлайн, зависание |
| `parallel` | реальное время 40 тестов, общее состояние, `maxParallelism` |
| `doubles` | мок Mockito и фейк на `Ref` на верном коде, рефакторинге и ошибке |
| `real_db` | Postgres на Testcontainers: `analysis` Doobie, изоляция откатом |
| `spark` | задание на `local[2]`: результат и план, с контролем |

## Запуск

Понадобятся Docker и Python 3.

```bash
scripts/run-all.sh
```

Контейнер sbt получает `/var/run/docker.sock`: модуль `db` поднимает Postgres через Testcontainers. Для Docker Desktop задан
`TESTCONTAINERS_HOST_OVERRIDE=host.docker.internal`; на Linux без него контейнер базы может быть недоступен иначе, адрес подбирается под окружение.

## Что учесть

- Помечены `~` и в сравнение сессий не входят: времена и число красных тестов от гонки.
- Mockito проверен с Scala 3 через обычный Java API; ScalaMock не проверялся.
- Гипотезы — в `expected.json`: записаны после разведки и отладочных запусков.
