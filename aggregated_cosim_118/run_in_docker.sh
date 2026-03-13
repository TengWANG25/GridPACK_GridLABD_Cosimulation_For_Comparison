#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

DIST_POWER_SCALE="${DIST_POWER_SCALE:-10}"
TX_P_GAIN="${TX_P_GAIN:-0.8332400585946128}"
TX_Q_GAIN="${TX_Q_GAIN:-0.908724372280678}"
TX_LOAD_MODE="${TX_LOAD_MODE:-replace}"
TX_TARGET_BUS="${TX_TARGET_BUS:-2}"
TX_PERIOD="${TX_PERIOD:-1}"
TX_TOTAL_INTERVAL="${TX_TOTAL_INTERVAL:-60}"
TX_OUTPUT_DIR="${TX_OUTPUT_DIR:-aggregated_cosim_118/build}"

docker run --rm \
  -e DIST_POWER_SCALE \
  -e TX_P_GAIN \
  -e TX_Q_GAIN \
  -e TX_LOAD_MODE \
  -e TX_TARGET_BUS \
  -e TX_PERIOD \
  -e TX_TOTAL_INTERVAL \
  -e TX_OUTPUT_DIR \
  -v "${ROOT_DIR}:/work" \
  -w /work \
  roi-img \
  /bin/bash -lc '
    cmake -S aggregated_cosim_118 -B aggregated_cosim_118/build
    cmake --build aggregated_cosim_118/build -j4
    helics run --path=ieee8500_gpk_agg_cosim_runner.json
    python3 aggregated_cosim_118/plot_tx_agg.py --out_dir aggregated_cosim_118/build
  '
