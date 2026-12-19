"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    return ("да" if v else "нет") if isinstance(v, bool) else str(v)


TITLES = {
    "laziness": [("parquet_read_launches_job", "чтение Parquet запускает задачу"),
                 ("transformations_lazy", "трансформации задач не запускают"),
                 ("action_runs_jobs", "действие запускает"),
                 ("typo_fails_at_analysis_without_job", "опечатка в столбце — ошибка анализа без задач"),
                 ("csv_infer_schema_costs_jobs", "CSV: inferSchema дороже заголовка, явная схема — без задач")],
    "catalyst": [("frame_filter_pushed_and_pruned", "DataFrame: фильтр в Parquet, 2 столбца"),
                 ("typed_lambda_not_pushed_reads_all", "лямбда над Dataset: без проталкивания, все 6"),
                 ("udf_not_pushed_but_pruned", "UDF: без проталкивания, 2 столбца"),
                 ("same_result", "результат одинаков")],
    "shuffle": [("partial_aggregation_hides_skew", "группировка с count не перекошена"),
                ("skewed_join_one_task", "соединение с перекосом: одна задача — 40% и больше"),
                ("salting_spreads_join", "соль разносит"),
                ("hot_key_spread_over_16_salts", "горячий ключ — на все 16 значений соли поровну"),
                ("modulo_salt_lopsided", "соль остатком: 8 значений из 16 получают почти всё"),
                ("aqe_splits_skewed_join", "AQE разбивает перекошенную партицию"),
                ("same_result", "результат одинаков"),
                ("aqe_coalesces_partitions", "AQE сводит 200 партиций")],
    "joins": [("broadcast_by_default", "по умолчанию — BroadcastHashJoin"),
              ("sort_merge_without_broadcast", "без broadcast — SortMergeJoin, три перемешивания"),
              ("broadcast_shuffles_100x_less", "broadcast перемешивает в 100 раз и более меньше"),
              ("same_count", "число строк одинаково")],
    "cache": [("plain_scans_parquet_each_action", "без кеша каждое действие сканирует Parquet"),
              ("cache_scans_parquet_once", "с кешем Parquet сканируется один раз"),
              ("same_result", "результат одинаков")],
    "formats": [("parquet_half_of_csv", "Parquet меньше CSV вдвое и более"),
                ("qty_column_under_5_percent", "столбец qty — меньше 5% Parquet"),
                ("csv_reads_whole_file", "CSV ради одного столбца читается целиком"),
                ("same_sum", "сумма одинакова")],
    "apis": [("all_stable", "медиана устоялась"),
             ("all_full_work", "работа полная"),
             ("same_result_by_country", "результат по странам совпадает с эталоном и между вариантами"),
             ("scala_udf_close_to_dataframe", "Scala UDF близок к DataFrame"),
             ("rdd_1_5x_dataframe", "RDD в 1,5 раза и более медленнее"),
             ("dataset_2x_dataframe", "Dataset с лямбдами вдвое и более медленнее")],
    "pyspark": [("all_stable", "медиана устоялась"),
                ("all_full_work", "работа полная"),
                ("same_result_by_country_as_scala", "результат по странам совпадает со Scala"),
                ("pyspark_dataframe_close_to_scala", "DataFrame на PySpark близок к Scala"),
                ("pickle_udf_5x_scala_udf", "pickle-UDF в 5 раз и более медленнее Scala UDF"),
                ("pandas_udf_faster_than_pickle", "pandas UDF быстрее pickle-UDF"),
                ("pandas_udf_2x_scala_udf", "pandas UDF вдвое и более медленнее Scala UDF")],
    "python_udf_paths": [("udf_path_set_at_creation", "путь UDF задаётся при создании: до сессии — pickle, при сессии — Arrow"),
                         ("arrow_udf_hangs_on_vectorized_parquet", "Arrow-UDF над векторным Parquet зависает"),
                         ("arrow_udf_completes_on_rows", "без векторного читателя — отрабатывает")],
    "scala3": [("implicits_need_typetag", "Scala 3: spark.implicits требует TypeTag — не компилируется"),
               ("scala39_no_session", "Scala 3.9: сессия не создаётся"),
               ("scala39_reflection_fails", "рефлексия Scala 2 не читает библиотеку Scala 3.9"),
               ("scala37_dataframe_works", "Scala 3.7.4: DataFrame работает, итог как у 2.13"),
               ("encoders_binary_incompatible", "spark-scala3-encoders 0.3.2 несовместимы со Spark 4.2")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
