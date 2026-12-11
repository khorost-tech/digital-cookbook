-- A: читает баланс, ждёт, пока B его изменит, и пишет значение, посчитанное по прочитанному.
BEGIN ISOLATION LEVEL READ COMMITTED;
SELECT bal FROM acc WHERE id = 1 \gset
\! touch /tmp/sync/a_read; while [ ! -f /tmp/sync/b_done ]; do sleep 0.2; done
UPDATE acc SET bal = :bal + 10 WHERE id = 1;
COMMIT;
