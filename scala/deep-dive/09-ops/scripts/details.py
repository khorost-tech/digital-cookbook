"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    return ("да" if v else "нет") if isinstance(v, bool) else str(v)


TITLES = {
    "config": [("ciris_accumulates_all", "ciris: все три ошибки сразу"),
               ("zio_accumulates_all", "ZIO Config: все три ошибки сразу"),
               ("naive_stops_at_first", "sys.env: только первая ошибка"),
               ("exit_code_1_on_error", "при ошибке конфигурации код выхода 1 у всех трёх"),
               ("ciris_secret_is_short_hash", "ciris: секрет печатается коротким хешем значения"),
               ("zio_secret_redacted", "ZIO: секрет не печатается"),
               ("unmasked_field_printed_as_is", "поле без маскировки (пароль в DB_URL) печатается как есть у обоих")],
    "shutdown": [("request_started_before_signal", "сигнал послан, когда запрос уже в обработчике"),
                 ("long_drain_completes", "срока хватает: запрос завершён 200 у обоих"),
                 ("short_drain_cuts", "срока мало: обрыв, обработчик отменён у обоих"),
                 ("exit_143", "код выхода 143 у обоих"),
                 ("pool_closes_after_handler", "ресурс, открытый до сервера, закрыт после запроса"),
                 ("ce_later_resource_closes_during_drain", "CE: ресурс после сервера закрыт до конца запроса, сервер — после запроса, пул — после сервера"),
                 ("zio_scope_resources_after_server_layer", "ZIO: конец запроса, закрытие слоя сервера, затем оба ресурса области")],
    "finalizer": [("default_hangs_until_kill", "зависший финализатор: без срока — SIGKILL у обоих"),
                  ("limit_exits_on_time", "со сроком 1 с — завершение с кодом 143 у обоих"),
                  ("finalizer_started", "финализатор начинал работу")],
    "fiber_leak": [("ce_start_survives_parent", "CE: .start переживает отмену родителя"),
                   ("ce_background_stops", "CE: background останавливается"),
                   ("ce_supervisor_stops", "CE: Supervisor останавливается"),
                   ("zio_fork_stops", "ZIO: fork прерван с родителем"),
                   ("zio_fork_daemon_survives", "ZIO: forkDaemon переживает родителя")],
    "starvation": [("controls_keep_timer", "IO.sleep и blocking: таймер работает у обоих"),
                   ("delay_stalls_timer", "Thread.sleep на вычислительном пуле: разрыв таймера от 1 с у обоих"),
                   ("delay_slows_work", "та же работа идёт вдвое дольше у обоих"),
                   ("ce_warns", "CE печатает предупреждение о голодании")],
    "diagnostics": [("full_shows_all_user_frames", "tracing full: все три шага в стеке"),
                    ("none_loses_frames", "tracing none: шаг до асинхронной границы потерян"),
                    ("full_5x_cached", "full в 5 раз и более дороже cached на цикле flatMap"),
                    ("fiber_dump_names_code", "дамп по SIGUSR1: файберы и строка кода"),
                    ("zio_lists_roots_and_trace", "ZIO: корневые файберы и шаги в трассе")],
    "context": [("mdc_loses_context", "MDC: чужое или пустое значение больше чем у половины"),
                ("io_local_keeps_context", "IOLocal: все значения свои"),
                ("otel_all_children_in_trace", "otel4s: все дочерние спаны в своём трейсе"),
                ("otel_request_trees_intact", "otel4s: дерево каждого запроса — корень, три дочерних, по листу")],
    "retry": [("attempts_limited", "шесть попыток у обоих"),
              ("schedule_shape_exact", "расчётные задержки — ровно 20, 40, 80, 160, 320 мс, затем отказ, у обоих"),
              ("observed_pauses_not_below_schedule", "наблюдаемые паузы не короче расчётных у обоих"),
              ("fatal_not_retried", "невосстановимая ошибка — одна попытка у обоих"),
              ("timeout_cuts_retries", "внешний таймаут режет серию у обоих"),
              ("deadline_stops_async_and_interruptible", "тело вошло, дедлайн остановил sleep и interruptible, исход — таймаут, у обоих"),
              ("deadline_waits_for_blocking", "тело вошло, blocking дорабатывает; CE — успех, ZIO — None")],
    "cancel": [("request_started_before_disconnect", "обработчик начат до закрытия сокета"),
               ("ce_disconnect_runs_to_end", "http4s Ember: обрыв клиента не отменяет обработчик"),
               ("zio_disconnect_interrupts", "ZIO-HTTP: обрыв клиента прерывает обработчик"),
               ("timeout_503_and_cancel", "предел времени: 503 и отмена обработчика у обоих")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
