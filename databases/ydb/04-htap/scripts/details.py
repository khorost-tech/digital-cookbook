"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    if isinstance(v, bool):
        return "да" if v else "нет"
    if isinstance(v, list):
        return ", ".join(map(fmt, v)) if v else "нет"
    return str(v)


TITLES = {
    "layout": [("column_smaller_than_row", "column хотя бы вдвое меньше row"),
               ("payload_compressed", "payload сжат хотя бы втрое"),
               ("key_barely_compressed", "ключ id почти не сжат"),
               ("every_column_all_rows", "в каждой колонке все строки, одна копия"),
               ("portion_holds_every_column", "в порции — чанки всех колонок"),
               ("chunks_share_blobs", "чанки разных колонок в общих блобах"),
               ("chunks_more_than_portions", "чанков больше, чем порций")],
    "plans": [("row_point_lookup", "ключ в row — TablePointLookup"),
              ("column_key_is_range_scan", "ключ в column — TableRangeScan"),
              ("column_filter_pushdown", "фильтр в column — в шарде (Pushdown)"),
              ("row_filter_not_pushed", "в row — без Pushdown"),
              ("group_by_shuffles", "GROUP BY с HashShuffle (row, column)"),
              ("reads_query_columns_only", "читаются только колонки запроса (row, column)")],
    "reads": [("same_results", "результаты row и column совпали"),
              ("row_filter_reads_all", "фильтр в row — все строки из четырёх партиций"),
              ("column_filter_reads_matches", "в column — только подходящие"),
              ("point_one_row", "по ключу — одна строка (row, column)")],
    "writes": [("column_single_planned", "однострочная запись в column — через координатор"),
               ("single_inserted_seen", "после записей замечены их порции"),
               ("single_inserted_one_row_each", "по одной строке в каждой"),
               ("row_single_not_planned", "в row — мимо координатора"),
               ("column_batch_one_tx", "пакет в column — одна транзакция"),
               ("batch_inserted_per_shard", "и не больше порции на шард"),
               ("compaction_merges", "компакция сводит порции")],
    "htap_limits": [("mixed_write_rejected", "запись в row и column в одной транзакции — отказ"),
                    ("insert_select_rejected", "INSERT INTO column SELECT FROM row — отказ"),
                    ("mixed_read_allowed", "чтение обеих в одном запросе — можно"),
                    ("global_index_rejected", "глобальный индекс на column — отказ"),
                    ("bloom_index_accepted", "локальный bloom-индекс — принят"),
                    ("stale_ro_column_rejected", "column в Stale Read-Only — отказ")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
