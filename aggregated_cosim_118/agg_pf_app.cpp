#include "agg_pf_app.hpp"

#include <complex>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <petscsys.h>
#include <string>

#include "gridpack/include/gridpack.hpp"
#include "pf_factory.hpp"

namespace {

enum Parser { PTI23, PTI33 };

constexpr double kSystemBaseMVA = 100.0;
constexpr double kDegPerRad = 180.0 / 3.14159265358979323846;

bool readBoolEnv(const char *name, bool default_value)
{
  if (const char *value = std::getenv(name)) {
    const std::string flag(value);
    if (flag == "1" || flag == "true" || flag == "TRUE" || flag == "on" || flag == "ON") {
      return true;
    }
    if (flag == "0" || flag == "false" || flag == "FALSE" || flag == "off" || flag == "OFF") {
      return false;
    }
    std::cerr << "[WARN] Invalid " << name << "='" << value
              << "'. Using " << (default_value ? "true" : "false") << "\n";
  }
  return default_value;
}

bool solverDebugEnabled()
{
  static const bool enabled = readBoolEnv("TX_SOLVER_DEBUG", false);
  return enabled;
}

int findBusIndex(const boost::shared_ptr<gridpack::powerflow::PFNetwork> &network,
                 int target_bus)
{
  for (int i = 0; i < network->numBuses(); ++i) {
    if (network->getOriginalBusIndex(i) == target_bus) {
      return i;
    }
  }
  return -1;
}

void writeBusVoltagesCsv(const boost::shared_ptr<gridpack::powerflow::PFNetwork> &network,
                         const std::string &filename)
{
  std::ofstream out(filename);
  out << "Original Bus Number,Voltage Magnitude (pu),Voltage Angle (deg)\n";
  for (int i = 0; i < network->numBuses(); ++i) {
    out << network->getOriginalBusIndex(i) << ","
        << network->getBus(i)->getVoltage() << ","
        << network->getBus(i)->getPhase() * kDegPerRad << "\n";
  }
}

}  // namespace

