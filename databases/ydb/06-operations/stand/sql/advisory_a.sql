SELECT pg_advisory_lock(7);
\! touch /tmp/sync/a_read; while [ ! -f /tmp/sync/b_done ]; do sleep 0.2; done
