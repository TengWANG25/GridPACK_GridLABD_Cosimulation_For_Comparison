#!/usr/bin/env bash
set -euo pipefail

export TX_OUTPUT_DIR="${TX_OUTPUT_DIR:-aggregated_cosim_118/build}"
export TX_P_GAIN="${TX_P_GAIN:-0.8332400585946128}"
export TX_Q_GAIN="${TX_Q_GAIN:-0.908724372280678}"

exec ./aggregated_cosim_118/build/powerflow_agg_ex.x "$@"
