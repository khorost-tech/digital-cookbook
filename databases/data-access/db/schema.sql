-- Схема стенда: авторы и книги (один ко многим), теги с уникальным именем, документ с версией строки,
-- строка с «неудобными» типами.
CREATE TABLE author (id bigint PRIMARY KEY, name text NOT NULL, bio text NOT NULL);
CREATE TABLE book (id bigint PRIMARY KEY, author_id bigint NOT NULL REFERENCES author (id), title text NOT NULL);
CREATE TABLE tag (id bigserial PRIMARY KEY, name text NOT NULL UNIQUE);
CREATE TABLE doc (id bigint PRIMARY KEY, title text NOT NULL, body text NOT NULL, version int NOT NULL DEFAULT 0);
CREATE TABLE measure (id bigint PRIMARY KEY, big bigint NOT NULL, amount numeric(10, 2) NOT NULL);

-- пять авторов по три книги; шестой — тёзка пятого (имя не уникально) со своими тремя книгами; седьмой — без книг
INSERT INTO author SELECT a, 'author-' || a, 'bio-' || a FROM generate_series(1, 5) a;
INSERT INTO author VALUES (6, 'author-5', 'bio-6'), (7, 'author-7', 'bio-7');
INSERT INTO book SELECT (a - 1) * 3 + b, a, 'book-' || a || '-' || b FROM generate_series(1, 6) a, generate_series(1, 3) b;
INSERT INTO doc VALUES (1, 'title-0', 'body-0', 0);
-- 2^53 + 1: не помещается в double без потерь; 0.10 — не представимо в двоичной дроби
INSERT INTO measure VALUES (1, 9007199254740993, 0.10);
