"""Человекочитаемый detail строки фикстуры: из измеренного значения, без новых данных."""


def yes(b):
    return "да" if b else "нет"


def describe(key, a, extra):
    if key == "controls":
        return "SpiceDB отвечает: %s, OpenFGA отвечает: %s; проверок %d, эталон разрешает %d" % (
            yes(a["spicedb_up"]), yes(a["openfga_up"]), a["checks"], a["reference_allow"])
    if key == "model":
        return "SpiceDB: совпало с эталоном %d из %d; OpenFGA: %d из %d" % (
            a["spicedb"]["agree"], a["spicedb"]["of"], a["openfga"]["agree"], a["openfga"]["of"])
    if key == "lookup":
        return ("кортежей %d; документов для luke: LookupResources %d (%d мс), ListObjects %d (%d мс), "
                "перебор Check %d (%d мс); множества совпали: %s") % (
            a["tuples"], a["spicedb_lookup"], extra["lookup_ms~"], a["openfga_list_objects"], extra["openfga_list_ms~"],
            a["check_all_allowed"], extra["check_all_ms~"], yes(a["same_set"]))
    if key == "consistency":
        s = extra["stale_counts~"]
        return ("сразу после отзыва доступ ещё разрешён: SpiceDB minimize_latency — в %d из %d, at_least_as_fresh — %d, "
                "fully_consistent — %d; OpenFGA MINIMIZE_LATENCY — %d") % (
            s["minimize_latency"], a["trials"], a["at_least_as_fresh_stale"], a["fully_consistent_stale"],
            a["openfga_minimize_latency_stale"]) + "; новая версия d2 досталась dave: без токена — в %d, с токеном из содержимого — в %d" % (
            extra["new_content_leaked~"]["minimize_latency"], a["new_content_leaked_with_stored_token"])
    if key == "group_removal":
        return ("до удаления из группы видно документов %d; сразу после — LookupResources minimize_latency: %s, "
                "с токеном удаления: %d") % (
            a["documents_before"], ", ".join(str(n) for n in extra["minimize_latency_counts~"]), a["with_token_documents"])
    if key == "materialization":
        return ("кортежей %d, строк списка доступа на чтение %d; новый участник группы — %d кортеж против %d строк; "
                "LookupResources для него: %d") % (
            a["tuples"], a["materialized_view_entries"], a["add_member_tuples"], a["add_member_view_entries"],
            a["new_member_lookup"])
    return ""
