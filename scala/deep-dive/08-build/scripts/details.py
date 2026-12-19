"""Человекочитаемый detail строки фикстуры: из признаков actual."""


def fmt(v):
    return ("да" if v else "нет") if isinstance(v, bool) else str(v)


TITLES = {
    "sbt_server": [("clean_compiles_both", "чистая сборка: domain — 1 исходник, web — 4"),
                   ("noop_compiles_nothing", "без правок ничего не компилируется"),
                   ("client_5x_faster_than_batch", "клиент к серверу sbt в 5 раз и более быстрее пакетного запуска")],
    "zinc": [("noop_compiles_nothing", "без правок ничего не компилируется"),
             ("body_change_domain_only", "тело обычного метода: только domain"),
             ("inline_body_recompiles_caller", "тело inline-метода: перекомпилирован вызывающий Main в web"),
             ("unused_public_method_domain_only", "новый неиспользуемый публичный метод: только domain"),
             ("new_case_warns_at_inlined_call_site", "новый вариант enum: предупреждение о неполном match — и в Domain.scala:67, и в месте вызова Main.scala:53")],
    "cross": [("scala213_over_39_rejected_by_sbt", "Scala 2.13 поверх модуля на 3.9 — отказ sbt"),
              ("forced_upgrade_breaks_scalac", "с allowUnsafeScalaLibUpgrade — падает scalac 2.13"),
              ("scala213_over_37_works", "поверх модуля на 3.7.4 — работает"),
              ("mixed_suffixes_rejected", "смешение _3 и _2.13 — отказ sbt"),
              ("single_suffix_works", "один суффикс — работает")],
    "fat_jar": [("default_builds_plain_and_http4s", "умолчание: plain и http4s собираются"),
                ("default_fails_zio_on_unroll_and_netty", "умолчание: ZIO-HTTP — конфликт @unroll и файлов Netty"),
                ("default_fails_pekko_on_module_info", "умолчание: Pekko — конфликт module-info.class"),
                ("naive_pekko_fails_at_runtime", "«первый файл»: Pekko падает при старте без настроек pekko"),
                ("naive_keeps_one_reference_conf", "«первый файл»: один reference.conf из многих, без pekko"),
                ("naive_loses_main_class", "«первый файл»: манифест чужого jar, без Main-Class"),
                ("careful_concatenates_all", "точечные правила: все reference.conf склеены"),
                ("careful_all_work", "точечные правила: все четыре работают")],
    "native": [("services_build_without_own_metadata", "сервисы собираются и отвечают без своих метаданных"),
               ("libraries_ship_metadata", "библиотеки несут метаданные native image"),
               ("structural_type_needs_metadata", "структурный тип без метаданных — NoSuchMethodException"),
               ("pekko_needs_metadata", "Pekko без метаданных — нет конструктора для рефлексии"),
               ("agent_metadata_fixes_both", "метаданные агента чинят оба")],
    "startup": [("all_valid", "все ответы верны"),
                ("aot_cache_under_0_7_jvm", "AOT-кеш: первый ответ — не более 0,7 от JVM"),
                ("native_under_0_25_jvm", "native: первый ответ — не более 0,25 от JVM"),
                ("native_rss_under_0_6_jvm", "native: память после серии — не более 0,6 от JVM")],
    "unsafe": [("plain_silent", "plain без предупреждения"),
               ("library_stacks_warn", "http4s, ZIO-HTTP и Pekko — предупреждение о sun.misc.Unsafe"),
               ("deny_breaks_library_stacks", "с deny они не стартуют"),
               ("own_scala39_code_survives_deny", "свой код на Scala 3.9 работает и с deny"),
               ("old_lazy_vals_in_libraries", "lazy val старой схемы — в библиотеках, не в своих модулях")],
    "images": [("jars_reproducible", "jar'ы воспроизводимы"),
               ("layers_differ_without_timestamp_control", "без управления временем слои разные"),
               ("layers_identical_with_rewrite_timestamp", "с SOURCE_DATE_EPOCH и rewrite-timestamp — одинаковые"),
               ("manifest_identical_with_rewrite_timestamp", "и манифест образа одинаковый"),
               ("code_change_touches_app_layer_only", "правка кода меняет только слой приложения, в 50 раз меньше слоя зависимостей (сжатые)"),
               ("fat_jar_change_ships_whole_jar", "у fat-jar меняется слой со всем jar"),
               ("native_change_ships_whole_binary", "у native меняется слой со всем бинарником"),
               ("native_rebuild_changes_same_layer", "пересборка native без правки меняет тот же слой, бинарники различаются"),
               ("useradd_layer_records_build_day", "слой с useradd содержит номер дня сборки"),
               ("jlink_three_modules", "jlink: три модуля"),
               ("fat_root_others_unprivileged", "fat-jar на JDK — root, остальные — 1001"),
               ("all_images_serve", "все шесть образов отвечают верно"),
               ("code_change_visible_through_api", "правка видна через POST /orders: старый и новый текст 422 во всех вариантах")],
}


def describe(key, a):
    return "; ".join("%s: %s" % (t, fmt(a[k])) for k, t in TITLES[key])
