-- Исходная база PostgreSQL для опыта с миграцией: ограничения, последовательности, jsonb, таблица без ключа.
CREATE TABLE customers (id serial PRIMARY KEY, name text NOT NULL, email text UNIQUE, created timestamptz DEFAULT now());
CREATE TABLE orders (id bigserial PRIMARY KEY, customer int REFERENCES customers(id), amount numeric(10,2) CHECK (amount > 0), tags jsonb);
CREATE INDEX orders_customer ON orders (customer);
CREATE TABLE audit (at timestamptz, what text);
INSERT INTO customers (name, email) SELECT 'c' || g, 'c' || g || '@example.com' FROM generate_series(1, 50) g;
INSERT INTO orders (customer, amount, tags) SELECT 1 + g % 50, g * 1.5, '{"k": 1}' FROM generate_series(1, 200) g;
INSERT INTO audit SELECT now(), 'e' || g FROM generate_series(1, 5) g;
