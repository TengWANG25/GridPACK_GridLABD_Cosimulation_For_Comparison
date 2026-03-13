#ifndef AGGREGATED_COSIM_118_AGG_PF_APP_HPP_
#define AGGREGATED_COSIM_118_AGG_PF_APP_HPP_

#include <complex>
#include <string>

namespace aggregated_cosim {

enum class LoadMode { Replace, Add };

struct SolveOptions {
  int target_bus = 2;
  LoadMode load_mode = LoadMode::Replace;
  std::string bus_voltage_file;
};

struct SolveResult {
  bool ok = false;
  std::complex<double> bus_voltage{1.0, 0.0};
  double base_pl_mw = 0.0;
  double base_ql_mvar = 0.0;
  double applied_pl_mw = 0.0;
  double applied_ql_mvar = 0.0;
};

class AggregatedPFApp {
 public:
  SolveResult execute(const char *xml_file,
                      const std::complex<double> &total_power_pu,
                      const SolveOptions &options);
};

}  // namespace aggregated_cosim

#endif  // AGGREGATED_COSIM_118_AGG_PF_APP_HPP_
