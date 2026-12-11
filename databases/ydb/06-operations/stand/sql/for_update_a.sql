-- A: блокирует строку FOR UPDATE, держит её несколько секунд и прибавляет 10.
BEGIN;
SELECT bal FROM acc WHERE id = 1 FOR UPDATE;
\! touch /tmp/sync/a_read; sleep 5
UPDATE acc SET bal = bal + 10 WHERE id = 1;
COMMIT;
