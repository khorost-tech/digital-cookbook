#!/usr/bin/env bash
#
# run-all.sh — полный прогон стенда security/supply-chain. Запускать из
# каталога стенда. Нужны Docker (с buildx) и Python 3 и интернет: базы
# уязвимостей Trivy и Grype, keyless-проверка, ttl.sh. Для оси admission —
# kubectl и KUBECONFIG на кластер с выходом в интернет (SKIP_K8S=1 —
# оставить фикстуру admission прошлой сессии и сказать об этом).
# FRESH=1 — пустой registry, кеши баз уязвимостей и builder заново (вторая сессия).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Свободное место: инструменты, базы уязвимостей и образы — до 8 ГБ.
need_gb=${MIN_FREE_GB:-8}
vm_gb=$(docker run --rm --quiet busybox:1.37.0 df -Pk / | awk 'NR == 2 {print int($4 / 1048576)}')
host_gb=$(df -Pk . | awk 'NR == 2 {print int($4 / 1048576)}')
free_gb=$(( vm_gb < host_gb ? vm_gb : host_gb ))
if [ "$free_gb" -lt "$need_gb" ]; then
  echo "run-all: свободно $free_gb ГБ (Docker $vm_gb, хост $host_gb), стенду нужно $need_gb." >&2
  exit 1
fi
if [ "${SKIP_K8S:-0}" != 1 ]; then
  kubectl version --request-timeout=10s >/dev/null || {
    echo "run-all: kubectl не достаёт до кластера (KUBECONFIG?); SKIP_K8S=1 — без оси admission." >&2
    exit 1
  }
fi

if [ "${FRESH:-0}" = 1 ]; then
  docker compose -p sec-supply down -v
  docker volume rm -f sec-trivy-cache sec-grype-cache >/dev/null
  docker buildx rm sec-supply-builder >/dev/null 2>&1 || true
  rm -rf out
fi
for axis in sbom scan sign pinning provenance; do
  python3 scripts/run-$axis.py
done
if [ "${SKIP_K8S:-0}" = 1 ]; then
  echo "run-all: ось admission пропущена, фикстура — прошлой сессии" >&2
else
  python3 scripts/run-admission.py
fi
python3 scripts/run-manifest.py
python3 scripts/run-marker.py      # последним: проверки и диверсии внутри
docker compose -p sec-supply stop
