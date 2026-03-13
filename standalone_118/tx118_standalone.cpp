#include <complex>
#include <fstream>
#include <iostream>
#include <string>

#include "gridpack/include/gridpack.hpp"
#include "pf_factory.hpp"

namespace {

enum Parser { PTI23, PTI33 };

}  // namespace

int main(int argc, char **argv)
{
  gridpack::Environment env(argc, argv);
  gridpack::math::Initialize(&argc, &argv);

  const char *xml_file = (argc >= 2 && argv[1] != nullptr)
      ? argv[1]
      : "118_standalone.xml";
  const char *label = (argc >= 3 && argv[2] != nullptr)
      ? argv[2]
      : "tx118";
  std::string output_file = std::string("bus_voltages_") + label + ".csv";

  int exit_code = 0;
  {
    gridpack::parallel::Communicator world;
    boost::shared_ptr<gridpack::powerflow::PFNetwork> network(
        new gridpack::powerflow::PFNetwork(world));

    gridpack::utility::Configuration *config =
        gridpack::utility::Configuration::configuration();
    config->enableLogging(&std::cout);
    if (!config->open(xml_file, world)) {
      if (world.rank() == 0) {
        std::cerr << "Failed to open configuration file: " << xml_file << "\n";
      }
      exit_code = 1;
    } else {
      gridpack::utility::Configuration::CursorPtr cursor =
          config->getCursor("Configuration.Powerflow");
      if (!cursor) {
        if (world.rank() == 0) {
          std::cerr << "Missing Configuration.Powerflow block in " << xml_file << "\n";
        }
        exit_code = 1;
      } else {
        std::string network_file;
        int filetype = PTI23;
        if (!cursor->get("networkConfiguration", &network_file)) {
          if (cursor->get("networkConfiguration_v33", &network_file)) {
            filetype = PTI33;
          } else {
            if (world.rank() == 0) {
              std::cerr << "No network configuration file specified.\n";
            }
            exit_code = 1;
          }
        }

        if (exit_code == 0) {
          double tolerance = cursor->get("tolerance", 1.0e-6);
          int max_iteration = cursor->get("maxIteration", 50);
          double phase_shift_sign = cursor->get("phaseShiftSign", 1.0);

          if (world.rank() == 0) {
            std::cout << "Network filename: (" << network_file << ")\n";
          }

          if (filetype == PTI23) {
            if (world.rank() == 0) {
              std::cout << "Using V23 parser\n";
            }
            gridpack::parser::PTI23_parser<gridpack::powerflow::PFNetwork> parser(network);
            parser.parse(network_file.c_str());
            if (phase_shift_sign == -1.0) parser.changePhaseShiftSign();
          } else {
            if (world.rank() == 0) {
              std::cout << "Using V33 parser\n";
            }
            gridpack::parser::PTI33_parser<gridpack::powerflow::PFNetwork> parser(network);
            parser.parse(network_file.c_str());
            if (phase_shift_sign == -1.0) parser.changePhaseShiftSign();
          }

          network->partition();

          gridpack::powerflow::PFFactory factory(network);
          factory.load();
          factory.setComponents();
          factory.setExchange();
          network->initBusUpdate();
          factory.setYBus();
          factory.setSBus();

          factory.setMode(gridpack::powerflow::RHS);
          gridpack::mapper::BusVectorMap<gridpack::powerflow::PFNetwork> v_map(network);
          boost::shared_ptr<gridpack::math::Vector> pq = v_map.mapToVector();

          factory.setMode(gridpack::powerflow::Jacobian);
          gridpack::mapper::FullMatrixMap<gridpack::powerflow::PFNetwork> j_map(network);
          boost::shared_ptr<gridpack::math::Matrix> jacobian = j_map.mapToMatrix();

          boost::shared_ptr<gridpack::math::Vector> delta_x(pq->clone());
          gridpack::math::LinearSolver solver(*jacobian);
          solver.configure(cursor);

          int iter = 0;
          delta_x->zero();
          solver.solve(*pq, *delta_x);
          gridpack::ComplexType tol = pq->normInfinity();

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

          if (world.size() != 1 && world.rank() == 0) {
            std::cout << "[WARN] This standalone case writes a complete CSV only with -np 1.\n";
          }

          if (world.rank() == 0) {
            std::ofstream out(output_file);
            out << "Original Bus Number,Voltage Magnitude (pu),Voltage Angle (deg)\n";
            for (int i = 0; i < network->numBuses(); ++i) {
              out << network->getOriginalBusIndex(i) << ","
                  << network->getBus(i)->getVoltage() << ","
                  << network->getBus(i)->getPhase() << "\n";
            }
            out.close();

            std::cout << "Bus voltages written to " << output_file << "\n";
            std::cout << "Iterations: " << iter
                      << " final residual: " << std::real(tol) << "\n";
          }
        }
      }
    }
  }

  gridpack::math::Finalize();
  return exit_code;
}
