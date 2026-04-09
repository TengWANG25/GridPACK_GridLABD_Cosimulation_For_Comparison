# GridPACK and GridLAB-D  Co-simulation Using Aggregated Load

This case runs the IEEE 118 transmission system in GridPACK with a single aggregated feeder injection at bus 2.

Key differences from the original co-simulation:

- The feeder power is summed as `Sa + Sb + Sc`.
- GridPACK solves the 118-bus case when the aggregated feeder power changes beyond the configured tolerance; otherwise it reuses the previous transmission solution and republishes the held voltage.
- The solved positive-sequence bus voltage is republished to GridLAB-D as a balanced three-phase voltage.

Environment variables:

- `DIST_POWER_SCALE`: scales GridLAB-D feeder power before sending it to GridPACK. Default: `10`.
- `TX_P_GAIN`: multiplies the real part of aggregated feeder power after summing `Sa + Sb + Sc`. Code default: `1.0`. The provided launch scripts default this to `0.8219274926752771`, calibrated in `TX_LOAD_MODE=add` so the settled coupled run lands near the ANDES/OpenDSS reference added feeder load `P=1.0231`.
- `TX_Q_GAIN`: multiplies the imaginary part of aggregated feeder power after summing `Sa + Sb + Sc`. Code default: `1.0`. The provided launch scripts default this to `0.6034709609773578`, calibrated in `TX_LOAD_MODE=add` so the settled coupled run lands near the ANDES/OpenDSS reference added feeder load `Q=0.1775`.
- `TX_POWER_GAIN`: optional backward-compatible scalar fallback. If `TX_P_GAIN` or `TX_Q_GAIN` are unset, they fall back to this shared gain.
- `TX_LOAD_MODE`: `replace` or `add`. Code default: `replace`. The provided launch scripts default this to `add` so the feeder is added on top of the native IEEE-118 bus-2 load.
- `TX_TARGET_BUS`: transmission bus to inject at. Default: `2`.
- `TX_PERIOD`: HELICS time period in seconds. Default: `1`.
- `TX_PREINIT`: enables the pre-start fixed-point initialization. Launch-script default: `1`. This solves GridLAB-D standalone and GridPACK solve-once repeatedly before HELICS starts, then seeds both federates with the converged transmission source voltage at reported `t=0`.
- `TX_PREINIT_MAX_ITERS`: maximum pre-start fixed-point iterations. Launch-script default: `8`.
- `TX_PREINIT_V_TOL`: pre-start source-voltage convergence tolerance in pu. Launch-script default: `1e-6`.
- `TX_PREINIT_S_TOL`: pre-start feeder-power convergence tolerance in pu. Launch-script default: `1e-6`.
- `TX_PREINIT_V_RELAX`: pre-start fixed-point voltage relaxation factor in `(0, 1]`. Launch-script default: `1.0`.
- `TX_INITIAL_V_REAL` and `TX_INITIAL_V_IMAG`: initial positive-sequence voltage seed in pu. Defaults: `1.0` and `0.0`. When `TX_PREINIT=1`, these are only the initial guess; the generated runtime case uses the converged seed.
- `TX_STARTUP_WARMUP`: optional legacy hidden startup seconds before the reported coupled time axis begins. Code and launch-script default: `0`.
- `TX_COUPLED_SETTLE`: optional legacy hidden coupled-settling window before CSV/plot reporting begins. Code and launch-script default: `0`.
- `TX_COUPLING_V_RELAX`: relaxation factor in `(0, 1]` for the GridPACK voltage that is published back to GridLAB-D during the reported run. Code and launch-script default: `1.0`.
- `TX_SOLVE_POWER_TOL`: feeder-power change threshold in pu for rerunning the GridPACK solve. Launch-script default: `1e-6`. If the change in total complex power is at or below this value, the previous GridPACK solution is reused.
- `TX_FORCE_SOLVE_INTERVAL`: optional maximum time in seconds to hold a reused GridPACK solution before forcing a fresh solve even if feeder power has not changed. Launch-script default: `0`, which disables periodic forced solves.
- `TX_PROGRESS_INTERVAL`: progress-print interval in seconds for reused-solve runs. Launch-script default: `900`.
- `TX_SOLVER_DEBUG`: optional PETSc/GridPACK solver debug logging toggle. Default: `false`. Leave this off for long runs, because PETSc monitor/viewer debug hooks are not meant to be recreated every co-simulation step.
- `TX_TOTAL_INTERVAL`: total simulation time in seconds. Default: `60`.
  `aggregated_cosim_118/run_in_docker.sh` defaults this to `86400`; with the default hidden warmup and settle values of `0`, it uses `TX_TOTAL_INTERVAL + TX_PERIOD` for the GridLAB-D runtime clock and rewrites a runtime copy of `IEEE_8500node.glm` so the distribution side covers the same horizon.
