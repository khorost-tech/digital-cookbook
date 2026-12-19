"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    return ("да" if v else "нет") if isinstance(v, bool) else str(v)


TITLES = {
    "contract": [("json_compare_strict", "сравнение JSON различает типы и отвергает повторные ключи"),
                 ("all_calls_as_expected", "каждый ответ совпал с ожидаемым для своего стека: статус, тип, тело"),
                 ("bad_id_is_404", "нечисловой номер — 404 у обоих"),
                 ("wrong_method_is_404_not_405", "чужой метод — 404, а не 405, у обоих"),
                 ("validation_is_422", "невалидный заказ — 422"),
                 ("bad_query_param_diverges", "нечисловой n: http4s — 404, ZIO-HTTP — 200"),
                 ("trailing_json_diverges", "мусор после JSON: http4s — 400, ZIO-HTTP — 201"),
                 ("duplicate_first_vs_last", "повтор маршрута: http4s — первый, ZIO-HTTP — последний"),
                 ("line_limit_400", "n сверх предела, разобранный как Int, — 400"),
                 ("int_overflow_like_bad_n", "n больше Int ведёт себя как нечисловой: 404 и 200"),
                 ("zio_logs_duplicate_warning", "ZIO-HTTP пишет предупреждение о повторе"),
                 ("circe_codec_quotes_strings", "с CirceEntityCodec.* строка уходит JSON-строкой")],
    "streaming": [("all_complete", "все ответы совпали с ожидаемым содержимым по SHA-256"),
                  ("same_bytes", "байт одинаково у всех"),
                  ("stream_is_chunked", "поток идёт чанками"),
                  ("per_element_10x_slower", "http4s: поэлементный поток в десять раз и более медленнее потока кусками"),
                  ("chunked_streams_within_3x", "потоки кусками — в пределах трёх раз"),
                  ("fs2_per_element_chunk_per_line", "fs2: поэлементно — кусок на строку, chunkN(4096) — три куска на 10 000 строк"),
                  ("buffered_grows_peak_more", "тело из памяти поднимает пик памяти сервера больше потока")],
    "load": [("first_response_as_expected", "первый ответ каждой JVM совпал с ожидаемым заказом"),
             ("all_match_first", "все ответы совпали с первым байт в байт"),
             ("all_stable", "пропускная способность устоялась"),
             ("throughput_within_2x", "пропускная способность — в пределах двух раз"),
             ("memory_under_heap_plus_200mib", "пик памяти — меньше кучи плюс 200 МиБ")],
    "compile": [("http4s_param_type_checked", "http4s: тип параметра пути проверен"),
                ("zio_handler_signature_checked", "ZIO-HTTP: сигнатура обработчика проверена"),
                ("http4s_shadowed_route_warns", "http4s: недостижимый маршрут — предупреждение"),
                ("zio_duplicate_route_silent", "ZIO-HTTP: повторный маршрут — молча"),
                ("controls_compile", "согласованные маршруты компилируются"),
                ("zio_endpoint_output_checked", "ZIO-HTTP Endpoint: ответ не того типа — ошибка компиляции"),
                ("zio_endpoint_openapi_compiles", "ZIO-HTTP Endpoint: реализация и OpenAPI компилируются"),
                ("zio_endpoint_404_in_response_and_openapi", "ZIO-HTTP Endpoint: объявленный 404 — и в ответе, и в OpenAPI")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
