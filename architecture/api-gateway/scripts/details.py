"""Человекочитаемый detail строки фикстуры: из признаков actual."""

NAME = {"envoy": "Envoy", "kong": "Kong", "traefik": "Traefik", "apisix": "APISIX", "angie": "Angie"}


def fmt(v):
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "да" if v else "нет"
    if isinstance(v, list):
        return ", ".join(v) if v else "нет"
    return str(v)


def grid(a, key):
    return ", ".join("%s %s" % (NAME[g], fmt(row[key])) for g, row in a.items())


TITLES = {
    "routing": [("unknown_status", "неизвестный путь — код"), ("unknown_reached_service", "дошёл до сервиса"),
                ("dotdot_status", "/public/../admin — код"), ("dotdot_reached_service_with_dots", "дошёл до сервиса с точками"),
                ("encoded_dotdot_status", "/public/%2e%2e/admin — код"),
                ("encoded_dotdot_reached_service_with_dots", "дошёл до сервиса с точками")],
    "auth": [("none", "без токена"), ("bad_signature", "чужая подпись"), ("expired", "просроченный"), ("valid", "верный"),
             ("wrong_issuer", "чужой iss"), ("missing_exp", "без exp"), ("future_nbf", "nbf в будущем"), ("string_exp", "exp строкой"),
             ("nan_exp", "exp NaN"), ("infinite_exp", "exp 1e999"), ("nan_nbf", "nbf NaN"), ("huge_exp", "exp 10^400"), ("huge_nbf", "nbf 10^400"),
             ("authorization_forwarded", "Authorization дошёл до сервиса"),
             ("identity_headers", "заголовок личности к сервису"), ("identity_is_token_sub", "в нём sub токена"),
             ("auth_service_down_status", "проверяющий сервис недоступен — код (только Traefik)"),
             ("auth_service_down_reached_service", "дошёл до сервиса")],
    "spoofing": [("spoof_reaches_service_public", "X-User-Id клиента доходит до сервиса на публичном маршруте"),
                 ("other_header_reaches_service_public", "посторонний X-Role клиента доходит"),
                 ("protected_status", "защищённый маршрут с верным токеном — код"),
                 ("spoof_reaches_service_protected", "и на защищённом"),
                 ("native_identity_spoof_reaches_public", "подделанные X-Consumer-*/X-Credential-Identifier доходят: публичный маршрут"),
                 ("native_identity_spoof_reaches_protected", "защищённый маршрут"),
                 ("kong_hardened_spoof_removed", "Kong, request-transformer после jwt: подделанный X-User-Id удалён"),
                 ("kong_hardened_consumer_kept", "X-Consumer-Username шлюза сохранён"),
                 ("kong_hardened_wrong_consumer_kept", "при удалении и X-Consumer-Username — сохранён")],
    "rate_limit": [("rejects_some", "отказывает при 20 запросах подряд и лимите 5/с"), ("reject_status", "код отказа"),
                   ("retry_after", "Retry-After"), ("rate_limit_headers", "заголовки RateLimit")],
    "upstream": [("down_status", "сервис недоступен — код"), ("slow_status", "сервис отвечает через 20 с — код"),
                 ("slow_cut_by_gateway", "шлюз оборвал раньше"),
                 ("drip_status", "ответ по байту каждые 9 с — код"), ("drip_bytes", "байт из 8 дошло"),
                 ("drip_completed_over_60s", "дошёл целиком и шёл дольше минуты")],
    "forwarded": [("client_value_kept", "X-Forwarded-For клиента сохранён"),
                  ("peer_address_added", "адрес подключения добавлен")],
}


def describe(key, a):
    if key == "control":
        return "все поднялись: %s; /public/ — код: %s; префикс срезан: %s" % (
            fmt(a["ready"]), ", ".join("%s %s" % (NAME[g], v) for g, v in a["public_status"].items()),
            ", ".join("%s %s" % (NAME[g], fmt(v)) for g, v in a["prefix_stripped"].items()))
    return "; ".join("%s: %s" % (t, grid(a, k)) for k, t in TITLES[key])