namespace aggregated_cosim {

SolveResult AggregatedPFApp::execute(const char *xml_file,
                                     const std::complex<double> &total_power_pu,
                                     const SolveOptions &options)
{
  SolveResult result;

  gridpack::parallel::Communicator world;
  boost::shared_ptr<gridpack::powerflow::PFNetwork> network(
      new gridpack::powerflow::PFNetwork(world));

  gridpack::utility::Configuration *config =
      gridpack::utility::Configuration::configuration();
  if (solverDebugEnabled()) {
    config->enableLogging(&std::cout);
  }
  if (!config->open(xml_file, world)) {
    std::cerr << "[ERR] Failed to open " << xml_file << "\n";
    return result;
  }

  auto cursor = config->getCursor("Configuration.Powerflow");
  if (!cursor) {
    std::cerr << "[ERR] Missing Configuration.Powerflow in " << xml_file << "\n";
    return result;
  }

  std::string network_file;
  int filetype = PTI23;
  if (!cursor->get("networkConfiguration", &network_file)) {
    if (cursor->get("networkConfiguration_v33", &network_file)) {
      filetype = PTI33;
    } else {
      std::cerr << "[ERR] No network configuration file specified in " << xml_file << "\n";
      return result;
    }
  }

  const double tolerance = cursor->get("tolerance", 1.0e-6);
  const int max_iteration = cursor->get("maxIteration", 50);
  const double phase_shift_sign = cursor->get("phaseShiftSign", 1.0);

  if (filetype == PTI23) {
    gridpack::parser::PTI23_parser<gridpack::powerflow::PFNetwork> parser(network);
    parser.parse(network_file.c_str());
    if (phase_shift_sign == -1.0) parser.changePhaseShiftSign();
  } else {
    gridpack::parser::PTI33_parser<gridpack::powerflow::PFNetwork> parser(network);
    parser.parse(network_file.c_str());
    if (phase_shift_sign == -1.0) parser.changePhaseShiftSign();
  }

  int target_index = findBusIndex(network, options.target_bus);
  if (target_index == -1) {
    std::cerr << "[ERR] Original bus number " << options.target_bus << " not found.\n";
    return result;
  }

  network->getBusData(target_index)->getValue(LOAD_PL, &result.base_pl_mw, 0);
  network->getBusData(target_index)->getValue(LOAD_QL, &result.base_ql_mvar, 0);

  result.applied_pl_mw = total_power_pu.real() * kSystemBaseMVA;
  result.applied_ql_mvar = total_power_pu.imag() * kSystemBaseMVA;
  if (options.load_mode == LoadMode::Add) {
    result.applied_pl_mw += result.base_pl_mw;
    result.applied_ql_mvar += result.base_ql_mvar;
  }

  network->getBusData(target_index)->setValue(LOAD_PL, result.applied_pl_mw, 0);
  network->getBusData(target_index)->setValue(LOAD_QL, result.applied_ql_mvar, 0);

  if (world.rank() == 0) {
    std::cout << "[AggPF] bus " << options.target_bus
              << " base_load=(" << result.base_pl_mw << "," << result.base_ql_mvar << ") MW/MVAr"
              << " request=(" << total_power_pu.real() * kSystemBaseMVA << ","
              << total_power_pu.imag() * kSystemBaseMVA << ") MW/MVAr"
              << " mode=" << (options.load_mode == LoadMode::Add ? "add" : "replace")
              << " applied=(" << result.applied_pl_mw << "," << result.applied_ql_mvar << ")\n";
  }

  network->partition();

  target_index = findBusIndex(network, options.target_bus);
  if (target_index == -1) {
    std::cerr << "[ERR] Post-partition bus " << options.target_bus << " not found locally.\n";
    return result;
  }

  gridpack::powerflow::PFFactory factory(network);
  factory.load();
  factory.setComponents();
  factory.setExchange();
  network->initBusUpdate();
  factory.setYBus();
  factory.setSBus();

  factory.setMode(gridpack::powerflow::RHS);
  gridpack::mapper::BusVectorMap<gridpack::powerflow::PFNetwork> v_map(network);
  auto pq = v_map.mapToVector();

  factory.setMode(gridpack::powerflow::Jacobian);
  gridpack::mapper::FullMatrixMap<gridpack::powerflow::PFNetwork> j_map(network);
  auto jacobian = j_map.mapToMatrix();

  auto delta_x = boost::shared_ptr<gridpack::math::Vector>(pq->clone());
  gridpack::math::LinearSolver solver(*jacobian);
  solver.configure(cursor);

  int iter = 0;
  delta_x->zero();
  solver.solve(*pq, *delta_x);
  auto tol = pq->normInfinity();

  while (std::real(tol) > tolerance && iter < max_iteration) {
    factory.setMode(gridpack::powerflow::RHS);
    v_map.mapToBus(delta_x);
    network->updateBuses();
    v_map.mapToVector(pq);

    factory.setMode(gridpack::powerflow::Jacobian);
    j_map.mapToMatrix(jacobian);

    delta_x->zero();
    solver.solve(*pq, *delta_x);
    tol = pq->normInfinity();
    ++iter;
  }

  factory.setMode(gridpack::powerflow::RHS);
  v_map.mapToBus(delta_x);
  network->updateBuses();

  result.bus_voltage = std::polar(network->getBus(target_index)->getVoltage(),
                                  network->getBus(target_index)->getPhase());
  result.ok = true;

  if (world.rank() == 0 && !options.bus_voltage_file.empty()) {
    writeBusVoltagesCsv(network, options.bus_voltage_file);
  }

  // solver.configure(cursor) can register PETSc viewers for deferred destruction each solve.
  // Clear that registry between co-simulation steps so long runs do not hit PETSc's 256-object cap.
  const PetscErrorCode destroy_err = PetscObjectRegisterDestroyAll();
  if (destroy_err != 0) {
    std::cerr << "[ERR] PETSc cleanup failed with code " << destroy_err << "\n";
    result.ok = false;
  }

  return result;
}

}  // namespace aggregated_cosim
