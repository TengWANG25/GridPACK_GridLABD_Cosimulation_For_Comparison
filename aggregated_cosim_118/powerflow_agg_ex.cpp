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
constexpr double kDegPerRad = 180.0 / 3.14159265358979323846;
constexpr int kStartupMaxIters = 25;
constexpr double kStartupVTol = 1e-6;
constexpr double kStartupSTol = 1e-6;

struct RuntimeConfig {
  double period = 1.0;
  double total_interval = 60.0;
  double dist_power_scale = 10.0;
  double tx_p_gain = 1.0;
  double tx_q_gain = 1.0;
  double per_phase_max_pu = 10.0;
  int target_bus = 2;
  aggregated_cosim::LoadMode load_mode = aggregated_cosim::LoadMode::Replace;
  std::string output_dir = ".";
};

struct HeldState {
  double granted_time = 0.0;
  std::complex<double> total_power{0.0, 0.0};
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
      << "bus2_V_real_pu,bus2_V_imag_pu,bus2_V_mag_pu,bus2_V_ang_deg\n";
}

void writeTimeSeriesRow(std::ofstream &out,
                        double time_s,
                        const std::complex<double> &total_power,
                        const aggregated_cosim::SolveResult &solve)
{
  out << time_s << ","
      << total_power.real() << "," << total_power.imag() << ","
      << solve.base_pl_mw << "," << solve.base_ql_mvar << ","
      << solve.applied_pl_mw << "," << solve.applied_ql_mvar << ","
      << solve.bus_voltage.real() << "," << solve.bus_voltage.imag() << ","
      << std::abs(solve.bus_voltage) << ","
      << std::arg(solve.bus_voltage) * kDegPerRad << "\n";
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
  HeldState state;
  std::complex<double> previous_v(1.0, 0.0);
  std::complex<double> previous_s(0.0, 0.0);
  helics::IterationRequest request = helics::IterationRequest::FORCE_ITERATION;
  helics::IterationResult iter_state = helics::IterationResult::ITERATING;
  int startup_iters = 0;

  while (iter_state == helics::IterationResult::ITERATING &&
         startup_iters < kStartupMaxIters) {
    auto iter_res = federate.requestTimeIterative(0.0, request);
    iter_state = iter_res.state;
    state.granted_time = iter_res.grantedTime;
    state.total_power = readTotalPower(sa_input, sb_input, sc_input, config);
    state.solve = app.execute(
        xml_file,
        state.total_power,
        {config.target_bus, config.load_mode, bus_voltage_file});
    if (!state.solve.ok) {
      return state;
    }

    publishBalancedVoltages(va_pub, vb_pub, vc_pub, state.solve.bus_voltage);

    const double d_v = std::abs(state.solve.bus_voltage - previous_v);
    const double d_s = std::abs(state.total_power - previous_s);
    request = (d_v < kStartupVTol && d_s < kStartupSTol)
                  ? helics::IterationRequest::NO_ITERATIONS
                  : helics::IterationRequest::FORCE_ITERATION;
    previous_v = state.solve.bus_voltage;
    previous_s = state.total_power;
    ++startup_iters;
  }

  if (iter_state == helics::IterationResult::ITERATING) {
    std::cerr << "[WARN] Startup iterative convergence hit max iterations ("
              << kStartupMaxIters << "). Forcing initialization exit.\n";
    auto iter_res =
        federate.requestTimeIterative(0.0, helics::IterationRequest::NO_ITERATIONS);
    state.granted_time = iter_res.grantedTime;
  }

  return state;
}

}  // namespace

int main(int argc, char **argv)
{
  helics::FederateInfo fi;
  fi.coreType = helics::CoreType::ZMQ;
  fi.coreInitString = "--federates=1";
  fi.setProperty(HELICS_PROPERTY_INT_LOG_LEVEL, HELICS_LOG_LEVEL_DEBUG);

  RuntimeConfig config;
  config.period = readPositiveDoubleEnv("TX_PERIOD", 1.0);
  config.total_interval = readPositiveDoubleEnv("TX_TOTAL_INTERVAL", 60.0);
  config.dist_power_scale = readPositiveDoubleEnv("DIST_POWER_SCALE", 10.0);
  config.tx_p_gain = readGainEnv("TX_P_GAIN", 1.0, "TX_POWER_GAIN");
  config.tx_q_gain = readGainEnv("TX_Q_GAIN", 1.0, "TX_POWER_GAIN");
  config.per_phase_max_pu = std::max(1.0, config.dist_power_scale);
  config.target_bus = readPositiveIntEnv("TX_TARGET_BUS", 2);
  config.load_mode = readLoadMode();
  config.output_dir = std::getenv("TX_OUTPUT_DIR") ? std::getenv("TX_OUTPUT_DIR") : ".";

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
            << " TX_P_GAIN=" << config.tx_p_gain
            << " TX_Q_GAIN=" << config.tx_q_gain
            << " TX_LOAD_MODE="
            << (config.load_mode == aggregated_cosim::LoadMode::Add ? "add" : "replace")
            << " TX_TARGET_BUS=" << config.target_bus << "\n";

  gpk_118.enterInitializingMode();
  publishBalancedVoltages(Va_id, Vb_id, Vc_id, {1.0, 0.0});
  gpk_118.enterExecutingMode();
  std::cout << "Aggregated GridPACK federate entered execution mode.\n";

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

  writeTimeSeriesRow(series_file, 0.0, held.total_power, held.solve);
  if (held.granted_time > 0.0) {
    writeTimeSeriesRow(series_file, held.granted_time, held.total_power, held.solve);
  }

  std::cout << "[Init] t=" << held.granted_time
            << " S_total_pu=" << held.total_power
            << " V_bus_pu=" << held.solve.bus_voltage
            << " |V|=" << std::abs(held.solve.bus_voltage) << "\n";

  while (held.granted_time + config.period <= config.total_interval) {
    held.granted_time = gpk_118.requestTime(held.granted_time + config.period);

    publishBalancedVoltages(Va_id, Vb_id, Vc_id, held.solve.bus_voltage);
    writeTimeSeriesRow(series_file, held.granted_time, held.total_power, held.solve);

    std::cout << "[Time " << held.granted_time << "] "
              << "S_total_pu=" << held.total_power
              << " V_bus=" << held.solve.bus_voltage
              << " |V|=" << std::abs(held.solve.bus_voltage) << "\n";
  }

  series_file.close();
  gridpack::math::Finalize();
  gpk_118.finalize();
  std::cout << "Aggregated GridPACK federate finalized at t=" << held.granted_time << "\n";
  return 0;
}
