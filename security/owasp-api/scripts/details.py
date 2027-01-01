"""Человекочитаемый detail строки фикстуры: из измеренного значения, без новых данных."""


def describe(key, a, extra):
    if key == "controls":
        return "свой объект %d, чужой %d, без субъекта %d" % (a["own"], a["foreign"], a["anonymous"])
    if key == "authorization_matrix":
        return "проверок %d, несовпадений %d, изменений при отказе %d" % (a["cases"], a["mismatches"], a["foreign_changes"])
    if key == "input_allowlist":
        return "допустимое тело %d, лишнее поле %d, второй документ %d; владелец не изменился: %s" % (
            a["valid"], a["extra_fields"], a["second_document"], "да" if a["owner_unchanged"] else "нет")
    if key == "output_allowlist":
        return "поля ответа: %s" % ", ".join(a)
    if key == "pagination":
        return "страница в пределе %d (объектов %d из %d своих, только свои: %s); ноль %d, отрицательная %d, сверх предела %d" % (
            a["valid"], a["returned"], a["owned"], "да" if a["only_own"] else "нет", a["zero"], a["negative"], a["over"])
    if key == "body_limit":
        return "небольшое тело %d, сверх предела %d" % (a["small"], a["large"])
    if key == "inventory":
        return "операций %d; без описания: %d, описано без маршрута: %d" % (
            a["operations"], len(a["missing_in_spec"]), len(a["missing_in_router"]))
    return ""
