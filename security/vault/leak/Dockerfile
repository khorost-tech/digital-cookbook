# Секрет «удалён» в следующем слое — но слой с ним остаётся в образе.
FROM busybox:1.37.0@sha256:bdf57e528e45e4433820e045b29b4597825a1c9e38353532d90a01445013f82e
COPY token.txt /tmp/token.txt
RUN cat /tmp/token.txt > /dev/null && rm /tmp/token.txt
