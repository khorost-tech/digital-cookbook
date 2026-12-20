"""Сырой SQL в Python: psycopg 3. Соединение по умолчанию открывает транзакцию на первом операторе и ждёт commit;
блок with connect() коммитит на выходе или откатывает при исключении.
Протокол стенда: перед сценарием и после него — запрос-маркер, по маркерам стенд считает запросы в логе PostgreSQL."""
import json
import os

import psycopg

APP = "py-psycopg"
DSN = os.environ["DSN"] + " application_name=" + APP


def emit(scenario, **data):
    print(json.dumps({"scenario": scenario, **data}), flush=True)


def mark(conn, edge, scenario):
    conn.execute("SELECT 'da-mark %s %s %s'" % (edge, APP, scenario))


with psycopg.connect(DSN, autocommit=True) as aux:  # служебное соединение: маркеры и подготовка данных
    def reset():
        aux.execute("DELETE FROM tag")
        aux.execute("INSERT INTO tag (name) VALUES ('dup')")

    def result(code):
        return {"persisted": aux.execute("SELECT count(*) FROM tag WHERE name <> 'dup'").fetchone()[0], "error_code": code}

    def insert_each(*names):
        """Три вставки в блоке with connect(): транзакция драйвера по умолчанию, commit на выходе."""
        try:
            with psycopg.connect(DSN) as conn:
                for name in names:
                    conn.execute("INSERT INTO tag (name) VALUES (%s)", (name,))
            return ""
        except psycopg.Error as e:
            return e.sqlstate

    conn = psycopg.connect(DSN)
    conn.execute("SELECT count(*) FROM book").fetchone()
    mark(aux, "begin", "probe")
    conn.execute("SELECT count(*) FROM author").fetchone()
    conn.execute("SELECT count(*) FROM author").fetchone()
    mark(aux, "end", "probe")
    conn.close()
    emit("probe")

    # list — один LEFT JOIN (автор без книг тоже нужен), сборка в коде по id автора
    with psycopg.connect(DSN) as conn:
        mark(aux, "begin", "list")
        authors = {}
        for aid, name, bid, title in conn.execute(
                "SELECT a.id, a.name, b.id, b.title FROM author a LEFT JOIN book b ON b.author_id = a.id ORDER BY a.id, b.id"):
            books = authors.setdefault(aid, (name, []))[1]
            if bid is not None:
                books.append((bid, title))
        mark(aux, "end", "list")
    digest = ";".join("%d:%s:%s" % (aid, name, ",".join("%d=%s" % b for b in sorted(bs))) for aid, (name, bs) in sorted(authors.items()))
    emit("list", authors=len(authors), books_total=sum(len(bs) for _, bs in authors.values()), digest=digest)

    # batch — три вставки в блоке with connect(), третья нарушает UNIQUE
    reset()
    mark(aux, "begin", "batch")
    code = insert_each("t1", "t2", "dup")
    mark(aux, "end", "batch")
    emit("batch", **result(code))

    # batch_ok — тот же путь без дубликата: контроль успешной записи
    reset()
    mark(aux, "begin", "batch_ok")
    code = insert_each("t1", "t2", "t3")
    mark(aux, "end", "batch_ok")
    emit("batch_ok", **result(code))

    # batch_tx — те же три вставки в явной транзакции conn.transaction() на соединении в autocommit
    reset()
    mark(aux, "begin", "batch_tx")
    code = ""
    try:
        with psycopg.connect(DSN, autocommit=True) as conn, conn.transaction():
            for name in ("t1", "t2", "dup"):
                conn.execute("INSERT INTO tag (name) VALUES (%s)", (name,))
    except psycopg.Error as e:
        code = e.sqlstate
    mark(aux, "end", "batch_tx")
    emit("batch_tx", **result(code))

    # batch_multirow — один многострочный INSERT на соединении в autocommit
    reset()
    mark(aux, "begin", "batch_multirow")
    code = ""
    try:
        with psycopg.connect(DSN, autocommit=True) as conn:
            conn.execute("INSERT INTO tag (name) VALUES (%s), (%s), (%s)", ("t1", "t2", "dup"))
    except psycopg.Error as e:
        code = e.sqlstate
    mark(aux, "end", "batch_multirow")
    emit("batch_multirow", **result(code))

    # untyped — кортеж из курсора: типы выбирает psycopg
    big, amount = aux.execute("SELECT big, amount FROM measure WHERE id = 1").fetchone()
    emit("untyped", big_type=type(big).__module__ + "." + type(big).__qualname__, big_text=str(big),
         amount_type=type(amount).__module__ + "." + type(amount).__qualname__)
