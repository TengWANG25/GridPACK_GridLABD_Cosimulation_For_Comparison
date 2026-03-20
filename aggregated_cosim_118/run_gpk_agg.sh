#!/usr/bin/env bash
set -euo pipefail

export TX_OUTPUT_DIR="${TX_OUTPUT_DIR:-aggregated_cosim_118/build}"
export TX_P_GAIN="${TX_P_GAIN:-0.8298447957290795}"
export TX_Q_GAIN="${TX_Q_GAIN:-0.838298009902963}"
export TX_LOAD_MODE="${TX_LOAD_MODE:-add}"

exec ./aggregated_cosim_118/build/powerflow_agg_ex.x "$@"
