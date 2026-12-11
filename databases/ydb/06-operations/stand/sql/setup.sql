-- Таблицы опытов «принимается, но значит другое»: счёт и таблица для точки сохранения.
CREATE TABLE acc (id int PRIMARY KEY, bal int);
INSERT INTO acc VALUES (1, 100);
CREATE TABLE sp (id int PRIMARY KEY, name text);
