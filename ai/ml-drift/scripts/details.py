"""Человекочитаемый detail строки фикстуры: из измеренного значения, без новых данных."""


def yes(b):
    return "да" if b else "нет"


def day(x):
    return "нет" if x is None else "день %d" % x


def describe(key, a, extra):
    if key == "controls":
        return "PSI одного распределения меньше 0,01: %s; сдвиг суммы в 1,5 раза пойман: %s; опорное окно — дни %d–%d, наблюдение — %d–%d" % (
            yes(a["psi_same_distribution_under_0_01"]), yes(a["psi_shift_detected"]), a["reference_days"][0], a["reference_days"][1],
            a["watch_days"][0], a["watch_days"][1])
    if key == "seasonality":
        ev = extra["evidently"]
        return ("порог PSI %.1f; опорное окно с прогревом — тревога каждый чистый день: %s; PSI по суткам против всего окна — ложных %d; "
                "Evidently по умолчанию против всего окна — ложных %d из 25 (все выходные: %s, будни тоже: %s), против того же дня "
                "недели — %d; PSI против того же дня недели — ложных %d, сдвиг замечен: %s") % (
            extra["threshold"], yes(a["warmup_reference_alarms_every_clean_day"]), a["psi_daily_false_alarms"],
            len(ev["false_alarm_days"]), yes(a["evidently_flags_every_weekend"]), yes(a["evidently_flags_weekdays_too"]),
            a["evidently_weekday_reference_false_alarms"], a["weekday_reference_false_alarms"],
            day(extra["detectors"]["psi_weekday"]["first_after_100"]))
    if key == "proxies":
        f = extra["first_alarm_day"]
        return ("первая тревога после дня 100: доля флагов — %s, значения вне диапазона — %s, PSI признаков — %s, PSI оценок — %s; "
                "новая схема без нового сегмента по входам видна: %s (PSI %.2f); полнота модели: проверка карты %.2f, захват аккаунта %.2f") % (
            day(f["flag_rate"]), day(f["out_of_range"]), day(f["input_psi"]), day(f["score_psi"]),
            yes(not a["scheme_alone_invisible_to_inputs"]), extra["scheme_only_max_psi"], extra["recall"]["card_testing"],
            extra["recall"]["takeover_prod"])
    if key == "label_lag":
        return ("окно дней 105–111, мошенничества %d; к дню 119 известно %.1f %% разметки; тревога качества — %s; первая "
                "легитимная метка платежа дня 105 — %s") % (
            extra["window_fraud"], 100 * extra["known_share_day_119"], day(extra["quality_alarm_day"]),
            day(extra["first_legit_label_day_for_105"]))
    if key == "evidently":
        return "Evidently по умолчанию: день 92 (выходной, без сдвига) — дрейф у %s; день 96 — у %s; день 115 — найден: %s; методы — %s" % (
            ", ".join(a["clean_weekend_92_drifted"]) or "никого", ", ".join(a["clean_weekday_96_drifted"]) or "никого",
            yes(a["day_115_drift_found"]), ", ".join(a["method"]))
    if key == "metrics":
        return "в Prometheus загружено дней: %d; первая тревога по PromQL — %s, по расчёту — %s" % (
            extra["days_loaded"], day(extra["promql_first_alarm_day"]), day(extra["python_first_alarm_day"]))
    return ""
