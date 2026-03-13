#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

docker run --rm \
  -v "${ROOT_DIR}:/work" \
  -w /work \
  roi-img \
  /bin/bash -lc '
    cmake -S standalone_118 -B standalone_118/build
    cmake --build standalone_118/build -j4
    cd standalone_118/build
    mpirun -np 1 ./tx118_standalone.x 118_standalone.xml tx118
  '
