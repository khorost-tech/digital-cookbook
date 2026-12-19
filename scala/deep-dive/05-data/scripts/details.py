"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    return ("да" if v else "нет") if isinstance(v, bool) else str(v)


TITLES = {
    "compile": [("quill_typo_rejected", "Quill: опечатка в поле — ошибка компиляции"),
                ("quill_type_mismatch_rejected", "Quill: Long против String — ошибка компиляции"),
                ("quill_prints_sql_at_compile", "Quill печатает SQL при компиляции"),
                ("quill_dynamic_only_info", "Quill: динамический запрос — только информация, не предупреждение"),
                ("quill_mapped_wrong_column_compiles", "Quill: верное поле с отображением на несуществующий столбец компилируется"),
                ("doobie_typo_compiles", "Doobie: опечатка в столбце компилируется"),
                ("doobie_wrong_type_compiles", "Doobie: чужой тип столбца компилируется")],
    "doobie_check": [("runtime_typo_fails", "Doobie: опечатка падает у базы при выполнении"),
                     ("analysis_catches_typo", "analysis ловит опечатку"),
                     ("analysis_catches_wrong_type", "analysis ловит чужой тип"),
                     ("analysis_passes_correct", "analysis пропускает верный запрос"),
                     ("quill_mapped_column_fails_at_db", "Quill: неверное отображение падает у базы")],
    "transactions": [("doobie_rolls_back", "Doobie: нехватка второго товара откатывает первый"),
                     ("quill_rolls_back", "Quill: то же"),
                     ("negative_qty_rejected", "отрицательное количество отвергается до UPDATE в обеих")],
    "n_plus_one": [("doobie_n_plus_one_101_vs_1", "Doobie: 101 оператор против одного"),
                   ("quill_n_plus_one_101_vs_1", "Quill: 101 оператор против одного"),
                   ("join_3x_faster", "соединение втрое и более быстрее"),
                   ("inner_join_loses_empty_order", "INNER JOIN теряет заказ без строк")],
    "latency": [("all_stable", "медиана устоялась во всех прогонах"),
                ("quill_within_1_5x_jdbc", "Quill — меньше полутора JDBC"),
                ("doobie_2x_jdbc", "Doobie — вдвое и более медленнее JDBC"),
                ("autocommit_helps_doobie", "без транзакции на вызов Doobie быстрее"),
                ("doobie_autocommit_still_2x_jdbc", "но всё ещё вдвое и более медленнее JDBC")],
    "conflict": [("update_fails_without_override", "без переопределения sbt отказывает"),
                 ("override_builds", "с переопределением собирается"),
                 ("one_zio_json_on_classpath", "на classpath одна zio-json 1.0.0"),
                 ("quill_jsonb_roundtrip_with_override", "jsonb в Quill записан и прочитан"),
                 ("http_json_in_same_process", "HTTP-запрос с JSON через ZIO-HTTP в том же процессе прошёл")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
