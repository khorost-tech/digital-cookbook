"""Человекочитаемый detail строки фикстуры: из измеренного значения, без новых данных."""

NAMES = {"opa_sdk": "OPA SDK", "opa_server": "OPA-сервер", "casbin": "Casbin", "cedar": "Cedar"}


def yes(b):
    return "да" if b else "нет"


def describe(key, a, extra):
    if key == "controls":
        return "корпус %d, эталон разрешает %d; OPA-сервер отвечает: %s, bundle загружен: %s" % (
            a["corpus"], a["reference_allow"], yes(a["opa_server_up"]), yes(a["bundle_loaded"]))
    if key == "equivalence":
        return "; ".join("%s: совпало с эталоном %d из %d" % (NAMES[k], a[k]["agree"], a[k]["of"])
                         for k in ("opa_sdk", "opa_server", "casbin", "cedar"))
    if key == "latency":
        p50 = extra["p50_us~"]
        return "p50, мкс: %s; библиотеки быстрее 200 мкс: %s, быстрее сервера по HTTP: %s" % (
            ", ".join("%s %.0f" % (NAMES[k], p50[k]) for k in ("opa_sdk", "casbin", "cedar", "opa_server")),
            yes(a["libraries_p50_under_200us"]), yes(a["library_faster_than_http"]))
    if key == "freshness":
        f = extra["flip_ms~"]
        return ("отзыв роли виден: bundle через %.0f мс, push через %.0f мс, через кеш на 3 с — через %.0f мс; "
                "источник bundle недоступен — через 6 с решение старое: %s, после возврата источника — через %.0f мс; "
                "bundle с кешем решений: OPA — через %.0f мс, PEP с кешем — через %.0f мс") % (
            f["bundle"], f["push"], f["cache"], yes(a["source_down_serves_stale"]), f["after_source_back"],
            f["bundle_direct"], f["bundle_with_cache"])
    if key == "failure":
        c, o = a["closed"], a["open"]
        return ("PDP недоступен: fail-closed разрешил %d, отклонил разрешённых эталоном %d; fail-open разрешил %d, "
                "из них запрещённых эталоном %d; PDP молчит — решение за тайм-аут 200 мс: %s") % (
            c["allowed"], c["legit_denied"], o["allowed"], o["forbidden_allowed"], yes(a["hang_bounded_by_timeout"]))
    if key == "authoring":
        r, c = a["rego_typo"], a["cedar_typo"]
        return ("опечатка tenat: Rego без схемы компилируется, расхождений %d, к чужому арендатору пущено %d; "
                "со схемой компилируется: %s; Cedar без валидации — расхождений %d, пущено %d, запросов с ошибками %d; "
                "валидатор отклонил: %s; Casbin — ошибок %d, разрешений %d; контроль — правильная политика "
                "со схемой компилируется: %s, проходит валидатор: %s") % (
            r["mismatches"], r["cross_tenant_allowed"], yes(a["rego_typo_schema"]["compiled"]),
            c["mismatches"], c["cross_tenant_allowed"], c["requests_with_errors"],
            yes(a["cedar_typo_validated"]["rejected"]), a["casbin_typo"]["errors"], a["casbin_typo"]["allowed"],
            yes(a["rego_schema_control"]["compiled"]), yes(not a["cedar_validated_control"]["rejected"]))
    if key == "input_contract":
        return ("без tenant у субъекта или ресурса, %d запроса: OPA (политика по схеме) разрешил %d, Cedar разрешил %d "
                "с ошибкой в диагностике %d, Casbin разрешил %d; Cedar через PEP с ошибкой как отказом разрешил %d; "
                "PEP с проверкой обязательных атрибутов — без одного из них, %d запросов: разрешил %d; "
                "полный разрешённый запрос проходит PEP с проверкой: %s, PEP поверх Cedar: %s") % (
            a["cases"], a["opa_schema_compiled_allowed"], a["cedar_allowed"], a["cedar_requests_with_errors"],
            a["casbin_allowed"], a["cedar_errors_fail_closed_allowed"], a["missing_attribute_cases"], a["pep_validated_allowed"],
            yes(a["complete_request_allowed"]["opa_validated_pep"]), yes(a["complete_request_allowed"]["cedar_pep"]))
    return ""
