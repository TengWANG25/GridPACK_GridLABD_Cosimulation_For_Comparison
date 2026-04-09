#include <algorithm>
#include <cmath>
#include <complex>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <string>

#include <helics/application_api/ValueFederate.hpp>

#include "agg_pf_app.hpp"
#include "gridpack/include/gridpack.hpp"

namespace {

constexpr double kVoltageBaseLN = 79600.0;
constexpr double kSystemBaseMVA = 100.0;
constexpr double kDegPerRad = 180.0 / 3.14159265358979323846;

struct RuntimeConfig {
  double period = 1.0;
  double total_interval = 60.0;
  double startup_warmup = 0.0;
  double coupled_settle = 0.0;
  double dist_power_scale = 10.0;
  double tx_p_gain = 1.0;
  double tx_q_gain = 1.0;
  double coupling_voltage_relax = 1.0;
  double solve_power_tolerance = 1.0e-6;
  double force_solve_interval = 0.0;
  double progress_interval = 900.0;
  std::complex<double> initial_voltage{1.0, 0.0};
  double per_phase_max_pu = 10.0;
  int target_bus = 2;
  aggregated_cosim::LoadMode load_mode = aggregated_cosim::LoadMode::Replace;
  std::string output_dir = ".";
};

struct HeldState {
  double granted_time = 0.0;
  double last_solve_time = 0.0;
  double power_delta_pu = 0.0;
  bool solved_this_step = true;
  std::complex<double> total_power{0.0, 0.0};
  std::complex<double> last_solved_power{0.0, 0.0};
  std::complex<double> published_voltage{1.0, 0.0};
  aggregated_cosim::SolveResult solve;
};

double readPositiveDoubleEnv(const char *name, double default_value)
{
  if (const char *value = std::getenv(name)) {
    char *end = nullptr;
    const double parsed = std::strtod(value, &end);
    if (end != value && std::isfinite(parsed) && parsed > 0.0) {
      return parsed;
    }
    std::cerr << "[WARN] Invalid " << name << "='" << value
              << "'. Using " << default_value << "\n";
  }
  return default_value;
}

double readNonNegativeDoubleEnv(const char *name, double default_value)
{
  if (const char *value = std::getenv(name)) {
    char *end = nullptr;
    const double parsed = std::strtod(value, &end);
    if (end != value && std::isfinite(parsed) && parsed >= 0.0) {
      return parsed;
    }
    std::cerr << "[WARN] Invalid " << name << "='" << value
              << "'. Using " << default_value << "\n";
  }
  return default_value;
}

int readPositiveIntEnv(const char *name, int default_value)
{
  if (const char *value = std::getenv(name)) {
    char *end = nullptr;
    const long parsed = std::strtol(value, &end, 10);
    if (end != value && parsed > 0) {
      return static_cast<int>(parsed);
    }
    std::cerr << "[WARN] Invalid " << name << "='" << value
              << "'. Using " << default_value << "\n";
  }
  return default_value;
}

double readGainEnv(const char *name,
                   double default_value,
                   const char *fallback_name = nullptr)
{
  if (const char *value = std::getenv(name)) {
    return readPositiveDoubleEnv(name, default_value);
  }
  if (fallback_name && std::getenv(fallback_name)) {
    return readPositiveDoubleEnv(fallback_name, default_value);
  }
  return default_value;
}

double readUnitIntervalEnv(const char *name, double default_value)
{
  if (const char *value = std::getenv(name)) {
    char *end = nullptr;
    const double parsed = std::strtod(value, &end);
    if (end != value && std::isfinite(parsed) && parsed > 0.0 && parsed <= 1.0) {
      return parsed;
    }
    std::cerr << "[WARN] Invalid " << name << "='" << value
              << "'. Expected a value in (0, 1]. Using " << default_value << "\n";
  }
  return default_value;
}

double readFiniteDoubleEnv(const char *name, double default_value)
{
  if (const char *value = std::getenv(name)) {
    char *end = nullptr;
    const double parsed = std::strtod(value, &end);
    if (end != value && std::isfinite(parsed)) {
      return parsed;
    }
    std::cerr << "[WARN] Invalid " << name << "='" << value
              << "'. Using " << default_value << "\n";
  }
  return default_value;
}

aggregated_cosim::LoadMode readLoadMode()
{
  if (const char *value = std::getenv("TX_LOAD_MODE")) {
    const std::string mode(value);
    if (mode == "replace") return aggregated_cosim::LoadMode::Replace;
    if (mode == "add") return aggregated_cosim::LoadMode::Add;
    std::cerr << "[WARN] Invalid TX_LOAD_MODE='" << value
              << "'. Expected 'replace' or 'add'. Using 'replace'\n";
  }
  return aggregated_cosim::LoadMode::Replace;
}

std::complex<double> clampPower(std::complex<double> s, double max_pu)
{
  const double mag = std::abs(s);
  if (mag > max_pu && max_pu > 0.0) {
    return s * (max_pu / mag);
  }
  return s;
}

std::string buildOutputPath(const std::string &output_dir, const std::string &filename)
{
  if (output_dir.empty() || output_dir == ".") {
    return filename;
  }
  return output_dir + "/" + filename;
}

std::complex<double> readScaledPower(helics::Input &input,
                                     const RuntimeConfig &config)
{
  const auto raw_power = input.getValue<std::complex<double>>();
  return clampPower((raw_power / 1e8) * config.dist_power_scale,
                    config.per_phase_max_pu);
}

std::complex<double> readTotalPower(helics::Input &sa_input,
                                    helics::Input &sb_input,
                                    helics::Input &sc_input,
                                    const RuntimeConfig &config)
{
  const auto total_power = readScaledPower(sa_input, config)
                           + readScaledPower(sb_input, config)
                           + readScaledPower(sc_input, config);
  return {total_power.real() * config.tx_p_gain,
          total_power.imag() * config.tx_q_gain};
}

void publishBalancedVoltages(helics::Publication &va,
                             helics::Publication &vb,
                             helics::Publication &vc,
                             const std::complex<double> &v_pos)
{
  const auto r120 = std::complex<double>(-0.5, -0.8660254037844386);
  va.publish(v_pos * kVoltageBaseLN);
  vb.publish((v_pos * r120) * kVoltageBaseLN);
  vc.publish((v_pos * r120 * r120) * kVoltageBaseLN);
}

void writeTimeSeriesHeader(std::ofstream &out)
{
  out << "time_s,"
      << "S_total_real_pu,S_total_imag_pu,"
      << "base_load_P_MW,base_load_Q_MVAr,"
      << "applied_load_P_MW,applied_load_Q_MVAr,"
      << "bus2_V_real_pu,bus2_V_imag_pu,bus2_V_mag_pu,bus2_V_ang_deg,"
      << "solve_ran,power_delta_pu,last_solve_time_s,"
      << "last_solved_S_real_pu,last_solved_S_imag_pu\n";
}

void writeTimeSeriesRow(std::ofstream &out,
                        double time_s,
                        const HeldState &state)
{
  out << time_s << ","
      << state.total_power.real() << "," << state.total_power.imag() << ","
      << state.solve.base_pl_mw << "," << state.solve.base_ql_mvar << ","
      << state.solve.applied_pl_mw << "," << state.solve.applied_ql_mvar << ","
      << state.solve.bus_voltage.real() << "," << state.solve.bus_voltage.imag() << ","
      << std::abs(state.solve.bus_voltage) << ","
      << std::arg(state.solve.bus_voltage) * kDegPerRad << ","
      << (state.solved_this_step ? 1 : 0) << ","
      << state.power_delta_pu << ","
      << state.last_solve_time << ","
      << state.last_solved_power.real() << ","
      << state.last_solved_power.imag() << "\n";
}

void updateAppliedLoadFromPower(aggregated_cosim::SolveResult &solve,
                                const std::complex<double> &total_power,
                                aggregated_cosim::LoadMode load_mode)
{
  solve.applied_pl_mw = total_power.real() * kSystemBaseMVA;
  solve.applied_ql_mvar = total_power.imag() * kSystemBaseMVA;
  if (load_mode == aggregated_cosim::LoadMode::Add) {
    solve.applied_pl_mw += solve.base_pl_mw;
    solve.applied_ql_mvar += solve.base_ql_mvar;
  }
}

HeldState solveCurrentState(helics::Input &sa_input,
                            helics::Input &sb_input,
                            helics::Input &sc_input,
                            aggregated_cosim::AggregatedPFApp &app,
                            const RuntimeConfig &config,
                            const char *xml_file,
                            const std::string &bus_voltage_file)
{
  HeldState state;
  state.total_power = readTotalPower(sa_input, sb_input, sc_input, config);
  state.solve = app.execute(
      xml_file,
      state.total_power,
      {config.target_bus, config.load_mode, bus_voltage_file});
  return state;
}

HeldState iterateCoupledState(helics::ValueFederate &federate,
                              helics::Input &sa_input,
                              helics::Input &sb_input,
                              helics::Input &sc_input,
                              helics::Publication &va_pub,
                              helics::Publication &vb_pub,
                              helics::Publication &vc_pub,
                              aggregated_cosim::AggregatedPFApp &app,
                              const RuntimeConfig &config,
                              const char *xml_file,
                              const std::string &bus_voltage_file,
                              double target_time,
                              const HeldState &seed_state,
                              const char *phase_label)
{
  HeldState state = seed_state;
  std::complex<double> previous_published_v = seed_state.published_voltage;
  (void)phase_label;

  const double granted_time = federate.requestTime(target_time);
  const auto measured_power = readTotalPower(sa_input, sb_input, sc_input, config);
  const double power_delta = std::abs(measured_power - seed_state.last_solved_power);
  const bool force_solve =
      config.force_solve_interval > 0.0
      && granted_time - seed_state.last_solve_time >= config.force_solve_interval - 1e-9;
  const bool should_solve = power_delta > config.solve_power_tolerance || force_solve;

  if (should_solve) {
    state.total_power = measured_power;
    state.solve = app.execute(
        xml_file,
        state.total_power,
        {config.target_bus, config.load_mode, bus_voltage_file});
    state.solved_this_step = true;
    state.last_solve_time = granted_time;
    state.last_solved_power = measured_power;
  } else {
    state.total_power = measured_power;
    state.solve = seed_state.solve;
    updateAppliedLoadFromPower(state.solve, state.total_power, config.load_mode);
    state.solved_this_step = false;
    state.last_solve_time = seed_state.last_solve_time;
    state.last_solved_power = seed_state.last_solved_power;
  }
  state.granted_time = granted_time;
  state.power_delta_pu = power_delta;
  if (!state.solve.ok) {
    return state;
  }

  state.published_voltage = state.solved_this_step
                                ? previous_published_v
                                      + config.coupling_voltage_relax
                                            * (state.solve.bus_voltage - previous_published_v)
                                : previous_published_v;
  publishBalancedVoltages(va_pub, vb_pub, vc_pub, state.published_voltage);
  return state;
}

HeldState settleInitialState(helics::ValueFederate &federate,
                             helics::Input &sa_input,
                             helics::Input &sb_input,
                             helics::Input &sc_input,
                             helics::Publication &va_pub,
                             helics::Publication &vb_pub,
                             helics::Publication &vc_pub,
                             aggregated_cosim::AggregatedPFApp &app,
                             const RuntimeConfig &config,
                             const char *xml_file,
                             const std::string &bus_voltage_file)
{
  federate.enterInitializingMode();
  publishBalancedVoltages(va_pub, vb_pub, vc_pub, config.initial_voltage);
  federate.enterExecutingMode();

  HeldState state = solveCurrentState(
      sa_input, sb_input, sc_input, app, config, xml_file, bus_voltage_file);
  state.granted_time = 0.0;
  state.last_solve_time = 0.0;
  state.power_delta_pu = 0.0;
  state.solved_this_step = true;
  state.last_solved_power = state.total_power;
  state.published_voltage =
      config.initial_voltage
      + config.coupling_voltage_relax * (state.solve.bus_voltage - config.initial_voltage);
  if (!state.solve.ok) {
    return state;
  }
  publishBalancedVoltages(va_pub, vb_pub, vc_pub, state.published_voltage);

  std::cout << "Aggregated GridPACK federate entered execution mode with "
            << "seeded time-zero state: S_total_pu=" << state.total_power
            << " initial_V_pu=" << config.initial_voltage
            << " V_bus_pu=" << state.solve.bus_voltage
            << " published_V_pu=" << state.published_voltage
            << " |V|=" << std::abs(state.solve.bus_voltage) << "\n";

  return state;
}

int runSolveOnce(int argc, char **argv, const RuntimeConfig &config)
{
  const double s_real = readFiniteDoubleEnv("TX_SOLVE_S_REAL", 0.0);
  const double s_imag = readFiniteDoubleEnv("TX_SOLVE_S_IMAG", 0.0);
  const char *xml_file = (argc >= 3 && argv[2] != nullptr) ? argv[2] : "118.xml";
  const std::string bus_voltage_file =
      buildOutputPath(config.output_dir, "tx_bus_voltages_agg_preinit.csv");

  int gp_argc = 1;
  char *gp_argv[] = {argv[0], nullptr};
  char **gp_argv_ptr = gp_argv;
  gridpack::Environment env(gp_argc, gp_argv_ptr);
  gridpack::math::Initialize(&gp_argc, &gp_argv_ptr);
  aggregated_cosim::AggregatedPFApp app;
  const std::complex<double> total_power{s_real, s_imag};
  const auto solve = app.execute(
      xml_file,
      total_power,
      {config.target_bus, config.load_mode, bus_voltage_file});
  gridpack::math::Finalize();

  if (!solve.ok) {
    return 1;
  }

  std::cout << "SOLVE_ONCE_RESULT "
            << "S_real_pu=" << total_power.real() << " "
            << "S_imag_pu=" << total_power.imag() << " "
            << "bus_V_real_pu=" << solve.bus_voltage.real() << " "
            << "bus_V_imag_pu=" << solve.bus_voltage.imag() << " "
            << "bus_V_mag_pu=" << std::abs(solve.bus_voltage) << " "
            << "bus_V_ang_deg=" << std::arg(solve.bus_voltage) * kDegPerRad << "\n";
  return 0;
}

}  // namespace

