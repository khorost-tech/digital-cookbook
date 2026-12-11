\! while [ ! -f /tmp/sync/a_read ]; do sleep 0.2; done
SELECT pg_try_advisory_lock(7);
\! touch /tmp/sync/b_done