- `TX_GLD_SOLVER_METHOD`: GridLAB-D powerflow solver used only in the generated runtime GLM. Launch-script default: `FBS`.
- `TX_GLD_ITERATION_LIMIT`: GridLAB-D global iteration limit used only in the generated runtime GLM. Launch-script default: `500`.
- `TX_GLD_MAX_VOLTAGE_ERROR`: GridLAB-D `default_maximum_voltage_error` used only in the generated runtime GLM. Launch-script default: `1e-4`.
- `TX_GLD_LINE_LIMITS`: GridLAB-D `line_limits` setting used only in the generated runtime GLM. Launch-script default: `TRUE`.
- `TX_GLD_CAP_CONTROL`: capacitor control mode used for `CapBank0`, `CapBank1`, and `CapBank2` in the generated runtime GLM. Launch-script default: `MANUAL`, which keeps the initialized capacitor states fixed during the co-simulation. Set to `VARVOLT` to preserve the original delayed capacitor switching behavior.
- `TX_GLD_HVMV_REACTANCE`: HVMV transformer reactance used only in the generated runtime GLM. Launch-script default: `0.297`, calibrated so GridLAB-D's generated runtime transformer reproduces the OpenDSS source-to-`regxfmr_hvmv_sub_lsb` voltage drop as closely as the GridLAB-D FBS solve would support.
- `TX_GLD_HVMV_RESISTANCE`: HVMV transformer resistance used only in the generated runtime GLM. Launch-script default: `0.0268`, calibrated with `TX_GLD_HVMV_REACTANCE` for the OpenDSS source-to-`regxfmr_hvmv_sub_lsb` voltage drop.

Outputs:

- `aggregated_cosim_118/build/tx_agg_bus2.csv`: time series of feeder power and transmission bus 2 voltage. It also includes `solve_ran`, `power_delta_pu`, `last_solve_time_s`, and the last solved feeder power so you can see when the GridPACK solution was recomputed versus reused.
- `aggregated_cosim_118/build/tx_bus_voltages_agg.csv`: final solved voltage for every transmission bus.
- `aggregated_cosim_118/build/tx_agg_bus2_timeseries.png`: feeder P/Q, transmission bus 2 voltage, and, when `sub_voltage.csv` is provided, distribution low-side voltage over time.
- `aggregated_cosim_118/build/tx_bus_voltages_agg.png`: final transmission voltage profile across all buses.
- `aggregated_cosim_118/build/dist_voltage_summary.csv`: parsed distribution low-side voltage time series at `regxfmr_hvmv_sub_lsb`, including `t_granted`, `dist_bus`, `vavg_pu`, `va_pu`, `vb_pu`, and `vc_pu`.
- `aggregated_cosim_118/build/dist_bus_voltage_vs_time.png`: single-line distribution substation voltage plot for the tracked GridLAB-D bus.
- `aggregated_cosim_118/build/sub_voltage.csv`: raw GridLAB-D recorder output for the same distribution bus.

Plotting:

- `python3 aggregated_cosim_118/plot_tx_agg.py`
- `python3 aggregated_cosim_118/plot_tx_agg.py --dist_voltage_csv sub_voltage.csv`
- To cleanly replot an older completed run that still includes the first coupled handoff transient, add `--post_coupling_settle_s 600`.
- `python3 aggregated_cosim_118/plot_compare_tx_runs.py --csv-b path/to/reference.csv --label-a GridPACK-GridLAB-D --label-b ANDES-OpenDSS`
- `python3 aggregated_cosim_118/plot_compare_tx_runs.py --csv-a aggregated_cosim_118/build/tx_agg_bus2.csv --label-a GridPACK-GridLAB-D --hold-final-a --csv-b /home/teng/benchmark_118_10_8500_Andes_OpenDSS/parsed_transmission.csv --label-b ANDES-OpenDSS --state-col-b state --state-value-b NEXT_STEP --time-unit-out hours --out aggregated_cosim_118/plots/gridpack_vs_andes.png`
- `python3 aggregated_cosim_118/plot_compare_dist_voltage.py --csv-a aggregated_cosim_118/plots/dist_voltage_summary.csv --csv-b /home/teng/benchmark_118_10_8500_Andes_OpenDSS/feeder_1_distribution_voltage.csv --out aggregated_cosim_118/plots/gridpack_vs_andes_dist_voltage.png`
- Manual plotting writes PNGs to `aggregated_cosim_118/plots/` by default.
- `aggregated_cosim_118/run_in_docker.sh` runs the co-simulation, reads `TX_OUTPUT_DIR/sub_voltage.csv`, and writes the PNGs and the parsed distribution summary CSV into `TX_OUTPUT_DIR`.
- `aggregated_cosim_118/run_in_docker.sh` writes `TX_OUTPUT_DIR/IEEE_8500node_runtime.glm`, `TX_OUTPUT_DIR/IEEE_8500node_runtime.json`, and `TX_OUTPUT_DIR/118_runtime.xml` and uses those generated files for the run.
- The normal startup sequence is pre-start fixed-point initialization, then HELICS execution at reported `t=0` using the converged source seed. This avoids hiding a transient in the plot and instead starts the reported co-simulation from the initialized operating point.
- The generated runtime GLM defaults the three VAR/VOLT capacitor banks to manual control so delayed capacitor switching does not invalidate the pre-start fixed point after HELICS begins. The original `IEEE_8500node.glm` is not modified.
- The generated runtime GLM also rewrites `trans_config_1` to use an OpenDSS-calibrated HVMV substation impedance. This emulates OpenDSS `Transformer.HVMV_Sub` plus its separate `SourceBus -> HVMV_Sub_HSB` reactor without changing the original `IEEE_8500node.glm`.
- The GridLAB-D recorder in `IEEE_8500node.glm` is already attached to `regxfmr_HVMV_Sub_LSB`, which is the same feeder-head low-side bus that ANDES/OpenDSS tracks as `regxfmr_hvmv_sub_lsb`.