int main(int argc, char **argv)
{
  RuntimeConfig config;
  config.period = readPositiveDoubleEnv("TX_PERIOD", 1.0);
  config.total_interval = readPositiveDoubleEnv("TX_TOTAL_INTERVAL", 60.0);
  config.startup_warmup = readNonNegativeDoubleEnv("TX_STARTUP_WARMUP", 0.0);
  config.coupled_settle = readNonNegativeDoubleEnv("TX_COUPLED_SETTLE", 0.0);
  config.dist_power_scale = readPositiveDoubleEnv("DIST_POWER_SCALE", 10.0);
  config.tx_p_gain = readGainEnv("TX_P_GAIN", 1.0, "TX_POWER_GAIN");
  config.tx_q_gain = readGainEnv("TX_Q_GAIN", 1.0, "TX_POWER_GAIN");
  config.coupling_voltage_relax = readUnitIntervalEnv("TX_COUPLING_V_RELAX", 1.0);
  config.solve_power_tolerance =
      readNonNegativeDoubleEnv("TX_SOLVE_POWER_TOL", config.solve_power_tolerance);
  config.force_solve_interval =
      readNonNegativeDoubleEnv("TX_FORCE_SOLVE_INTERVAL", config.force_solve_interval);
  config.progress_interval =
      readNonNegativeDoubleEnv("TX_PROGRESS_INTERVAL", config.progress_interval);
  config.initial_voltage = {
      readFiniteDoubleEnv("TX_INITIAL_V_REAL", 1.0),
      readFiniteDoubleEnv("TX_INITIAL_V_IMAG", 0.0)};
  config.per_phase_max_pu = std::max(1.0, config.dist_power_scale);
  config.target_bus = readPositiveIntEnv("TX_TARGET_BUS", 2);
  config.load_mode = readLoadMode();
  config.output_dir = std::getenv("TX_OUTPUT_DIR") ? std::getenv("TX_OUTPUT_DIR") : ".";

  if (argc >= 2 && std::string(argv[1]) == "--solve-once") {
    return runSolveOnce(argc, argv, config);
  }

  helics::FederateInfo fi;
  fi.coreType = helics::CoreType::ZMQ;
  fi.coreInitString = "--federates=1";
  fi.setProperty(HELICS_PROPERTY_INT_LOG_LEVEL, HELICS_LOG_LEVEL_WARNING);

  fi.setProperty(HELICS_PROPERTY_TIME_PERIOD, config.period);
  fi.setFlagOption(HELICS_FLAG_UNINTERRUPTIBLE, false);
  fi.setFlagOption(HELICS_FLAG_TERMINATE_ON_ERROR, true);
  fi.setFlagOption(HELICS_FLAG_WAIT_FOR_CURRENT_TIME_UPDATE, true);

  helics::ValueFederate gpk_118("gridpack", fi);
  std::cout << "HELICS GridPACK aggregated federate created successfully.\n";

  auto Va_id = gpk_118.registerPublication("Va", "complex", "V");
  auto Vb_id = gpk_118.registerPublication("Vb", "complex", "V");
  auto Vc_id = gpk_118.registerPublication("Vc", "complex", "V");

  auto Sa_id = gpk_118.registerSubscription("gld_hlc_conn/Sa", "VA");
  auto Sb_id = gpk_118.registerSubscription("gld_hlc_conn/Sb", "VA");
  auto Sc_id = gpk_118.registerSubscription("gld_hlc_conn/Sc", "VA");

  std::ofstream series_file(buildOutputPath(config.output_dir, "tx_agg_bus2.csv"));
  writeTimeSeriesHeader(series_file);

  gridpack::Environment env(argc, argv);
  gridpack::math::Initialize(&argc, &argv);
  aggregated_cosim::AggregatedPFApp app;

  const char *xml_file = (argc >= 2 && argv[1] != nullptr) ? argv[1] : "118.xml";
  const std::string bus_voltage_file =
      buildOutputPath(config.output_dir, "tx_bus_voltages_agg.csv");
  std::cout << "[Config] DIST_POWER_SCALE=" << config.dist_power_scale
            << " TX_STARTUP_WARMUP=" << config.startup_warmup
            << " TX_COUPLED_SETTLE=" << config.coupled_settle
            << " TX_P_GAIN=" << config.tx_p_gain
            << " TX_Q_GAIN=" << config.tx_q_gain
            << " TX_COUPLING_V_RELAX=" << config.coupling_voltage_relax
            << " TX_SOLVE_POWER_TOL=" << config.solve_power_tolerance
            << " TX_FORCE_SOLVE_INTERVAL=" << config.force_solve_interval
            << " TX_PROGRESS_INTERVAL=" << config.progress_interval
            << " TX_INITIAL_V=" << config.initial_voltage
            << " TX_LOAD_MODE="
            << (config.load_mode == aggregated_cosim::LoadMode::Add ? "add" : "replace")
            << " TX_TARGET_BUS=" << config.target_bus << "\n";

  HeldState held = settleInitialState(
      gpk_118,
      Sa_id,
      Sb_id,
      Sc_id,
      Va_id,
      Vb_id,
      Vc_id,
      app,
      config,
      xml_file,
      bus_voltage_file);
  if (!held.solve.ok) {
    gridpack::math::Finalize();
    gpk_118.finalize();
    return 1;
  }
  long long solve_count = held.solved_this_step ? 1 : 0;
  long long reuse_count = held.solved_this_step ? 0 : 1;
  double last_progress_log = held.granted_time;

  if (config.coupled_settle > 0.0) {
    const double coupled_settle_stop = held.granted_time + config.coupled_settle;
    std::cout << "[Init] holding reported outputs for "
              << config.coupled_settle
              << " s while the coupled handoff settles.\n";
    while (held.granted_time + config.period <= coupled_settle_stop + 1e-9) {
      held = iterateCoupledState(
          gpk_118,
          Sa_id,
          Sb_id,
          Sc_id,
          Va_id,
          Vb_id,
          Vc_id,
          app,
          config,
          xml_file,
          bus_voltage_file,
          held.granted_time + config.period,
          held,
          "Coupled-settle");
      if (!held.solve.ok) {
        series_file.close();
        gridpack::math::Finalize();
        gpk_118.finalize();
        return 1;
      }
      if (held.solved_this_step) {
        ++solve_count;
      } else {
        ++reuse_count;
      }
    }
    std::cout << "[Init] coupled handoff settled through t=" << held.granted_time
              << " S_total_pu=" << held.total_power
              << " V_bus_pu=" << held.solve.bus_voltage
              << " |V|=" << std::abs(held.solve.bus_voltage) << "\n";
  }

  const double report_start_time = held.granted_time;
  const double simulation_stop = report_start_time + config.total_interval;

  const auto writeReportedRow = [&](const HeldState &state) {
    if (state.granted_time + 1e-9 < report_start_time) {
      return;
    }
    writeTimeSeriesRow(
        series_file,
        std::max(0.0, state.granted_time - report_start_time),
        state);
  };

  if (config.startup_warmup <= 0.0) {
    writeTimeSeriesRow(series_file, 0.0, held);
    if (held.granted_time > 0.0) {
      writeTimeSeriesRow(series_file, held.granted_time, held);
    }
  } else {
    writeReportedRow(held);
  }

  std::cout << "[Init] t=" << held.granted_time
            << " S_total_pu=" << held.total_power
            << " V_bus_pu=" << held.solve.bus_voltage
            << " |V|=" << std::abs(held.solve.bus_voltage) << "\n";

  while (held.granted_time + config.period <= simulation_stop) {
    held = iterateCoupledState(
        gpk_118,
        Sa_id,
        Sb_id,
        Sc_id,
        Va_id,
        Vb_id,
        Vc_id,
        app,
        config,
        xml_file,
        bus_voltage_file,
        held.granted_time + config.period,
        held,
        "Time-step");
    if (!held.solve.ok) {
      series_file.close();
      gridpack::math::Finalize();
      gpk_118.finalize();
      return 1;
    }

    if (held.solved_this_step) {
      ++solve_count;
    } else {
      ++reuse_count;
    }

    writeReportedRow(held);

    const bool progress_due =
        config.progress_interval > 0.0
        && held.granted_time - last_progress_log >= config.progress_interval - 1e-9;
    if (held.solved_this_step || progress_due) {
      std::cout << "[Time " << held.granted_time << "] "
                << (held.solved_this_step ? "solved" : "reused")
                << " S_total_pu=" << held.total_power
                << " dS_pu=" << held.power_delta_pu
                << " V_bus=" << held.solve.bus_voltage
                << " |V|=" << std::abs(held.solve.bus_voltage)
                << " solves=" << solve_count
                << " reuses=" << reuse_count << "\n";
      last_progress_log = held.granted_time;
    }
  }

  series_file.close();
  gridpack::math::Finalize();
  gpk_118.finalize();
  std::cout << "Aggregated GridPACK federate finalized at t=" << held.granted_time
            << " (reported horizon=" << config.total_interval
            << " s, startup warmup=" << config.startup_warmup
            << " s, GridPACK solves=" << solve_count
            << ", solve reuses=" << reuse_count << ")\n";
  return 0;
}
