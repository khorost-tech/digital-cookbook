#!/usr/bin/env bash
#
# run-all.sh — полный прогон стенда security/mtls. Запускать из каталога
# стенда. Нужны Docker и Python 3; для оси certmanager — kubectl и
# KUBECONFIG на кластер с cert-manager (SKIP_K8S=1 — оставить фикстуру
# certmanager прошлой сессии и сказать об этом).
# Первая упавшая ступень обрывает прогон, и маркер не ставится.
# FRESH=1 — пересобрать mtlsbench и Java-сервер, выпустить PKI заново (вторая сессия).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Свободное место до старта: образы Go и JDK и сборка занимают до 3 ГБ, при
# нехватке сессия падает посередине с «no space left on device». Меряем и
# диск Docker (на Mac — диск его VM), и диск хоста. MIN_FREE_GB — переопределить порог.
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
    echo "run-all: kubectl не достаёт до кластера (KUBECONFIG?); SKIP_K8S=1 — без оси certmanager." >&2
    exit 1
  }
fi

if [ "${FRESH:-0}" = 1 ]; then
  rm -rf out
fi
for axis in identity revocation rotation stream; do
  python3 scripts/run-$axis.py
done
if [ "${SKIP_K8S:-0}" = 1 ]; then
  echo "run-all: ось certmanager пропущена, фикстура — прошлой сессии" >&2
else
  python3 scripts/run-certmanager.py
fi
python3 scripts/run-manifest.py
python3 scripts/run-marker.py      # последним: проверки и диверсии внутри
