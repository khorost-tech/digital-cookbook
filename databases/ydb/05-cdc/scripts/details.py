"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    if isinstance(v, bool):
        return "да" if v else "нет"
    return str(v)


TITLES = {
    "records": [("topic_partitions_match_table", "партиций топика столько же, сколько у таблицы"),
                ("initial_scan_delivers_existing", "начальное сканирование выдало прежние строки"),
                ("insert_has_new_only", "вставка — только newImage"),
                ("update_has_old_and_new", "обновление — oldImage и newImage"),
                ("delete_is_erase_with_old", "удаление — erase с oldImage"),
                ("every_record_has_ts", "у каждой записи метка ts")],
    "transactions": [("aborted_tx_no_records", "упавшая транзакция — без записей"),
                     ("cross_shard_tx_same_ts", "одна транзакция в двух партициях — одна метка"),
                     ("per_key_order", "изменения ключа — в одной партиции по порядку"),
                     ("single_row_txid_max", "однострочная транзакция — txid = max Uint64")],
    "consumers": [("second_consumer_reads_all", "второй читатель получил всё"),
                  ("committed_reread_empty", "после коммита повторное чтение пустое"),
                  ("uncommitted_reread_same", "без коммита — те же записи снова")],
    "recovery": [("replay_redelivers", "после сбоя до подтверждения — те же записи снова"),
                 ("second_crash_applies_remainder", "после второго сбоя применён ровно остаток"),
                 ("idempotent_sink_matches_source", "приёмник с проверкой позиции в транзакции совпал с источником"),
                 ("delete_is_tombstone", "удаление — надгробие, а не строка с NULL"),
                 ("commit_after_apply_reread_empty", "после подтверждения записанных позиций повторное чтение пустое"),
                 ("commit_before_apply_loses", "подтверждение до применения теряет изменения"),
                 ("single_row_ts_repeats", "метки однострочных транзакций повторяются"),
                 ("naive_sink_double_counts", "наивный приёмник посчитал повторы")],
    "ownership": [("memory_check_stale_write_regresses", "проверка в памяти: старый экземпляр откатил ключ и позицию"),
                  ("tx_check_rejects_stale_owner", "проверка в транзакции: запись старого экземпляра отклонена"),
                  ("tx_check_state_unchanged", "приёмник и позиции не изменились")],
    "barriers": [("barriers_in_every_partition", "барьеры во всех партициях"),
                 ("barriers_monotone", "в партиции не убывают"),
                 ("no_change_behind_barrier", "изменений позади барьера нет"),
                 ("boundary_covers_writes", "граница полноты покрывает все записи")],
    "transfer": [("delivered_all", "трансфер доставил все строки"),
                 ("values_match", "значения совпали"),
                 ("own_consumer_added", "у каждого трансфера свой читатель"),
                 ("naive_erase_leaves_null_row", "наивная лямбда: удаление — строка с NULL"),
                 ("erase_flagged", "лямбда с проверкой erase: флаг deleted")],
    "completeness": [("stream_boundary_covers_paused_writes", "барьеры потока покрыли записи при паузе трансфера"),
                     ("sink_misses_rows_under_stream_boundary", "в приёмнике этих строк нет"),
                     ("transfer_position_behind_data", "позиция читателя трансфера позади данных"),
                     ("transfer_boundary_covers_after_resume", "после возобновления граница приёмника покрыла записи"),
                     ("idle_partition_not_confirmed", "партицию без изменений трансфер не подтверждает")],
    "limits": [("column_changefeed_rejected", "changefeed на колоночной таблице — отказ"),
               ("retention_one_day", "хранение топика по умолчанию — сутки")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
