"""Человекочитаемый detail строки фикстуры: из измеренного значения, без новых данных."""


def yes(b):
    return "да" if b else "нет"


def _fixed(e):
    f, p, ci, lb = e["fixed_threshold"], e["positives"], e["user_bootstrap_ci95"], e["labels"]
    return ("; положительных: захват %d, проверка карты %d; порог, зафиксированный до выкатки (кандидат — по %d пользователям "
            "калибровки вне обучения): флагов чемпион %.2f %%, кандидат %.2f %%, захват %.2f → %.2f, проверка карты %.2f → %.2f; "
            "бутстреп recall@1%% по %d пользователям с пересчётом порогов, 95 %%: разница на захвате [%.2f; %.2f], на проверке карты "
            "[%.2f; %.2f]; на день 170 не размечено %d из %d платежей окна, из них мошеннических %d; окно созревает к дню %d") % (
        p["takeover"], p["card_testing"], e["calibration_users"], 100 * f["champion"]["flag_share"], 100 * f["candidate"]["flag_share"],
        f["champion"]["by_scheme"]["takeover"], f["candidate"]["by_scheme"]["takeover"], f["champion"]["by_scheme"]["card_testing"],
        f["candidate"]["by_scheme"]["card_testing"], e["users"], ci["takeover"][0], ci["takeover"][1], ci["card_testing"][0], ci["card_testing"][1],
        lb["unlabeled_at_170"], lb["payments"], lb["unlabeled_fraud_at_170"], lb["matured_day"])


def describe(key, a, extra):
    if key == "controls":
        t = extra["quiet_day_triggers"]
        w = extra["early_day"]
        return ("DAG retrain разобран: %s; день %d без триггеров (PSI %.3f, новых chargeback %d) — выборка не строится: %s; "
                "день с триггером и зрелой разметкой — строится: %s; день %d с дрейфом (PSI %.3f), известных меток мошенничества "
                "за 14 дней %d при барьере %d — ждёт разметку: %s") % (
            yes(a["dag_listed"]), t["as_of"], t["drift_psi"], t["new_fraud_labels"], yes(a["no_trigger_day_skips_training"]),
            yes(a["trigger_day_trains"]), w["triggers"]["as_of"], w["triggers"]["drift_psi"], w["ready"]["recent_fraud_labels"], 50,
            yes(a["drift_without_ready_labels_waits"]))
    if key == "triggers":
        return ("расписание — понедельники %s; дрейф впервые — день %d; накопленная разметка (200 chargeback) — день %d; "
                "50 известных меток новой схемы — день %d, через %d дней после сигнала дрейфа") % (
            ", ".join(map(str, extra["mondays"])), extra["first_drift_day"], extra["first_labels_trigger_day"], extra["learnable_day"],
            extra["learnable_day"] - extra["first_drift_day"])
    if key == "evaluation":
        e = extra["evaluation"]["metrics"]
        s, c = extra["shadow"], extra["canary"]
        return ("бюджет флагов 1 %%, дни 112–119: полнота чемпион %.2f, кандидат %.2f; захват аккаунта %.2f → %.2f, проверка карты "
                "%.2f → %.2f; ворота по среднему пропускают: %s, по сегментам — блокируют: %s; выкачен: %s; тень — согласие %.1f %%, "
                "пересечение флагов %.0f %%; разметка для канарейки 5 %% — мошенничества %d, через 7 дней известно %d") % (
            e["champion"]["recall"], e["candidate"]["recall"], e["champion"]["by_scheme"]["takeover"], e["candidate"]["by_scheme"]["takeover"],
            e["champion"]["by_scheme"]["card_testing"], e["candidate"]["by_scheme"]["card_testing"], yes(a["average_gate_passes"]),
            yes(a["per_segment_gate_blocks"]), yes(a["promoted"]), 100 * s["agreement"], 100 * s["flag_overlap"], c["fraud_total"],
            c["fraud_known_after_days"]["7"]) + _fixed(extra["evaluation"])
    if key == "reproducibility":
        f = extra["fraud_labels"]
        return ("тот же conf с чистой базой Airflow — та же выборка: %s, та же модель побайтно: %s; разметка на день 160 вместо 170 — "
                "другая выборка: %s (меток мошенничества %d против %d, ещё не размеченного мошенничества %d против %d)") % (
            yes(a["same_conf_same_dataset"]), yes(a["same_conf_same_model"]), yes(a["earlier_as_of_other_dataset"]), f["as_of_160"], f["as_of_170"],
            extra["pending_fraud"]["as_of_160"], extra["pending_fraud"]["as_of_170"])
    if key == "rollback":
        return ("на %d платежах: откат только модели при признаках v2 — перевёрнуто %d, поймано мошенничества %d вместо %d; "
                "откат модели и признаков — перевёрнуто %d") % (
            extra["requests"], extra["model_only_flipped"], extra["fraud_caught"]["model_only_rollback"], extra["fraud_caught"]["before"],
            a["full_rollback_flips"])
    return ""
