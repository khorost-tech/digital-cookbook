"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    return ("да" if v else "нет") if isinstance(v, bool) else str(v)


TITLES = {
    "at_least_once": [("no_loss_commit_after", "фиксация после обработки: потерь нет у всех трёх"),
                      ("duplicates_after_crash", "после аварии есть дубли у всех трёх")],
    "at_most_once": [("commit_before_loses_record", "фиксация до обработки: сбой между ними — одна потерянная запись, дублей нет")],
    "backpressure": [("raw_loop_kicked_from_group", "обычный цикл poll: CommitFailedException"),
                     ("libraries_stay_in_group", "библиотеки: одна генерация группы, обработка идёт")],
    "ordering": [("complete", "обработаны все записи"),
                 ("per_key_order_kept", "последовательно и по партициям: порядок внутри ключа сохранён"),
                 ("unordered_breaks_order", "неупорядоченная обработка нарушает порядок у всех трёх")],
    "commit_gap": [("unordered_commits_past_stalled", "неупорядоченно: брокер подтвердил смещение за зависшей записью"),
                   ("unordered_loses_stalled", "после перезапуска потеряна ровно зависшая запись"),
                   ("sequential_keeps_stalled", "последовательно в партиции: брокер подтвердил ровно смещение зависшей записи, потерь нет")],
    "rebalance": [("no_loss", "вход второго потребителя: потерь нет"),
                  ("group_rebalanced", "группа перебалансирована"),
                  ("duplicates_traced", "повторы разделены на тот же и другой экземпляр, каждая выявленная по журналу последовательность обработок начата с нуля или со смещения, подтверждённого до неё")],
    "spark_exactly_once_file": [("killed_midway", "драйвер остановлен после нескольких микропакетов"),
                                ("file_sink_exactly_once", "файловый приёмник: ровно 1000 строк, без дублей")],
    "spark_foreach": [("crash_after_write", "авария после записи и до фиксации пакета"),
                      ("foreach_at_least_once", "foreachBatch: потерь нет, дубли пакета есть"),
                      ("batch_id_no_duplicates", "foreachBatch с номером пакета: повтор заменил результат, дублей нет")],
    "spark_watermark": [("late_event_dropped", "водяной знак: опоздавшее событие отброшено, окно не обновлено"),
                        ("no_watermark_keeps_late", "без водяного знака ничего не отброшено, в окне 12:00 два события"),
                        ("watermark_evicts_state", "окно 12:00 создано, после события 12:05 в состоянии одна строка; без водяного знака две")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
