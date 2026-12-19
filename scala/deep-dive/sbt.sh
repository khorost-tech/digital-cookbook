#!/usr/bin/env bash
# sbt в сборочном контейнере: на хост ничего не ставится, кеши зависимостей — в именованных томах.
#   ./sbt.sh <каталог sbt-проекта> <команды sbt...>
#   ./sbt.sh service plain/stage
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
dir=$1; shift
docker image inspect scala-stand-build:local >/dev/null 2>&1 || docker build -q -t scala-stand-build:local -f Dockerfile.build . >/dev/null
exec docker run --rm -i \
    -v "$PWD/$dir":/work \
    -v scala-stand-cache:/root/.cache -v scala-stand-ivy:/root/.ivy2 -v scala-stand-sbt:/root/.sbt \
    scala-stand-build:local sbt -batch "$@" </dev/null
