"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    return ("да" if v else "нет") if isinstance(v, bool) else str(v)


TITLES = {
    "state": [("shared_var_loses_updates", "общее поле без синхронизации теряет обновления"),
              ("atomic_exact", "AtomicLong точен"),
              ("actor_exact", "актор точен")],
    "backpressure": [("fused_nothing_in_flight", "слитно в пути ничего"),
                     ("async_bounded_by_input_buffer", "с границей — не больше входного буфера"),
                     ("buffer_bounds_in_flight", "с буфером 1000 — не больше буфера и входного"),
                     ("source_emits_on_demand", "источник выдаёт по запросу"),
                     ("queue_drops_overflow", "очередь на 100 сбрасывает лишнее"),
                     ("actor_mailbox_accumulates", "почтовый ящик актора копит"),
                     ("mapasync_waits_for_first", "mapAsync(4): пятый ждёт первого, выдача по порядку")],
    "stream_failures": [("default_stops_stream", "по умолчанию ошибка останавливает поток"),
                        ("resume_skips_element", "resumingDecider пропускает сбойный элемент"),
                        ("restart_restarts_source", "RestartSource перезапускает источник"),
                        ("restart_gives_up_with_error", "исчерпав перезапуски, отдаёт ошибку"),
                        ("completed_source_restarted_too", "withBackoff перезапускает и завершившийся источник"),
                        ("on_failures_restarts_only_after_error", "onFailuresWithBackoff — только после ошибки")],
    "actor_supervision": [("unsupervised_actor_stops", "без надзора актор останавливается (Terminated)"),
                          ("supervised_actors_stay_alive", "под restart и resume актор жив"),
                          ("restart_resets_state", "restart — состояние с нуля"),
                          ("resume_keeps_state", "resume — состояние сохранено"),
                          ("ask_times_out", "ask без ответа — таймаут"),
                          ("work_done_after_ask_timeout", "после таймаута ask работа всё равно выполнена")],
    "sharding": [("some_entities_moved", "часть сущностей переехала"),
                 ("moved_entities_reset", "переехавшие — с нулём"),
                 ("other_entities_kept", "остальные сохранили состояние и узел")],
    "fusion": [("all_stable", "медиана устоялась во всех прогонах"),
               ("cheap_fused_5x_async", "дешёвые стадии: слитно впятеро и более быстрее"),
               ("heavy_async_2x_fused", "тяжёлые стадии: с границами вдвое и более быстрее"),
               ("mapasync_future_2x_fused", "mapAsync(4) с Future в пуле вдвое и более быстрее слитного"),
               ("mapasync_successful_no_faster_than_fused", "mapAsync(4) с Future.successful не быстрее слитного больше чем на 30%"),
               ("all_runs_full_work", "во всех сериях работа выполнена полностью")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
