#include <iostream>
#include <vector>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <complex>
#include <cstdlib>
#include <helics/application_api/ValueFederate.hpp>

// GridPACK includes
#include "mpi.h"
#include <ga.h>
#include <macdecls.h>
#include "gridpack/include/gridpack.hpp"
#include "pf_app.hpp"

int main(int argc, char **argv) {
  // Create a FederateInfo object
  helics::FederateInfo fi;
  fi.coreType = helics::CoreType::ZMQ;
  fi.coreInitString = "--federates=1";
  fi.setProperty(HELICS_PROPERTY_INT_LOG_LEVEL, HELICS_LOG_LEVEL_DEBUG);
  double period = 1.0;
  fi.setProperty(HELICS_PROPERTY_TIME_PERIOD, period);
  fi.setFlagOption(HELICS_FLAG_UNINTERRUPTIBLE, false);
  fi.setFlagOption(HELICS_FLAG_TERMINATE_ON_ERROR, true);
  fi.setFlagOption(HELICS_FLAG_WAIT_FOR_CURRENT_TIME_UPDATE, true);

  helics::ValueFederate gpk_118("gridpack", fi);
  std::cout << "HELICS GridPACK Federate created successfully." << std::endl;

  // Publications
  auto Va_id = gpk_118.registerPublication("Va", "complex", "V");
  auto Vb_id = gpk_118.registerPublication("Vb", "complex", "V");
  auto Vc_id = gpk_118.registerPublication("Vc", "complex", "V");

  // Subscriptions
  auto Sa_id = gpk_118.registerSubscription("gld_hlc_conn/Sa", "VA");
  auto Sb_id = gpk_118.registerSubscription("gld_hlc_conn/Sb", "VA");
  auto Sc_id = gpk_118.registerSubscription("gld_hlc_conn/Sc", "VA");

  std::ofstream outFile("gpk_118.csv");

  // Prepare GridPACK Environment
  gridpack::Environment env(argc, argv);
  gridpack::math::Initialize(&argc, &argv);
  gridpack::powerflow::PFApp app_A, app_B, app_C;

  // Enter execution mode
  gpk_118.enterExecutingMode();
  std::cout << "GridPACK Federate has entered execution mode." << std::endl;

  double total_interval = 60.0;
  double grantedtime = 0.0;

  auto Sa = std::complex<double>(0.0, 0.0);
  auto Sb = std::complex<double>(0.0, 0.0);
  auto Sc = std::complex<double>(0.0, 0.0);

  auto Va = std::complex<double>(1.0, 0.0);
  auto Vb = std::complex<double>(-0.5, -0.866025);
  auto Vc = std::complex<double>(-0.5, 0.866025);
  const auto r120 = std::complex<double>(-0.5, -0.866025);

  // Initial voltage publish (LN magnitude = 79600V)
  Va_id.publish(Va * 79600.0);
  Vb_id.publish(Vb * 79600.0);
  Vc_id.publish(Vc * 79600.0);

  const char* xml_file = "118.xml";

  auto limitPower = [](std::complex<double> s, double max_mva) {
    return (std::abs(s) > max_mva) ? s * (max_mva / std::abs(s)) : s;
  };

  // Scale distribution-side power before passing it to GridPACK.
  double dist_power_scale = 10.0;
  if (const char* scale_env = std::getenv("DIST_POWER_SCALE")) {
    char* end = nullptr;
    double parsed = std::strtod(scale_env, &end);
    if (end != scale_env && std::isfinite(parsed) && parsed > 0.0) {
      dist_power_scale = parsed;
    } else {
      std::cerr << "[WARN] Invalid DIST_POWER_SCALE='" << scale_env
                << "'. Falling back to 1.0\n";
    }
  }
  const double max_pu_injection = std::max(1.0, dist_power_scale);
  std::cout << "[Config] DIST_POWER_SCALE=" << dist_power_scale
            << " max_pu_injection=" << max_pu_injection << "\n";

  // Startup iterative coupling: iterate at the first time step until coupled
  // S/V values settle, then continue with normal time stepping.
  const int startup_max_iters = 25;
  const double startup_v_tol = 1e-6;
  const double startup_s_tol = 1e-6;

  auto prevVa = Va;
  auto prevVb = Vb;
  auto prevVc = Vc;
  auto prevSa = Sa;
  auto prevSb = Sb;
  auto prevSc = Sc;

  helics::IterationRequest startup_request = helics::IterationRequest::FORCE_ITERATION;
  helics::IterationResult startup_state = helics::IterationResult::ITERATING;
  int startup_iters = 0;

  while (startup_state == helics::IterationResult::ITERATING &&
         startup_iters < startup_max_iters) {
    auto iter_res = gpk_118.requestTimeIterative(period, startup_request);
    startup_state = iter_res.state;
    grantedtime = iter_res.grantedTime;

    Sa = limitPower((Sa_id.getValue<std::complex<double>>() / 1e8) * dist_power_scale,
                    max_pu_injection);
    Sb = limitPower((Sb_id.getValue<std::complex<double>>() / 1e8) * dist_power_scale,
                    max_pu_injection);
    Sc = limitPower((Sc_id.getValue<std::complex<double>>() / 1e8) * dist_power_scale,
                    max_pu_injection);

    char* argsA[] = {argv[0], (char*)xml_file, (char*)"A"};
    char* argsB[] = {argv[0], (char*)xml_file, (char*)"B"};
    char* argsC[] = {argv[0], (char*)xml_file, (char*)"C"};

    app_A.execute(3, argsA, Va, Sa);
    app_B.execute(3, argsB, Vb, Sb);
    app_C.execute(3, argsC, Vc, Sc);

    Vb *= r120;
    Vc *= r120 * r120;

    Va_id.publish(Va * 79600.0);
    Vb_id.publish(Vb * 79600.0);
    Vc_id.publish(Vc * 79600.0);

    const double dV = std::max({std::abs(Va - prevVa), std::abs(Vb - prevVb), std::abs(Vc - prevVc)});
    const double dS = std::max({std::abs(Sa - prevSa), std::abs(Sb - prevSb), std::abs(Sc - prevSc)});
    const bool local_converged = (dV < startup_v_tol) && (dS < startup_s_tol);

    startup_request = local_converged ? helics::IterationRequest::NO_ITERATIONS
                                      : helics::IterationRequest::FORCE_ITERATION;

    prevVa = Va;
    prevVb = Vb;
    prevVc = Vc;
    prevSa = Sa;
    prevSb = Sb;
    prevSc = Sc;
    ++startup_iters;
  }

  if (startup_state == helics::IterationResult::ITERATING) {
    std::cerr << "[WARN] Startup iterative convergence hit max iterations ("
              << startup_max_iters << "). Continuing with current state.\n";
  } else {
    std::cout << "[Init] Startup iterative convergence completed in "
              << startup_iters << " iterations at t=" << grantedtime << "\n";
  }

  std::cout << "[Init t=" << grantedtime << "] "
            << "S_pu: Sa=" << Sa << " Sb=" << Sb << " Sc=" << Sc
            << " | V_out_pu: Va=" << Va << " Vb=" << Vb << " Vc=" << Vc << "\n";
  outFile << "Time (s): " << grantedtime << "\n"
          << "S_pu:      Sa=" << Sa << " Sb=" << Sb << " Sc=" << Sc << "\n"
          << "V_out_pu:  Va=" << Va << " Vb=" << Vb << " Vc=" << Vc << "\n\n";

 
  while (grantedtime + period <= total_interval) {
    grantedtime = gpk_118.requestTime(grantedtime + period);

    Sa = limitPower((Sa_id.getValue<std::complex<double>>() / 1e8) * dist_power_scale,
                    max_pu_injection);
    Sb = limitPower((Sb_id.getValue<std::complex<double>>() / 1e8) * dist_power_scale,
                    max_pu_injection);
    Sc = limitPower((Sc_id.getValue<std::complex<double>>() / 1e8) * dist_power_scale,
                    max_pu_injection);

    // Print raw + pu
    std::cout << "[Time " << grantedtime << "]\n"
              << "S_pu:      Sa=" << Sa     << " Sb=" << Sb     << " Sc=" << Sc     << "\n"
              << "Va: " << Va << ", Vb: " << Vb << ", Vc: " << Vc << "\n";

    outFile << "Time (s): " << grantedtime << "\n"
            << "S_pu:      Sa=" << Sa     << " Sb=" << Sb     << " Sc=" << Sc     << "\n"
            << "Va: " << Va << " Vb: " << Vb << " Vc: " << Vc << "\n\n";

    char* argsA[] = {argv[0], (char*)xml_file, (char*)"A"};
    char* argsB[] = {argv[0], (char*)xml_file, (char*)"B"};
    char* argsC[] = {argv[0], (char*)xml_file, (char*)"C"};

    app_A.execute(3, argsA, Va, Sa);
    app_B.execute(3, argsB, Vb, Sb);
    app_C.execute(3, argsC, Vc, Sc);

    // After execute, print updated voltages
    std::cout << "[GPK t=" << grantedtime << "] "
              << "V_out_pu:  Va=" << Va << " Vb=" << Vb << " Vc=" << Vc << "\n";

    outFile << "Time (s): " << grantedtime << "\n"
            << "S_pu:      Sa=" << Sa << " Sb=" << Sb << " Sc=" << Sc << "\n"
            << "V_out_pu:  Va=" << Va << " Vb=" << Vb << " Vc=" << Vc << "\n\n";

    Vb *= r120;
    Vc *= r120 * r120;

    std::cout << "[Time " << grantedtime << "]\n"
              << "Sa: " << Sa << ", Sb: " << Sb << ", Sc: " << Sc << "\n"
              << "Va: " << Va << ", Vb: " << Vb << ", Vc: " << Vc << "\n";

    outFile << "Time (s): " << grantedtime << "\n"
            << "S received from Gridlab-D, Sa: " << Sa << " Sb: " << Sb << " Sc: " << Sc << "\n"
            << "Updated V by GridPACK, Va: " << Va << " Vb: " << Vb << " Vc: " << Vc << "\n\n";

    Va_id.publish(Va * 79600.0);
    Vb_id.publish(Vb * 79600.0);
    Vc_id.publish(Vc * 79600.0);
  }

  outFile << "End of Cosimulation.";
  outFile.close();

  gridpack::math::Finalize();
  gpk_118.finalize();
  std::cout << "Federate finalized.\nGranted time: " << grantedtime << std::endl;
  return 0;
}
