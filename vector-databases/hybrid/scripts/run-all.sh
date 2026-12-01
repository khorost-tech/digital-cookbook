#!/usr/bin/env bash
#
# run-all.sh — полный прогон стенда vector-databases/hybrid. Запускать из
# каталога стенда. Нужен собранный датасет (стенд vector-databases/dataset).
# quality пишет прогоны в out/runs, остальные оси их читают; контроль метрик
# и RRF разбирается сразу после quality.
# FRESH=1 — пустые тома, пересборка hbench, образа rerank и jar (вторая сессия).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Свободное место до старта: тома баз, образы и промежуточные выдачи стенда
# занимают до 12 ГБ, при нехватке сессия падает посередине с «no space left on
# device». Меряем и диск Docker (на Mac — диск его VM), и диск хоста: файл
# диска VM растёт на хосте, и предел VM может быть больше свободного места.
# MIN_FREE_GB — переопределить порог.
need_gb=${MIN_FREE_GB:-12}
vm_gb=$(docker run --rm --quiet busybox:1.37.0 df -Pk / | awk 'NR == 2 {print int($4 / 1048576)}')
host_gb=$(df -Pk . | awk 'NR == 2 {print int($4 / 1048576)}')
free_gb=$(( vm_gb < host_gb ? vm_gb : host_gb ))
if [ "$free_gb" -lt "$need_gb" ]; then
  echo "run-all: свободно $free_gb ГБ (Docker $vm_gb, хост $host_gb), стенду нужно $need_gb." >&2
  echo "Освободить: docker system df; тома завершённых стендов — docker compose -p <проект> down -v." >&2
  exit 1
fi

if [ "${FRESH:-0}" = 1 ]; then
  docker compose -p vdb-hybrid down -v
  docker image rm -f vdb-hybrid-rerank >/dev/null 2>&1 || true
  rm -rf out java/target
fi
for axis in quality control signals rerank; do
  python3 scripts/run-$axis.py
  python3 scripts/analyze.py $axis >/dev/null
done
python3 scripts/run-manifest.py
python3 scripts/run-marker.py      # последним: проверки и диверсии внутри
docker compose -p vdb-hybrid stop
