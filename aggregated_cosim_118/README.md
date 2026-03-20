# GridPACK and GridLAB-D  Co-simulation Using Aggregated Load

This case runs the IEEE 118 transmission system in GridPACK with a single aggregated feeder injection at bus 2.

Key differences from the original co-simulation:

- The feeder power is summed as `Sa + Sb + Sc`.
- GridPACK solves the 118-bus case once per time step.
- The solved positive-sequence bus voltage is republished to GridLAB-D as a balanced three-phase voltage.

Environment variables:

- `DIST_POWER_SCALE`: scales GridLAB-D feeder power before sending it to GridPACK. Default: `10`.
- `TX_P_GAIN`: multiplies the real part of aggregated feeder power after summing `Sa + Sb + Sc`. Code default: `1.0`. The provided launch scripts default this to `0.8298447957290795`, calibrated in `TX_LOAD_MODE=add` so the settled coupled run lands near the ANDES/OpenDSS reference `P=1.0231`.
- `TX_Q_GAIN`: multiplies the imaginary part of aggregated feeder power after summing `Sa + Sb + Sc`. Code default: `1.0`. The provided launch scripts default this to `0.838298009902963`, calibrated in `TX_LOAD_MODE=add` so the settled coupled run lands near the ANDES/OpenDSS reference `Q=0.1775`.
- `TX_POWER_GAIN`: optional backward-compatible scalar fallback. If `TX_P_GAIN` or `TX_Q_GAIN` are unset, they fall back to this shared gain.
- `TX_LOAD_MODE`: `replace` or `add`. Code default: `replace`. The provided launch scripts default this to `add` so the feeder is added on top of the native IEEE-118 bus-2 load.
- `TX_TARGET_BUS`: transmission bus to inject at. Default: `2`.
- `TX_PERIOD`: HELICS time period in seconds. Default: `1`.
- `TX_TOTAL_INTERVAL`: total simulation time in seconds. Default: `60`.

Outputs:

- `aggregated_cosim_118/build/tx_agg_bus2.csv`: time series of feeder power and bus 2 voltage.
- `aggregated_cosim_118/build/tx_bus_voltages_agg.csv`: final solved voltage for every transmission bus.
- `aggregated_cosim_118/build/tx_agg_bus2_timeseries.png`: feeder P/Q and bus 2 voltage over time.
- `aggregated_cosim_118/build/tx_bus_voltages_agg.png`: final transmission voltage profile across all buses.

Plotting:

- `python3 aggregated_cosim_118/plot_tx_agg.py`
- `python3 aggregated_cosim_118/plot_compare_tx_runs.py --csv-b path/to/reference.csv --label-a GridPACK-GridLAB-D --label-b ANDES-OpenDSS`
- `python3 aggregated_cosim_118/plot_compare_tx_runs.py --csv-a aggregated_cosim_118/build/tx_agg_bus2.csv --label-a GridPACK-GridLAB-D --hold-final-a --csv-b /home/teng/benchmark_118_10_8500_Andes_OpenDSS/parsed_transmission.csv --label-b ANDES-OpenDSS --state-col-b state --state-value-b NEXT_STEP --time-unit-out hours --out aggregated_cosim_118/plots/gridpack_vs_andes.png`
- Manual plotting writes PNGs to `aggregated_cosim_118/plots/` by default.
- `aggregated_cosim_118/run_in_docker.sh` runs the co-simulation and writes PNGs into `TX_OUTPUT_DIR`.
