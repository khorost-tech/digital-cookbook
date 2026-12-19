# Стенд статьи 7: Apache Spark на Scala

Стенд к статье [«Apache Spark на Scala: big data по-настоящему»](https://khorost.tech/scala/scala-apache-spark/).
Spark 4.2.0: Scala API — модуль `../service/spark` на Scala 2.13.18 (`Gen`, `Probe`, `Timing`), PySpark — `py/` в образе
из `Dockerfile.pyspark` (Python 3.13.13), проекты на Scala 3 — `scala3/` (3.9.0 и 3.7.4). Данные — 4 млн заказов,
создаются `shop.spark.Gen` в `out/data` (Parquet, CSV, копия с перекосом, справочник покупателей).

| ось | что проверяет |
|---|---|
| `laziness` | задачи Spark после чтения Parquet, трансформаций, действия; опечатка в столбце; чтение CSV с `inferSchema`, заголовком, явной схемой |
| `catalyst` | фильтр выражением DataFrame, лямбдой над `Dataset[Order]` и Scala UDF: проталкивание в Parquet и число читаемых столбцов |
| `shuffle` | ключ с перекосом: группировка с `count`, соединение, соль, разбиение перекоса AQE; сведение партиций AQE |
| `joins` | broadcast-соединение со справочником против sort-merge: перемешивания и записанные байты |
| `cache` | два действия над одним набором без кеша и с `cache()`: строки, прочитанные из источника |
| `formats` | размер Parquet и CSV, размер столбцов Parquet по футерам, чтение одного столбца из CSV |
| `apis` | одна агрегация на DataFrame, Scala UDF, RDD и Dataset; ABBA, прогрев до устойчивой медианы, проверка объёма работы |
| `pyspark` | та же агрегация на PySpark: DataFrame, Python UDF (pickle), pandas UDF — против Scala |
| `python_udf_paths` | путь Python UDF по месту создания; Arrow-UDF над Parquet с векторным читателем и без (таймаут 90 с) |
| `scala3` | Spark из Scala 3.9.0 и 3.7.4: `spark.implicits`, создание сессии, рефлексия Scala 2 (`scala3/diag/Mirror.java`), энкодеры spark-scala3-encoders 0.3.2 |

## Запуск

Понадобятся Docker и Python 3.

```bash
scripts/run-all.sh
```

Полный прогон — около четверти часа; первый — дольше: собираются модуль `spark`, проекты `scala3/` и образ PySpark.
Каждая проба — своя JVM или процесс Python в контейнере `scala-spark-probe` (4 CPU, 6 ГБ), удаляемом по этому имени.

## Что учесть

- Помечены `~` и в сравнение сессий не входят: времена, доли задач при перемешивании, записанные при перемешивании байты,
  число строк, прочитанных из источника с кешем.
- Всё в режиме `local[4]`: перемешивание без сети, один процесс. Пороги AQE для перекоса снижены под объём стенда.
- Метрика прочитанных байт у задач Spark для Parquet на стенде непригодна; размер столбцов взят из футеров.
- Гипотезы — в `expected.json`.
