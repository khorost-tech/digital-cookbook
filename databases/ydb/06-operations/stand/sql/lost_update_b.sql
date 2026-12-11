-- B: между чтением и записью A прибавляет единицу и сразу фиксирует.
\! while [ ! -f /tmp/sync/a_read ]; do sleep 0.2; done
UPDATE acc SET bal = bal + 1 WHERE id = 1;
\! touch /tmp/sync/b_done
