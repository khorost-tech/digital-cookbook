"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    return ("да" if v else "нет") if isinstance(v, bool) else str(v)


TITLES = {
    "semantics": [("effects_rerun_on_each_run", "IO и ZIO выполняются при каждом запуске описания"),
                  ("future_queued_on_creation_runs_once", "Future при создании ставит работу в очередь и выполняется один раз"),
                  ("as_strict_in_ce_lazy_in_zio", "as: в Cats Effect — при построении, в ZIO — при выполнении"),
                  ("release_on_success", "соединение освобождено при успехе"),
                  ("release_on_failure", "соединение освобождено при ошибке"),
                  ("race_loser_cancelled", "проигравший в гонке отменён, резерв не записан"),
                  ("future_race_loser_completes", "у Future проигравший дорабатывает"),
                  ("ce_race_fails_fast", "IO.race: ранняя ошибка — ошибка гонки, вторая ветка отменена"),
                  ("zio_race_waits_for_success", "ZIO.race: ранняя ошибка — ждёт успеха второй ветки"),
                  ("zio_race_first_fails_fast", "ZIO.raceFirst: ранняя ошибка — ошибка гонки"),
                  ("written_before_cancel_stays", "проигравший записал резерв, подал сигнал и отменён — запись осталась"),
                  ("timeout_returns_after_cleanup", "таймаут возвращает управление после очистки"),
                  ("uio_can_die", "UIO завершается дефектом"),
                  ("partial_catch_dies_with_match_error", "неполный catchAll на пропущенном варианте — дефект MatchError"),
                  ("composite_cause_keeps_fail_and_die", "составная причина хранит и ошибку, и дефект освобождения"),
                  ("simple_formatter_loses_fail", "разбор только по дефекту теряет бизнес-ошибку"),
                  ("timeout_stops_reservation", "таймаут останавливает резерв"),
                  ("future_timeout_continues", "у Future резерв после таймаута записан"),
                  ("masked_commit_completes", "фиксация под маской доходит до конца при отмене"),
                  ("plain_commit_cancelled", "без маски отмена её прерывает"),
                  ("cancel_waits_for_masked", "отмена ждёт участок под маской")],
    "typed_errors": [("zio_unhandled_rejected", "ZIO: необработанная ошибка там, где нужен UIO, — ошибка компиляции"),
                     ("zio_handled_compiles", "обработка обеих ошибок компилируется"),
                     ("zio_partial_warns", "обработка одной — предупреждение"),
                     ("zio_partial_fails_wconf", "с -Wconf:id=E029:e — ошибка"),
                     ("ce_untyped_compiles", "Cats Effect: та же ошибка в IO[Unit] проходит молча")],
    "cost": [("all_stable", "медиана устоялась во всех прогонах"),
             ("platform_spawn_50x", "платформенный поток дороже в пятьдесят раз и более"),
             ("fibers_virtual_spawn_within_10x", "файберы и виртуальные потоки — в пределах десяти раз"),
             ("virtual_round_trip_fastest", "обмен между виртуальными потоками быстрее очередей Cats Effect и ZIO"),
             ("mixed_10x_slower_than_virtual", "смешанный обмен платформенный — виртуальный в десять раз и более медленнее"),
             ("sleepers_under_2kb", "спящая задача — меньше 2 КБ"),
             ("sleepers_within_3x", "память на спящую задачу — в пределах трёх раз")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
