"""ORM в Python: SQLAlchemy 2.x поверх psycopg 3. Модели — классы с Mapped[], изменения отслеживает Session
(unit of work), запись — при commit. relationship() по умолчанию lazy="select": связь грузится при обращении.
Протокол стенда: перед сценарием и после него — запрос-маркер, по маркерам стенд считает запросы в логе PostgreSQL."""
import json
import os

from sqlalchemy import BigInteger, ForeignKey, create_engine, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, selectinload

APP = "py-sqlalchemy"


class Base(DeclarativeBase):
    pass


class Author(Base):
    __tablename__ = "author"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str]
    bio: Mapped[str]
    books: Mapped[list["Book"]] = relationship(back_populates="author")


class Book(Base):
    __tablename__ = "book"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("author.id"))
    title: Mapped[str]
    author: Mapped[Author] = relationship(back_populates="books")


class Tag(Base):
    __tablename__ = "tag"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str]


class Doc(Base):
    __tablename__ = "doc"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    title: Mapped[str]
    body: Mapped[str]
    version: Mapped[int] = mapped_column()
    # версия строки: UPDATE ... WHERE id = ? AND version = ?, ноль строк — StaleDataError
    __mapper_args__ = {"version_id_col": version}


engine = create_engine(os.environ["SQLALCHEMY_URL"], connect_args={"application_name": APP})


def emit(scenario, **data):
    print(json.dumps({"scenario": scenario, **data}), flush=True)


def mark(edge, scenario):
    with engine.connect() as c:
        c.execute(text("SELECT 'da-mark %s %s %s'" % (edge, APP, scenario)))


def exec_(sql):
    with engine.begin() as c:
        c.execute(text(sql))


def row(table, id_, *cols):
    """Итоговые значения строки — сырым запросом, мимо сессии."""
    with engine.connect() as c:
        r = c.execute(text("SELECT %s FROM %s WHERE id = %d" % (", ".join(cols), table, id_))).one()
    return dict(zip(cols, r))


def digest(authors):
    return ";".join("%d:%s:%s" % (a.id, a.name, ",".join("%d=%s" % (b.id, b.title) for b in sorted(a.books, key=lambda b: b.id)))
                    for a in sorted(authors, key=lambda a: a.id))


def reset():
    exec_("DELETE FROM tag")
    exec_("INSERT INTO tag (name) VALUES ('dup')")


def batch(*names):
    """add_all и один commit сессии."""
    try:
        with Session(engine) as s:
            s.add_all([Tag(name=n) for n in names])
            s.commit()
        return ""
    except DBAPIError as e:
        return getattr(e.orig, "sqlstate", "") or ""


def result(code):
    with engine.connect() as c:
        return {"persisted": c.execute(text("SELECT count(*) FROM tag WHERE name <> 'dup'")).scalar(), "error_code": code}


with Session(engine) as s:
    s.scalar(select(func.count()).select_from(Book))
    mark("begin", "probe")
    s.execute(text("SELECT count(*) FROM author")).scalar()
    s.execute(text("SELECT count(*) FROM author")).scalar()
    mark("end", "probe")
emit("probe")

# list — связь явно: selectinload (рекомендация документации для коллекций)
with Session(engine) as s:
    mark("begin", "list")
    authors = s.scalars(select(Author).options(selectinload(Author.books)).order_by(Author.id)).all()
    d, total = digest(authors), sum(len(a.books) for a in authors)
    mark("end", "list")
emit("list", authors=len(authors), books_total=total, digest=d)

# naive — без опций загрузки: a.books грузится при первом обращении
with Session(engine) as s:
    mark("begin", "naive")
    authors = s.scalars(select(Author).order_by(Author.id)).all()
    total = sum(len(a.books) for a in authors)
    mark("end", "naive")
emit("naive", books_total=total)

# update — загрузить, поменять одно поле, commit
with Session(engine) as s:
    mark("begin", "update")
    a = s.get(Author, 1)
    a.name = "renamed"
    s.commit()
    mark("end", "update")
emit("update", after=row("author", 1, "name", "bio"))
exec_("UPDATE author SET name = 'author-1' WHERE id = 1")

# lost_update — два писателя (две сессии) загрузили автора 2: первый меняет имя, второй — биографию
with Session(engine) as s1, Session(engine) as s2:
    w1, w2 = s1.get(Author, 2), s2.get(Author, 2)
    mark("begin", "lost_update")
    w1.name = "writer-a"
    s1.commit()
    w2.bio = "writer-b"
    s2.commit()
    mark("end", "lost_update")
emit("lost_update", after=row("author", 2, "name", "bio"))
exec_("UPDATE author SET name = 'author-2', bio = 'bio-2' WHERE id = 2")

def chain(e):
    """Классы исключения и его причин (__cause__, __context__, .orig драйвера) — по ним стенд узнаёт механизм отказа."""
    out, seen = [], set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        out.append(type(e).__name__)
        e = getattr(e, "orig", None) or e.__cause__ or e.__context__
    return out


# version — то же с версией строки: второй писатель получает конфликт
conflict = []
with Session(engine) as s1, Session(engine) as s2:
    d1, d2 = s1.get(Doc, 1), s2.get(Doc, 1)
    mark("begin", "version")
    d1.title = "writer-a"
    s1.commit()
    try:
        d2.body = "writer-b"
        s2.commit()
    except Exception as e:  # noqa: BLE001 — класс исключения и есть результат
        conflict = chain(e)
        s2.rollback()
    mark("end", "version")
# отрицательный контроль: та же запись через соединение к закрытому порту — ошибка есть, но не конфликт версии
negative = []
try:
    bad = create_engine(os.environ["SQLALCHEMY_URL"].replace("@data-access-pg/", "@data-access-pg:1/"))
    with Session(bad) as s3:
        s3.get(Doc, 1).body = "writer-c"
        s3.commit()
except Exception as e:  # noqa: BLE001 — класс исключения и есть результат
    negative = chain(e)
emit("version", supported=True, conflict_chain=conflict, negative_chain=negative, after=row("doc", 1, "title", "body"))
exec_("UPDATE doc SET title = 'title-0', body = 'body-0', version = 0 WHERE id = 1")

# batch — add_all и один commit, третья запись нарушает UNIQUE
reset()
mark("begin", "batch")
code = batch("t1", "t2", "dup")
mark("end", "batch")
emit("batch", **result(code))

# batch_ok — тот же путь без дубликата: контроль успешной записи
reset()
mark("begin", "batch_ok")
code = batch("t1", "t2", "t3")
mark("end", "batch_ok")
emit("batch_ok", **result(code))

# untyped — text() без типов колонок: значения как их отдал драйвер
with engine.connect() as c:
    big, amount = c.execute(text("SELECT big, amount FROM measure WHERE id = 1")).one()
emit("untyped", big_type=type(big).__module__ + "." + type(big).__qualname__, big_text=str(big),
     amount_type=type(amount).__module__ + "." + type(amount).__qualname__)
