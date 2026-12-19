"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    return ("да" if v else "нет") if isinstance(v, bool) else str(v)


TITLES = {
    "typestate": [("illegal_transition_rejected", "отгрузка созданного заказа — ошибка компиляции"),
                  ("forge_by_new_rejected", "подделка через new — ошибка доступа"),
                  ("forge_by_copy_rejected", "подделка через copy — нет такого метода"),
                  ("forge_by_mirror_rejected", "подделка через Mirror — нет экземпляра Mirror"),
                  ("case_class_mirror_forge_compiles", "case class с закрытым конструктором подделывается через Mirror"),
                  ("restore_outside_rejected", "восстановление снаружи доверенной границы — ошибка доступа"),
                  ("unknown_state_rejected", "неизвестный статус из базы — отказ"),
                  ("repository_row_forge_rejected", "подсунуть репозиторию свою строку снаружи — ошибка доступа"),
                  ("repository_public_path_compiles", "публичный путь save и load компилируется"),
                  ("missing_id_rejected", "нет заказа с таким номером — отказ"),
                  ("java_bypasses_scala_access", "из Java конструктор и to доступны"),
                  ("wrapper_mirror_forge_compiles", "Mirror обёртки (AnyOrder.Settled, свой case class) принимает созданный заказ"),
                  ("honest_save_accepted", "честное сохранение проходит"),
                  ("forged_wrapper_rejected_at_runtime", "подделка обёрткой — отказ при сохранении и отгрузке"),
                  ("forged_handle_reports_actual_state", "отказ команды на подделке называет фактическое состояние"),
                  ("legal_path_compiles", "допустимый путь компилируется"),
                  ("untyped_rejects_at_runtime", "нетипизированная модель отказывает при выполнении"),
                  ("boundary_rejects_at_runtime_same", "на границе — тот же отказ при выполнении"),
                  ("persist_missing_warns_default", "забытый вариант при записи в базу — предупреждение"),
                  ("persist_missing_fails_wconf", "с -Wconf:id=E029:e — ошибка"),
                  ("state_erased", "состояние стирается: один класс"),
                  ("typed_walk_json_matches", "типизированный путь даёт тот же JSON")],
    "opaque": [("mixed_args_rejected", "перепутанные opaque-аргументы — ошибка"),
               ("alias_mixed_args_silent", "с псевдонимами type — молча"),
               ("string_methods_hidden", "методы String снаружи недоступны"),
               ("correct_call_compiles", "правильный вызов компилируется"),
               ("array_opaque_is_primitive", "массив opaque Cents — long[]"),
               ("array_opaque_8_bytes", "8 байт на элемент, как у Long"),
               ("array_wrappers_28_bytes", "case class и value class в массиве — 28 байт"),
               ("value_class_boxed_in_array", "value class в массиве упакован"),
               ("list_all_equal", "в List все представления Cents стоят одинаково"),
               ("array_sku_is_string_array", "массив opaque Sku — String[], как у String"),
               ("list_sku_saves_wrapper", "в List opaque Sku экономит обёртку против case class")],
    "derivation": [("derived_matches_handwritten", "выведенный JSON совпал с ручным на безопасных данных"),
                   ("manual_given_matches_derived", "ручной given совпал с выведенным"),
                   ("derived_escapes_special", "выведенный JSON экранирует кавычку, косую и перевод строки"),
                   ("handwritten_breaks_on_special", "ручной toJson статьи 1 на них даёт невалидный JSON"),
                   ("missing_instance_rejected", "нет экземпляра для поля — ошибка"),
                   ("ambiguous_given_rejected", "два равноправных given — ошибка неоднозначности"),
                   ("complete_instances_compile", "полный набор экземпляров компилируется"),
                   ("all_stable", "медиана устоялась во всех прогонах"),
                   ("measured_runs_ok", "все замеры после прогрева — успешные компиляции"),
                   ("derived_slower_cold_under_1_5x", "с derives холодная компиляция дольше, но меньше чем в полтора раза"),
                   ("derived_slower_warm_under_1_5x", "и тёплая — тоже"),
                   ("derived_bytecode_larger_under_1_5x", "байткод больше, но меньше чем в полтора раза")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
