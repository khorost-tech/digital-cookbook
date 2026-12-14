-- Таблица, к которой ходят выданные Vault креды; пользователей стенда
-- создаёт сам Vault (database secrets engine).
CREATE TABLE orders (id int PRIMARY KEY, item text NOT NULL);
INSERT INTO orders VALUES (1, 'книга'), (2, 'лампа'), (3, 'чайник');

-- Роли, которыми Vault ходит в базу без суперпользователя (ось dynamic):
-- vault_mgr — минимум для полного цикла: создать роль, выдать ей право на
-- orders (нужна GRANT OPTION), разорвать её сессии (pg_signal_backend), удалить;
-- vault_bare — только CREATEROLE, отрицательный контроль.
CREATE ROLE vault_mgr WITH LOGIN PASSWORD 'vault-mgr-stand-only' CREATEROLE;
GRANT SELECT ON orders TO vault_mgr WITH GRANT OPTION;
GRANT pg_signal_backend TO vault_mgr;
CREATE ROLE vault_bare WITH LOGIN PASSWORD 'vault-bare-stand-only' CREATEROLE;
