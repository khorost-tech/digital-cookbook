"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    if isinstance(v, bool):
        return "да" if v else "нет"
    if isinstance(v, dict):
        return "стадия %s: прочитано %s, отдано %s" % (v.get("stage"), ", ".join(
            "%s %d" % kv for kv in v.get("reads", {}).items()) or "ничего", v.get("out"))
    if isinstance(v, list):
        return " → ".join(map(fmt, v)) if v and any(isinstance(i, dict) for i in v) else \
            ", ".join(map(str, v)) if v else "нет"
    return str(v)


TITLES = {
    "typing_compile": [("add_int_string_rejected", "Int32 + String — ошибка типизации"),
                       ("compare_key_string_rejected", "ключ Uint64 = строка — ошибка типизации"),
                       ("script_rejected_whole", "скрипт с такой ошибкой отвергнут"),
                       ("earlier_upsert_not_applied", "и UPSERT перед ошибкой не применён"),
                       ("negative_into_unsigned_rejected", "литерал -5 в Uint32 отвергнут"),
                       ("fitting_literal_accepted", "литерал 5 в Uint32 принят"),
                       ("computed_string_into_utf8_rejected", "вычисленная String в Utf8 отвергнута"),
                       ("literal_string_into_utf8_accepted", "литерал String в Utf8 принят"),
                       ("invalid_utf8_literal_rejected", "литерал \\xff в Utf8 отвергнут"),
                       ("computed_utf8_into_utf8_accepted", "\"a\"u || \"b\"u в Utf8 принят"),
                       ("cast_string_into_utf8_accepted", "CAST(\"a\" || \"b\" AS Utf8) принят"),
                       ("literal_types", "типы литералов \"abc\", 1, 1u")],
    "typing_runtime": [("failed_casts_null", "неудачный CAST — NULL"),
                       ("division_by_zero_null", "деление и остаток на ноль — NULL"),
                       ("division_type", "тип 7 / 0"),
                       ("unwrap_fails_at_runtime", "Unwrap пустого — ошибка исполнения"),
                       ("eq_null_finds_nothing", "= NULL не находит ничего"),
                       ("eq_null_warns", "с предупреждением"),
                       ("is_null_finds", "IS NULL находит")],
    "implicit_casts": [("int32_overflow_wraps", "переполнение Int32 заворачивается"),
                       ("int64_overflow_wraps", "переполнение Int64 заворачивается"),
                       ("mixed_sign_goes_negative", "Uint32 3 000 000 000 + 1 — отрицательное"),
                       ("mixed_sign_only_warns", "только с предупреждением"),
                       ("unsigned_literal_correct", "с 1u — верно"),
                       ("widening", "Int32 + Int64, Int32 + Double"),
                       ("sum_type", "SUM(Uint32)"),
                       ("mixed_compare_correct", "сравнения разной знаковости верны")],
    "plans": [("point_lookup", "равенство по ключу — TablePointLookup"),
              ("point_one_row_one_partition", "одна строка, одна партиция"),
              ("range_scan", "диапазон ключа — TableRangeScan"),
              ("range_one_partition", "все ключи ниже границы — из одной партиции"),
              ("full_scan_by_column", "условие на неключевую колонку — TableFullScan"),
              ("full_scan_reads_all", "все 20 000 строк из четырёх партиций"),
              ("group_by_shuffles", "GROUP BY — HashShuffle")],
    "index_read": [("index_chosen_without_view", "индекс выбран без VIEW"),
                   ("index_reads_one_row_each", "по строке из индекса и из таблицы"),
                   ("function_loses_index", "функция над колонкой — полный скан"),
                   ("covering_reads_only_index", "покрывающий индекс — только индекс"),
                   ("not_covering_reads_table_per_row", "без покрытия — строка таблицы на каждую найденную"),
                   ("index_stage_reads_only_key", "стадия индекса читает только id"),
                   ("stage_chain", "стадии снизу вверх")],
    "index_write": [("plain_not_planned", "запись без индекса — мимо координатора"),
                    ("sync_planned", "с синхронным индексом — через координатор"),
                    ("async_not_planned", "с асинхронным — мимо"),
                    ("sync_write_reads_table", "запись с синхронным индексом читает таблицу"),
                    ("plain_write_does_not_read", "без индекса — не читает"),
                    ("async_rejected_in_serializable", "асинхронный индекс в serializable — отказ"),
                    ("async_readable_stale_ro", "в StaleRO — читается"),
                    ("async_not_chosen_automatically", "автоматически не выбирается")],
    "joins": [("key_join_lookup", "JOIN по ключу — Lookup"),
              ("key_join_reads_few", "из users — только нужные строки одной партиции"),
              ("column_join_map", "JOIN не по ключу — Map"),
              ("column_join_full_scan", "users читается целиком"),
              ("matches", "строк результата по id и по score")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
