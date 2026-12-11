"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    if isinstance(v, bool):
        return "да" if v else "нет"
    return str(v)


TITLES = {
    "connect": [("without_flag_rejected", "без enable_pg_syntax запрос отвергнут"),
                ("with_flag_answers", "с флагом SELECT 1 отвечает"),
                ("reports_postgresql_16", "сервер называет себя PostgreSQL 16")],
    "matrix": [("all_pass_on_postgresql", "все конструкции проходят на PostgreSQL"),
               ("accepted_as_expected", "принятые YDB — как в гипотезе"),
               ("rejected_as_expected", "отвергнутые YDB — как в гипотезе"),
               ("accepted_results_match_postgresql", "результаты принятых запросов совпали с PostgreSQL")],
    "semantics": [("savepoint_rolls_back_whole_tx", "ROLLBACK TO SAVEPOINT откатил всю транзакцию"),
                  ("read_committed_aborts_instead_of_lost_update", "READ COMMITTED: отмена вместо потерянного обновления"),
                  ("for_update_does_not_block", "FOR UPDATE не блокирует"),
                  ("advisory_lock_is_noop", "advisory-блокировка ничего не блокирует"),
                  ("advisory_lock_silent", "и не предупреждает об этом"),
                  ("text_concat_breaks_connection", "text || int рвёт соединение")],
    "migration": [("strict_convert_refuses", "pg-convert без флага отказывает"),
                  ("constraints_commented_out", "UNIQUE, внешний ключ и DEFAULT nextval закомментированы"),
                  ("stub_key_added", "таблице без ключа добавлен __ydb_stub_id"),
                  ("keyed_table_loaded", "таблица с ключом загружена полностью"),
                  ("check_table_not_created", "таблица с CHECK не создана"),
                  ("stub_table_not_created", "таблица с __ydb_stub_id не создана"),
                  ("unique_lost", "UNIQUE потерян: дубликат прошёл"),
                  ("serial_default_lost", "serial потерян: вставка без id отвергнута")],
    "upgrade": [("started_all_old", "до обновления все узлы на 26.1.1.22"),
                ("finished_all_new", "после — все на 26.2.1.14"),
                ("mixed_versions_seen", "узлы хранения разных версий одновременно"),
                ("storage_new_database_old_seen", "хранилище на 26.2, база на 26.1"),
                ("storage_one_at_a_time", "узлы хранения перезапускались по одному"),
                ("baseline_without_failures", "до обновления сбоев записи нет"),
                ("storage_rollout_most_attempts_fail", "при обновлении хранилища большинство попыток записи — ошибка"),
                ("status_counts_match_phases", "сбои по статусам сходятся с таблицей фаз"),
                ("no_readiness_probe", "у подов нет readinessProbe, startupProbe и readinessGates"),
                ("liveness_is_tcp", "livenessProbe — TCP на порт 2135"),
                ("rolling_update_strategy", "стратегия StatefulSet — RollingUpdate"),
                ("acked_writes_present", "все подтверждённые записи на месте"),
                ("tail_without_failures", "после возврата в GOOD сбоев нет")],
    "health": [("good_before", "healthcheck до обновления GOOD"),
               ("emergency_during_storage", "при обновлении хранилища EMERGENCY с красным хранилищем"),
               ("pods_ready_while_storage_red", "все поды Ready и те же до и после такого ответа"),
               ("vdisk_state_unconfirmed_while_pods_ready", "при тех же условиях готовность VDisk не подтверждается"),
               ("not_good_after_rollout_done", "после окончания обновления по StatefulSet ещё не GOOD"),
               ("good_after", "затем снова GOOD"),
               ("prometheus_exposed", "метрики в формате Prometheus отдаются"),
               ("sys_views_show_table", ".sys/partition_stats видит таблицу")],
    "restart": [("k8s_all_restarted", "как StatefulSet: перезапущены все девять подов"),
                ("k8s_most_attempts_fail", "большинство попыток записи — ошибка"),
                ("cms_completed", "ydbops через CMS завершился успешно"),
                ("cms_restarted_what_it_selected", "и перезапустил ровно выбранные узлы"),
                ("cms_lower_failure_share", "доля сбоев через CMS меньше"),
                ("both_recovered", "после обоих способов снова GOOD без сбоев")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
