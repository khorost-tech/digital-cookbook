"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    if isinstance(v, bool):
        return "да" if v else "нет"
    if isinstance(v, list):
        return ", ".join(map(str, v)) if v else "нет"
    return str(v)


COUNTER = [("no_lost_updates", "без повторов итог равен числу успешных коммитов"), ("conflicts_seen", "конфликты были"),
           ("error_kinds", "виды отказов"), ("retry_all_applied", "с повторами SDK применены все 400"),
           ("retries_happened", "и тело транзакции выполнялось повторно")]
SKEW = [("both_saw_two", "обе транзакции видят двух дежурных"), ("first", "коммит первой"), ("second", "коммит второй"),
        ("on_duty_after", "дежурных после")]

TITLES = {
    "control": [("snapshot_rejected_by_default", "запись в snapshot isolation по умолчанию отклоняется"),
                ("snapshot_accepted_after_config", "после динамической конфигурации — принимается"),
                ("serializable_accepted", "serializable — всегда")],
    "tli": [("reader_aborted_with_tli", "A прочитала, B изменила: коммит A — TLI"), ("writer_not_blocked", "B не ждала A"),
            ("aborted_write_not_applied", "запись A не применена"), ("control_commits", "без B A коммитится"),
            ("blind_write_commits", "слепая запись A коммитится поверх B"), ("blind_write_last", "и остаётся последней"),
            ("update_aborted_with_tli", "UPDATE v = v + 1 — как чтение: TLI"),
            ("snapshot_from_first_statement", "запись B между BEGIN и первым запросом A — не конфликт")],
    "skew_serializable": [(k, "serializable: " + t) for k, t in SKEW],
    "skew_snapshot": [(k, "snapshot: " + t) for k, t in SKEW],
    "counter_serializable": [(k, "serializable: " + t) for k, t in COUNTER],
    "counter_snapshot": [(k, "snapshot: " + t) for k, t in COUNTER],
    "transfer": [("four_tablets", "четыре таблетки"), ("whole_sums_exact", "сумма одним запросом всегда точна"),
                 ("split_sums_drift", "сумма из четырёх запросов расходится"), ("final_sum_exact", "итоговая сумма точна"),
                 ("all_transfers_committed", "все 400 переводов закоммичены")],
    "order": [("two_tablets", "два шарда"), ("concurrent_in_most_rounds", "записи пересекаются в большинстве раундов"),
              ("one_tx_never_mixed", "одной транзакцией метки всегда совпадают"),
              ("one_tx_no_errors", "и ни одна запись не отклонена"),
              ("one_tx_no_retries", "и SDK ни одну не повторял"),
              ("two_tx_mixed", "двумя транзакциями метки расходятся")],
    "planning": [("multi_shard_write_planned", "запись в два шарда — через координатор"),
                 ("single_shard_write_not_planned", "в один шард — мимо"),
                 ("multi_shard_read_not_planned", "чтение двух шардов — мимо"),
                 ("interactive_same_shard_not_planned", "прочитала и пишет в тот же шард — мимо"),
                 ("interactive_cross_shard_planned", "прочитала один шард, пишет в другой — через координатор")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
