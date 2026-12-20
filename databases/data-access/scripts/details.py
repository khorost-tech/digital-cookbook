"""Человекочитаемый detail строки фикстуры: из признаков actual."""

NAMES = {"go-pgx": "pgx", "go-gorm": "GORM", "java-jdbc": "JDBC", "java-hibernate": "Hibernate", "cs-dapper": "Dapper",
         "cs-efcore": "EF Core", "py-psycopg": "psycopg", "py-sqlalchemy": "SQLAlchemy", "node-pg": "pg", "node-prisma": "Prisma"}


def yes(b):
    return "да" if b else "нет"


def val(v):
    return "—" if v is None else ("да" if v is True else "нет" if v is False else str(v))


def by_app(d, fmt=val):
    return ", ".join("%s — %s" % (NAMES[k], fmt(v)) for k, v in d.items())


def describe(key, a, extra):
    if key == "control":
        return ("запросов в контрольном сценарии (ожидается 2): %s; авторов в list: %s; книг в list: %s; "
                "list совпал с данными схемы (по id автора и книги) у всех: %s") % (
            by_app(a["probe_statements"]), by_app(a["list_authors"]), by_app(a["list_books_total"]), yes(a["list_digest_matches_seed"]))
    if key == "list":
        return "запросов на «авторы с книгами»: %s; Hibernate с внутренним join fetch вернул авторов: %s" % (
            by_app(a["statements"]), a["hibernate_inner_join_fetch_authors"])
    if key == "naive":
        return "без явной загрузки связи — запросов: %s; книг получено: %s; Prisma: ошибка компиляции %s, при выполнении %s" % (
            by_app(a["statements"]), by_app(a["books_total"]), a["prisma_compile_error"] or "нет", a["prisma_runtime_error"] or "нет")
    if key == "update":
        return ("смена одного поля — запросов: %s; столбцов в SET: %s; итоговая строка верна: %s; "
                "GORM Update(\"name\", …) — столбцов в SET: %s, строка верна: %s") % (
            by_app(a["statements"]), by_app(a["set_columns"]), by_app(a["after_ok"]), a["gorm_update_column_set_columns"],
            yes(a["gorm_update_column_after_ok"]))
    if key == "concurrency":
        return ("два писателя, имя и биография: имя первого сохранилось — %s; биография второго — %s; "
                "версия строки встроена: %s; второй писатель отвергнут именно конфликтом версии: %s; "
                "первая запись сохранилась, вторая отвергнута: %s; ошибка соединения не принята за конфликт: %s; "
                "контроли классификатора: %s") % (
            by_app(a["lost_update_name_kept"]), by_app(a["lost_update_bio_kept"]), by_app(a["version_supported"]),
            by_app(a["version_conflict_detected"]), by_app(a["version_first_kept_second_rejected"]),
            by_app(a["connection_error_not_conflict"]), "сошлись" if a["classifier_controls_ok"] else "не сошлись")
    if key == "batch":
        sub = lambda d: "; ".join("%s — осталось %d, INSERT %d, явный BEGIN у соединения записи %s" % (
            NAMES[k], v["persisted"], v["insert_statements"], val(v["explicit_begin"])) for k, v in d.items())
        bc = a["begin_controls"]
        return ("три вставки, третья нарушает UNIQUE — осталось строк: %s; код ошибки: %s; операторов INSERT: %s; "
                "явный BEGIN у соединения записи: %s; без дубликата осталось строк: %s; сырой SQL в явной транзакции: %s; "
                "сырой SQL одним многострочным INSERT: %s; контроли разбора журнала: BEGIN только у служебного соединения — %s, "
                "блок открыт до начального маркера — %s") % (
            by_app(a["persisted"]), by_app(a["error_code"]), by_app(a["insert_statements"]), by_app(a["explicit_begin"]),
            by_app(a["ok_persisted"]), sub(a["batch_tx"]), sub(a["batch_multirow"]),
            val(bc["batch_foreign_begin"]), val(bc["batch_tx_before_marker"]))
    if key == "untyped":
        return "bigint без указания типа: %s; 2^53+1 без потерь: %s; numeric: %s" % (
            by_app(a["big_type"]), by_app(a["big_exact"]), by_app(a["amount_type"]))
    return ""
