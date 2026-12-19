-- Схема стенда статьи 5: заказы, строки заказов, склад. Начальные данные детерминированы.
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

DROP TABLE IF EXISTS order_lines, orders, stock, docs;

CREATE TABLE orders (
  id       bigserial PRIMARY KEY,
  customer text NOT NULL,
  state    text NOT NULL
);

CREATE TABLE order_lines (
  order_id    bigint NOT NULL REFERENCES orders(id),
  sku         text   NOT NULL,
  qty         int    NOT NULL CHECK (qty > 0),
  price_cents bigint NOT NULL CHECK (price_cents >= 0),
  PRIMARY KEY (order_id, sku)
);

CREATE TABLE stock (
  sku       text PRIMARY KEY,
  available int  NOT NULL CHECK (available >= 0)
);

-- Для опыта с jsonb в Quill.
CREATE TABLE docs (
  id      bigint PRIMARY KEY,
  payload jsonb  NOT NULL
);

INSERT INTO stock (sku, available) SELECT 'sku-' || i, 1000 FROM generate_series(1, 5) AS i;
INSERT INTO orders (customer, state) SELECT 'customer-' || i, 'Created' FROM generate_series(1, 100) AS i;
INSERT INTO order_lines (order_id, sku, qty, price_cents)
  SELECT o, 'sku-' || (((o + l) % 5) + 1), l, 100 * l FROM generate_series(1, 100) AS o, generate_series(1, 3) AS l;
-- Заказ без строк: схема его допускает, и чтение страницы заказов обязано его не потерять.
DELETE FROM order_lines WHERE order_id = 50;
