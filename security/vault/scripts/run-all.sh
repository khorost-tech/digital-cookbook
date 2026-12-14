#!/usr/bin/env bash
#
# run-all.sh — полный прогон стенда security/vault. Запускать из каталога
# стенда. Нужны Docker и Python 3; для оси k8sauth — kubectl и KUBECONFIG на
# кластер (SKIP_K8S=1 — оставить фикстуру k8sauth прошлой сессии и сказать
# об этом). Первая упавшая ступень обрывает прогон, и маркер не ставится.
# FRESH=1 — пустые тома Vault и PostgreSQL, пересборка vaultbench (вторая сессия).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Свободное место до старта: образы Vault, PostgreSQL, Go и сборка — до 3 ГБ.
# Меряем и диск Docker (на Mac — диск его VM), и диск хоста. MIN_FREE_GB — порог.
need_gb=${MIN_FREE_GB:-3}
vm_gb=$(docker run --rm --quiet busybox:1.37.0 df -Pk / | awk 'NR == 2 {print int($4 / 1048576)}')
host_gb=$(df -Pk . | awk 'NR == 2 {print int($4 / 1048576)}')
free_gb=$(( vm_gb < host_gb ? vm_gb : host_gb ))
if [ "$free_gb" -lt "$need_gb" ]; then
  echo "run-all: свободно $free_gb ГБ (Docker $vm_gb, хост $host_gb), стенду нужно $need_gb." >&2
  exit 1
fi
if [ "${SKIP_K8S:-0}" != 1 ]; then
  kubectl version --request-timeout=10s >/dev/null || {
    echo "run-all: kubectl не достаёт до кластера (KUBECONFIG?); SKIP_K8S=1 — без оси k8sauth." >&2
    exit 1
  }
fi

if [ "${FRESH:-0}" = 1 ]; then
  docker compose -p sec-vault --profile agent down -v
  rm -rf out
fi
for axis in leaks kv dynamic transit approle agent; do
  python3 scripts/run-$axis.py
done
if [ "${SKIP_K8S:-0}" = 1 ]; then
  echo "run-all: ось k8sauth пропущена, фикстура — прошлой сессии" >&2
else
  python3 scripts/run-k8sauth.py
fi
python3 scripts/run-manifest.py
python3 scripts/run-marker.py      # последним: проверки и диверсии внутри
docker compose -p sec-vault --profile agent stop
