-- B: прибавляет 1 к заблокированной строке и сразу читает её: дождался ли он A.
\! while [ ! -f /tmp/sync/a_read ]; do sleep 0.2; done
UPDATE acc SET bal = bal + 1 WHERE id = 1;
SELECT bal FROM acc WHERE id = 1;
