"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    return ("да" if v else "нет") if isinstance(v, bool) else str(v)


TITLES = {
    "exhaustiveness": [("controls_compile_clean", "полный разбор компилируется без предупреждений у всех"),
                       ("java_switch_expr_errors", "Java: switch-выражение без случая — ошибка"),
                       ("java_pattern_switch_stmt_errors", "Java: switch с образцами без случая — ошибка"),
                       ("java_enum_switch_stmt_silent", "Java: классический switch по enum без случая — молча"),
                       ("kotlin_all_errors", "Kotlin: все формы when без случая — ошибка"),
                       ("scala_default_warns_only", "Scala по умолчанию: только предупреждение"),
                       ("scala_werror_errors", "Scala с -Werror: ошибка"),
                       ("null_java_scala_silent", "null вместо строки: Java и Scala по умолчанию — молча"),
                       ("null_kotlin_errors", "null вместо строки: Kotlin — ошибка"),
                       ("null_scala_explicit_errors", "null вместо строки: Scala с -Yexplicit-nulls — ошибка"),
                       ("scala_wconf_errors", "Scala с -Wconf:id=E029:e: ошибка"),
                       ("service_original_clean_with_wconf", "сервис с -Wconf:id=E029:e собирается чисто"),
                       ("service_new_command_compiles", "новая команда Refund собирается и с -Wconf — её ловит общая ветка"),
                       ("service_new_rejection_warns_default", "новый отказ Timeout по умолчанию — предупреждение"),
                       ("service_new_rejection_fails_wconf_in_describe", "новый отказ Timeout с -Wconf — ошибка в describe")],
    "footprint": [("java_plain_single_jar", "Java: один jar"),
                  ("scala_lib_4x_kotlin_runtime", "scala-library вчетверо и более больше рантайма Kotlin"),
                  ("scala3_library_is_shim", "scala3-library — пустая заглушка"),
                  ("effect_stacks_double_plain", "эффектные стеки вдвое и более больше Scala на JDK-сервере"),
                  ("zio_brings_bouncycastle", "zio-http приносит BouncyCastle"),
                  ("scala_bytecode_largest", "байткод предметной области у Scala больше всех"),
                  ("bytecode_targets_aligned", "байткод всех трёх — для JDK 25")],
    "compile_time": [("all_stable", "медиана устоялась во всех прогонах"),
                     ("measured_runs_ok", "все замеры после прогрева — успешные компиляции"),
                     ("javac_cold_under_1s", "javac холодный меньше секунды"),
                     ("scala_kotlin_cold_4x_javac", "scalac и kotlinc холодные вчетверо и более дольше javac"),
                     ("javac_warm_5x_faster", "тёплый javac впятеро и более быстрее"),
                     ("scala_kotlin_within_2x", "Scala и Kotlin — меньше чем вдвое друг от друга"),
                     ("scalac_warmup_5x", "прогрев ускоряет scalac впятеро и более")],
    "startup": [("all_valid", "все ответы верны"),
                ("validator_rejects_fakes", "валидатор отвергает тело в UTF-16LE и тип application/jsonx"),
                ("validator_rejects_quoted_and_reports_it", "валидатор отвергает тип с параметром в кавычках, отчёт его сохраняет"),
                ("content_type_exact", "Content-Type у всех — ровно application/json"),
                ("plain_under_300ms", "варианты на JDK-сервере — меньше 300 мс"),
                ("scala_plain_slower_under_3x", "Scala медленнее Java, но меньше чем втрое"),
                ("kotlin_faster_than_scala", "Kotlin быстрее Scala"),
                ("effect_stacks_3x_plain", "эффектные стеки втрое и более дольше Scala на JDK-сервере"),
                ("effect_stacks_close", "Cats Effect и ZIO — меньше чем в полтора раза друг от друга"),
                ("effect_stacks_4x_classes", "классов приложения у эффектных стеков вчетверо и более больше"),
                ("scala_plain_rss_within_25pct", "память Scala на JDK-сервере — не больше +25% к Java"),
                ("effect_stacks_rss_1_5x", "память эффектных стеков — в полтора раза и более выше Java")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
