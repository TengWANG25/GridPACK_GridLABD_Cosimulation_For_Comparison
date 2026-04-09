#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

DIST_POWER_SCALE="${DIST_POWER_SCALE:-10}"
TX_P_GAIN="${TX_P_GAIN:-0.8219274926752771}"
TX_Q_GAIN="${TX_Q_GAIN:-0.6034709609773578}"
TX_LOAD_MODE="${TX_LOAD_MODE:-add}"
TX_TARGET_BUS="${TX_TARGET_BUS:-2}"
TX_PERIOD="${TX_PERIOD:-1}"
TX_STARTUP_WARMUP="${TX_STARTUP_WARMUP:-0}"
TX_COUPLED_SETTLE="${TX_COUPLED_SETTLE:-0}"
TX_TOTAL_INTERVAL="${TX_TOTAL_INTERVAL:-86400}"
TX_COUPLING_V_RELAX="${TX_COUPLING_V_RELAX:-1.0}"
TX_SOLVE_POWER_TOL="${TX_SOLVE_POWER_TOL:-1e-6}"
TX_FORCE_SOLVE_INTERVAL="${TX_FORCE_SOLVE_INTERVAL:-0}"
TX_PROGRESS_INTERVAL="${TX_PROGRESS_INTERVAL:-900}"
TX_INITIAL_V_REAL="${TX_INITIAL_V_REAL:-1.0}"
TX_INITIAL_V_IMAG="${TX_INITIAL_V_IMAG:-0.0}"
TX_PREINIT="${TX_PREINIT:-1}"
TX_PREINIT_MAX_ITERS="${TX_PREINIT_MAX_ITERS:-8}"
TX_PREINIT_V_TOL="${TX_PREINIT_V_TOL:-1e-6}"
TX_PREINIT_S_TOL="${TX_PREINIT_S_TOL:-1e-6}"
TX_PREINIT_V_RELAX="${TX_PREINIT_V_RELAX:-1.0}"
TX_OUTPUT_DIR="${TX_OUTPUT_DIR:-aggregated_cosim_118/build}"
TX_SOLVER_DEBUG="${TX_SOLVER_DEBUG:-false}"
TX_GLD_SOLVER_METHOD="${TX_GLD_SOLVER_METHOD:-FBS}"
TX_GLD_ITERATION_LIMIT="${TX_GLD_ITERATION_LIMIT:-500}"
TX_GLD_MAX_VOLTAGE_ERROR="${TX_GLD_MAX_VOLTAGE_ERROR:-1e-4}"
TX_GLD_LINE_LIMITS="${TX_GLD_LINE_LIMITS:-TRUE}"
TX_GLD_CAP_CONTROL="${TX_GLD_CAP_CONTROL:-MANUAL}"
TX_GLD_HVMV_REACTANCE="${TX_GLD_HVMV_REACTANCE:-0.297}"
TX_GLD_HVMV_RESISTANCE="${TX_GLD_HVMV_RESISTANCE:-0.0268}"

echo "[INFO] Effective TX gains: TX_P_GAIN=${TX_P_GAIN} TX_Q_GAIN=${TX_Q_GAIN} TX_LOAD_MODE=${TX_LOAD_MODE}"
echo "[INFO] GridLAB-D HVMV impedance: reactance=${TX_GLD_HVMV_REACTANCE} resistance=${TX_GLD_HVMV_RESISTANCE}"
echo "[INFO] Output directory: ${TX_OUTPUT_DIR}"

docker run --rm \
  -e DIST_POWER_SCALE="${DIST_POWER_SCALE}" \
  -e TX_P_GAIN="${TX_P_GAIN}" \
  -e TX_Q_GAIN="${TX_Q_GAIN}" \
  -e TX_LOAD_MODE="${TX_LOAD_MODE}" \
  -e TX_TARGET_BUS="${TX_TARGET_BUS}" \
  -e TX_PERIOD="${TX_PERIOD}" \
  -e TX_STARTUP_WARMUP="${TX_STARTUP_WARMUP}" \
  -e TX_COUPLED_SETTLE="${TX_COUPLED_SETTLE}" \
  -e TX_TOTAL_INTERVAL="${TX_TOTAL_INTERVAL}" \
  -e TX_COUPLING_V_RELAX="${TX_COUPLING_V_RELAX}" \
  -e TX_SOLVE_POWER_TOL="${TX_SOLVE_POWER_TOL}" \
  -e TX_FORCE_SOLVE_INTERVAL="${TX_FORCE_SOLVE_INTERVAL}" \
  -e TX_PROGRESS_INTERVAL="${TX_PROGRESS_INTERVAL}" \
  -e TX_INITIAL_V_REAL="${TX_INITIAL_V_REAL}" \
  -e TX_INITIAL_V_IMAG="${TX_INITIAL_V_IMAG}" \
  -e TX_PREINIT="${TX_PREINIT}" \
  -e TX_PREINIT_MAX_ITERS="${TX_PREINIT_MAX_ITERS}" \
  -e TX_PREINIT_V_TOL="${TX_PREINIT_V_TOL}" \
  -e TX_PREINIT_S_TOL="${TX_PREINIT_S_TOL}" \
  -e TX_PREINIT_V_RELAX="${TX_PREINIT_V_RELAX}" \
  -e TX_OUTPUT_DIR="${TX_OUTPUT_DIR}" \
  -e TX_SOLVER_DEBUG="${TX_SOLVER_DEBUG}" \
  -e TX_GLD_SOLVER_METHOD="${TX_GLD_SOLVER_METHOD}" \
  -e TX_GLD_ITERATION_LIMIT="${TX_GLD_ITERATION_LIMIT}" \
  -e TX_GLD_MAX_VOLTAGE_ERROR="${TX_GLD_MAX_VOLTAGE_ERROR}" \
  -e TX_GLD_LINE_LIMITS="${TX_GLD_LINE_LIMITS}" \
  -e TX_GLD_CAP_CONTROL="${TX_GLD_CAP_CONTROL}" \
  -e TX_GLD_HVMV_REACTANCE="${TX_GLD_HVMV_REACTANCE}" \
  -e TX_GLD_HVMV_RESISTANCE="${TX_GLD_HVMV_RESISTANCE}" \
  -v "${ROOT_DIR}:/work" \
  -w /work \
  roi-img \
  /bin/bash -lc '
    set -euo pipefail
    mkdir -p "${TX_OUTPUT_DIR}"
    rm -f \
      "${TX_OUTPUT_DIR}/tx_agg_bus2.csv" \
      "${TX_OUTPUT_DIR}/tx_bus_voltages_agg.csv" \
      "${TX_OUTPUT_DIR}/dist_voltage_summary.csv" \
      "${TX_OUTPUT_DIR}/sub_voltage.csv" \
      "${TX_OUTPUT_DIR}/tx_agg_bus2_timeseries.png" \
      "${TX_OUTPUT_DIR}/tx_bus_voltages_agg.png" \
      "${TX_OUTPUT_DIR}/dist_bus_voltage_vs_time.png" \
      "${TX_OUTPUT_DIR}/gld_fed.log" \
      "${TX_OUTPUT_DIR}/gpk_fed_agg.log" \
      "${TX_OUTPUT_DIR}/broker.log"
    cmake -S aggregated_cosim_118 -B aggregated_cosim_118/build
    cmake --build aggregated_cosim_118/build -j4
    RUNNER_PATH="${TX_OUTPUT_DIR}/ieee8500_gpk_agg_cosim_runner.json"
    python3 - <<PY
import json
import math
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

sim_stop = float("${TX_TOTAL_INTERVAL}") + float("${TX_STARTUP_WARMUP}") + float("${TX_COUPLED_SETTLE}")
gld_stop = sim_stop + float("${TX_PERIOD}")
quote = chr(39)
gld_solver_method = "${TX_GLD_SOLVER_METHOD}".strip().upper()
gld_iteration_limit = int(float("${TX_GLD_ITERATION_LIMIT}"))
gld_max_voltage_error = "${TX_GLD_MAX_VOLTAGE_ERROR}".strip()
gld_line_limits = "${TX_GLD_LINE_LIMITS}".strip().upper()
gld_cap_control = "${TX_GLD_CAP_CONTROL}".strip().upper()
gld_hvmv_reactance = float("${TX_GLD_HVMV_REACTANCE}")
gld_hvmv_resistance = float("${TX_GLD_HVMV_RESISTANCE}")
work_dir = Path("/work")
output_dir = Path("${TX_OUTPUT_DIR}")
solver_debug = "${TX_SOLVER_DEBUG}".strip().lower() in {"1", "true", "on", "yes"}
vbase = 79600.0
r120 = complex(-0.5, -0.8660254037844386)
seed_v = complex(float("${TX_INITIAL_V_REAL}"), float("${TX_INITIAL_V_IMAG}"))
preinit_enabled = "${TX_PREINIT}".strip().lower() not in {"0", "false", "no", "off"}
preinit_max_iters = int(float("${TX_PREINIT_MAX_ITERS}"))
preinit_v_tol = float("${TX_PREINIT_V_TOL}")
preinit_s_tol = float("${TX_PREINIT_S_TOL}")
preinit_v_relax = float("${TX_PREINIT_V_RELAX}")
dist_power_scale = float("${DIST_POWER_SCALE}")
tx_p_gain = float("${TX_P_GAIN}")
tx_q_gain = float("${TX_Q_GAIN}")
per_phase_max_pu = max(1.0, dist_power_scale)

if gld_solver_method not in {"FBS", "NR"}:
    raise SystemExit(
        f"[ERR] Unsupported TX_GLD_SOLVER_METHOD={gld_solver_method!r}. "
        "Use FBS or NR."
    )
if gld_iteration_limit <= 0:
    raise SystemExit(
        f"[ERR] TX_GLD_ITERATION_LIMIT must be positive, got {gld_iteration_limit}."
    )
if gld_line_limits not in {"TRUE", "FALSE"}:
    raise SystemExit(
        f"[ERR] Unsupported TX_GLD_LINE_LIMITS={gld_line_limits!r}. "
        "Use TRUE or FALSE."
    )
if gld_cap_control not in {"MANUAL", "VARVOLT"}:
    raise SystemExit(
        f"[ERR] Unsupported TX_GLD_CAP_CONTROL={gld_cap_control!r}. "
        "Use MANUAL or VARVOLT."
    )
if gld_hvmv_reactance <= 0.0 or gld_hvmv_resistance <= 0.0:
    raise SystemExit(
        "[ERR] TX_GLD_HVMV_REACTANCE and TX_GLD_HVMV_RESISTANCE must be positive."
    )

glm_src = Path("IEEE_8500node.glm")
glm_dst = Path("${TX_OUTPUT_DIR}") / "IEEE_8500node_runtime.glm"
xml_src = Path("118.xml")
xml_dst = Path("${TX_OUTPUT_DIR}") / "118_runtime.xml"
gridpack_xml_abs = (work_dir / xml_dst).as_posix()
helics_src = Path("IEEE_8500node.json")
helics_dst = Path("${TX_OUTPUT_DIR}") / "IEEE_8500node_runtime.json"
glm_text = glm_src.read_text(encoding="utf-8")
helics_config = json.loads(helics_src.read_text(encoding="utf-8"))
xml_text = xml_src.read_text(encoding="utf-8")
if not solver_debug:
    xml_text = "\\n".join(
        line
        for line in xml_text.splitlines()
        if "_monitor" not in line and "_view" not in line
    )
xml_dst.write_text(xml_text + "\\n", encoding="utf-8")


def replace_source_voltage(text, v_pos):
    source_match = re.search(
        r"object meter\s*\{[^{}]*name\s+\"HVMV_Sub_HSB\";[^{}]*"
        r"(?:object recorder\s*\{[^{}]*\}\s*;?[^{}]*)?\}",
        text,
        flags=re.S,
    )
    if source_match is None:
        raise SystemExit("[ERR] Could not find HVMV_Sub_HSB source meter")

    phase_values = {
        "A": v_pos * vbase,
        "B": v_pos * r120 * vbase,
        "C": v_pos * r120 * r120 * vbase,
    }
    block = source_match.group(0)
    for phase, value in phase_values.items():
        block, count = re.subn(
            rf"(voltage_{phase}\\s+)[^;]+;",
            lambda match, value=value: (
                f"{match.group(1)}{value.real:.12g}{value.imag:+.12g}j;"
            ),
            block,
            count=1,
        )
        if count != 1:
            raise SystemExit(f"[ERR] Could not rewrite HVMV_Sub_HSB voltage_{phase}")

    return text[:source_match.start()] + block + text[source_match.end():]


def rewrite_capacitor_controls(text):
    # The VARVOLT banks have delayed switching events that can destabilize the
    # initialized co-simulation at the lowered transmission-source voltage.
    if gld_cap_control == "VARVOLT":
        return text

    text, count = re.subn(
        r"(name\s+CapBank[012];\s*phases_connected\s+ABCN;\s*)"
        r"control\s+VARVOLT;",
        lambda match: f"{match.group(1)}control {gld_cap_control};",
        text,
    )
    if count != 3:
        raise SystemExit(
            "[ERR] Could not rewrite CapBank0/1/2 capacitor controls in "
            f"{glm_src}; rewrote {count} blocks."
        )
    return text


def rewrite_hvmv_transformer_impedance(text):
    # Match OpenDSS at the comparison point. The OpenDSS model has HVMV
    # transformer impedance plus a separate high-side source reactor; since this
    # GridLAB-D model receives the transmission voltage directly at HVMV_Sub_HSB,
    # we emulate the source-to-low-side drop by calibrating trans_config_1.
    config_match = re.search(
        r"object transformer_configuration:27500\s*\{.*?"
        r"name\s+trans_config_1;.*?\n\}",
        text,
        flags=re.S,
    )
    if config_match is None:
        raise SystemExit("[ERR] Could not find trans_config_1 transformer configuration")

    block = config_match.group(0)
    block, reactance_count = re.subn(
        r"(?m)^(\s*)reactance\s+[^;]+;[^\n]*",
        lambda match: (
            f"{match.group(1)}reactance {gld_hvmv_reactance:.12g}; "
            "// OpenDSS-calibrated HVMV/source reactance"
        ),
        block,
        count=1,
    )
    block, resistance_count = re.subn(
        r"(?m)^(\s*)resistance\s+[^;]+;[^\n]*",
        lambda match: (
            f"{match.group(1)}resistance {gld_hvmv_resistance:.12g}; "
            "// OpenDSS-calibrated HVMV/source resistance"
        ),
        block,
        count=1,
    )
    if reactance_count != 1 or resistance_count != 1:
        raise SystemExit(
            "[ERR] Could not rewrite trans_config_1 reactance/resistance; "
            f"reactance_count={reactance_count}, resistance_count={resistance_count}."
        )

    return text[:config_match.start()] + block + text[config_match.end():]


def parse_gld_complex(value):
    token = value.strip()
    if token.endswith("d"):
        match = re.fullmatch(
            r"([+-]?(?:\\d+(?:\\.\\d*)?|\\.\\d+)(?:e[+-]?\\d+)?)"
            r"([+-](?:\\d+(?:\\.\\d*)?|\\.\\d+)(?:e[+-]?\\d+)?)d",
            token,
            flags=re.I,
        )
        if match is None:
            raise ValueError(f"Could not parse GridLAB-D polar complex value {token}")
        magnitude = float(match.group(1))
        angle_deg = float(match.group(2))
        angle_rad = math.radians(angle_deg)
        return magnitude * complex(math.cos(angle_rad), math.sin(angle_rad))
    return complex(token.replace("J", "j"))


def read_last_recorder_row(path):
    rows = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#"):
            rows.append([part.strip() for part in line.split(",")])
    if not rows:
        raise SystemExit(f"[ERR] No recorder data rows found in {path}")
    return rows[-1]


def scale_distribution_power(phase_values):
    total = complex(0.0, 0.0)
    for raw_power in phase_values:
        scaled = (raw_power / 1e8) * dist_power_scale
        magnitude = abs(scaled)
        if magnitude > per_phase_max_pu and per_phase_max_pu > 0.0:
            scaled *= per_phase_max_pu / magnitude
        total += scaled
    return complex(total.real * tx_p_gain, total.imag * tx_q_gain)


def run_gridlabd_preinit(preinit_glm):
    result = subprocess.run(
        ["/usr/local/gridlabd/bin/gridlabd.sh", str(preinit_glm)],
        cwd="/work",
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if result.returncode != 0:
        sys.stderr.write(result.stderr[-4000:])
        raise SystemExit(result.returncode)


def run_gridpack_solve_once(total_power):
    env = os.environ.copy()
    env["TX_SOLVE_S_REAL"] = f"{total_power.real:.17g}"
    env["TX_SOLVE_S_IMAG"] = f"{total_power.imag:.17g}"
    result = subprocess.run(
        ["./aggregated_cosim_118/build/powerflow_agg_ex.x", "--solve-once", gridpack_xml_abs],
        cwd="/work",
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
    )
    if result.returncode != 0:
        sys.stderr.write(result.stdout[-4000:])
        raise SystemExit(result.returncode)
    match = re.search(
        r"SOLVE_ONCE_RESULT .*bus_V_real_pu=([^\\s]+) "
        r"bus_V_imag_pu=([^\\s]+)",
        result.stdout,
    )
    if match is None:
        sys.stderr.write(result.stdout[-4000:])
        raise SystemExit("[ERR] Could not parse GridPACK solve-once output")
    return complex(float(match.group(1)), float(match.group(2)))


def run_preinitialization(base_glm_text):
    if not preinit_enabled:
        print(
            f"[INFO] GridLAB-D pre-start fixed-point initialization disabled; "
            f"using seed V={seed_v}"
        )
        return seed_v
    if preinit_max_iters <= 0:
        raise SystemExit("[ERR] TX_PREINIT_MAX_ITERS must be positive")
    if preinit_v_relax <= 0.0 or preinit_v_relax > 1.0:
        raise SystemExit("[ERR] TX_PREINIT_V_RELAX must be in (0, 1]")

    current_v = seed_v
    previous_s = None
    preinit_stop = start_time + timedelta(seconds=max(1.0, float("${TX_PERIOD}") + 1.0))
    preinit_stop_text = preinit_stop.strftime("%Y-%m-%d %H:%M:%S")
    print(
        "[INFO] Running pre-start GridPACK/GridLAB-D fixed-point initialization "
        f"with initial seed V={current_v}"
    )
    for iteration in range(preinit_max_iters):
        preinit_glm = output_dir / f"preinit_seed_{iteration}.glm"
        power_csv = output_dir / f"preinit_sub_measured_power_{iteration}.csv"
        voltage_csv = output_dir / f"preinit_dist_voltage_{iteration}.csv"
        source_csv = output_dir / f"preinit_source_voltage_{iteration}.csv"

        text = re.sub(
            r"// HELICS connection\\s*object helics_msg\\s*\\{[^}]*\\}\\s*",
            "// HELICS connection removed for preinitialization\\n",
            base_glm_text,
            count=1,
            flags=re.S,
        )
        text, stop_count = re.subn(
            r"(stoptime\\s+)\\x27[^\\x27]+\\x27;",
            lambda match: f"{match.group(1)}{quote}{preinit_stop_text}{quote};",
            text,
            count=1,
        )
        if stop_count != 1:
            raise SystemExit(f"[ERR] Could not rewrite preinit stoptime in {glm_src}")
        text = replace_source_voltage(text, current_v)
        text = text.replace(
            "file \"sub_measured_power.csv\";",
            f"file \"{power_csv.as_posix()}\";",
        )
        text = text.replace(
            "file \"sub_voltage.csv\";",
            f"file \"{voltage_csv.as_posix()}\";",
        )
        text = text.replace(
            "file \"source_voltage.csv\";",
            f"file \"{source_csv.as_posix()}\";",
        )
        preinit_glm.write_text(text, encoding="utf-8")
        run_gridlabd_preinit(preinit_glm)

        row = read_last_recorder_row(power_csv)
        phase_power = [parse_gld_complex(value) for value in row[1:4]]
        total_power = scale_distribution_power(phase_power)
        solved_v = run_gridpack_solve_once(total_power)
        next_v = current_v + preinit_v_relax * (solved_v - current_v)
        d_v = abs(next_v - current_v)
        d_s = abs(total_power - previous_s) if previous_s is not None else math.inf
        print(
            f"[INFO] Preinit iter {iteration}: "
            f"S_total_pu={total_power} seed_V={current_v} "
            f"solved_V={solved_v} next_V={next_v} dV={d_v:.6g} dS={d_s:.6g}"
        )
        current_v = next_v
        if d_v < preinit_v_tol and d_s < preinit_s_tol:
            print(
                f"[INFO] Pre-start fixed-point initialization converged after "
                f"{iteration + 1} iterations: V={current_v}"
            )
            return current_v
        previous_s = total_power

    print(
        f"[WARN] Pre-start fixed-point initialization reached "
        f"{preinit_max_iters} iterations. Using latest seed V={current_v}"
    )
    return current_v

glm_text = rewrite_hvmv_transformer_impedance(glm_text)
glm_text = rewrite_capacitor_controls(glm_text)
start_match = re.search(r"starttime\\s+\\x27([^\\x27]+)\\x27;", glm_text)
if start_match is None:
    raise SystemExit(f"[ERR] Could not find starttime in {glm_src}")

start_time = datetime.strptime(start_match.group(1), "%Y-%m-%d %H:%M:%S")
seed_v = run_preinitialization(glm_text)
stop_time = start_time + timedelta(seconds=gld_stop)
stop_text = stop_time.strftime("%Y-%m-%d %H:%M:%S")
glm_text, stop_count = re.subn(
    r"(stoptime\\s+)\\x27[^\\x27]+\\x27;",
    lambda match: f"{match.group(1)}{quote}{stop_text}{quote};",
    glm_text,
    count=1,
)
if stop_count != 1:
    raise SystemExit(f"[ERR] Could not rewrite stoptime in {glm_src}")

glm_text, solver_count = re.subn(
    r"(solver_method\\s+)(FBS|NR)(\\s*;)",
    lambda match: f"{match.group(1)}{gld_solver_method}{match.group(3)}",
    glm_text,
    count=1,
)
if solver_count != 1:
    raise SystemExit(f"[ERR] Could not rewrite solver_method in {glm_src}")

glm_text, line_limit_count = re.subn(
    r"(line_limits\\s+)(TRUE|FALSE)(\\s*;)",
    lambda match: f"{match.group(1)}{gld_line_limits}{match.group(3)}",
    glm_text,
    count=1,
)
if line_limit_count != 1:
    raise SystemExit(f"[ERR] Could not rewrite line_limits in {glm_src}")

glm_text, voltage_error_count = re.subn(
    r"(default_maximum_voltage_error\\s+)([^;]+)(;)",
    lambda match: f"{match.group(1)}{gld_max_voltage_error}{match.group(3)}",
    glm_text,
    count=1,
)
if voltage_error_count != 1:
    raise SystemExit(
        f"[ERR] Could not rewrite default_maximum_voltage_error in {glm_src}"
    )

glm_text, iteration_count = re.subn(
    r"(?m)^\\s*//?\\s*#set\\s+iteration_limit\\s*=\\s*[^;]+;",
    f"#set iteration_limit={gld_iteration_limit};",
    glm_text,
    count=1,
)
if iteration_count != 1:
    raise SystemExit(f"[ERR] Could not rewrite iteration_limit in {glm_src}")

glm_text = replace_source_voltage(glm_text, seed_v)
for recorder_file in [
    "slack_meter.csv",
    "sub_measured_power.csv",
    "sub_voltage.csv",
    "source_voltage.csv",
    "main_regulator.csv",
    "regulator_taps.csv",
    "capacitor_state.csv",
]:
    recorder_path = (output_dir / recorder_file).as_posix()
    glm_text = glm_text.replace(
        f"file \"{recorder_file}\";",
        f"file \"{recorder_path}\";",
    )
    glm_text = glm_text.replace(
        f"file {recorder_file};",
        f"file \"{recorder_path}\";",
    )

helics_config["uninterruptible"] = False
helics_config["log_level"] = "warning"
helics_config["logfile"] = str((Path("/work") / Path("${TX_OUTPUT_DIR}") / "IEEE_8500node_fed.log").as_posix())
helics_dst.write_text(json.dumps(helics_config, indent=2) + "\\n", encoding="utf-8")
glm_text, configure_count = re.subn(
    r"(configure\\s+)([^;]+)(;)",
    lambda match: f"{match.group(1)}{(Path(chr(47) + chr(119) + chr(111) + chr(114) + chr(107)) / helics_dst).as_posix()}{match.group(3)}",
    glm_text,
    count=1,
)
if configure_count != 1:
    raise SystemExit(f"[ERR] Could not rewrite HELICS configure path in {glm_src}")

glm_dst.write_text(glm_text, encoding="utf-8")
glm_runtime_abs = (Path("/work") / glm_dst).as_posix()

src = Path("ieee8500_gpk_agg_cosim_runner.json")
dst = Path("${RUNNER_PATH}")
data = json.loads(src.read_text(encoding="utf-8"))
data["stop_time"] = sim_stop
for federate in data.get("federates", []):
    federate["directory"] = "/work"
    if federate.get("name") == "gld_fed":
        federate["exec"] = f"gridlabd.sh {glm_runtime_abs}"
    elif federate.get("name") == "gpk_fed_agg":
        federate["exec"] = (
            f"/usr/bin/env TX_INITIAL_V_REAL={seed_v.real:.17g} "
            f"TX_INITIAL_V_IMAG={seed_v.imag:.17g} "
            f"/bin/bash /work/aggregated_cosim_118/run_gpk_agg.sh {gridpack_xml_abs}"
        )
dst.write_text(json.dumps(data, indent=2) + "\\n", encoding="utf-8")
print(
    f"[INFO] GridLAB-D runtime clock: start={start_match.group(1)} "
    f"stop={stop_text} (seconds={gld_stop:.0f})"
)
print(
    "[INFO] GridLAB-D runtime solver: "
    f"method={gld_solver_method} iteration_limit={gld_iteration_limit} "
    f"default_maximum_voltage_error={gld_max_voltage_error} "
    f"line_limits={gld_line_limits} cap_control={gld_cap_control} "
    f"hvmv_reactance={gld_hvmv_reactance:.12g} "
    f"hvmv_resistance={gld_hvmv_resistance:.12g}"
)
print(
    f"[INFO] GridLAB-D HELICS runtime config: {helics_dst} "
    "(uninterruptible=false)"
)
print(
    f"[INFO] GridPACK runtime config: {xml_dst} "
    f"(solver_debug={solver_debug})"
)
print(
    f"[INFO] Runtime time-zero source seed: "
    f"V_real={seed_v.real:.12g} V_imag={seed_v.imag:.12g} "
    f"|V|={abs(seed_v):.12g}"
)
PY
    helics run --path="${RUNNER_PATH}"
    python3 - <<PY
import csv
from pathlib import Path

time_csv = Path("${TX_OUTPUT_DIR}/tx_agg_bus2.csv")
if not time_csv.exists():
    raise SystemExit(f"[ERR] Missing transmission time-series CSV: {time_csv}")

complete_rows = 0
with time_csv.open(newline="", encoding="utf-8") as csv_file:
    reader = csv.DictReader(csv_file)
    for row in reader:
        if row and all(value not in (None, "") for value in row.values()):
            complete_rows += 1

if complete_rows == 0:
    raise SystemExit(
        f"[ERR] No complete transmission rows were written to {time_csv}. "
        "The co-simulation likely failed before producing usable output."
    )
PY
    REPORT_START_WARMUP="$(python3 - <<PY
print(float("${TX_STARTUP_WARMUP}") + float("${TX_COUPLED_SETTLE}"))
PY
)"
    python3 aggregated_cosim_118/plot_tx_agg.py \
      --time_csv "${TX_OUTPUT_DIR}/tx_agg_bus2.csv" \
      --voltage_csv "${TX_OUTPUT_DIR}/tx_bus_voltages_agg.csv" \
      --dist_voltage_csv "${TX_OUTPUT_DIR}/sub_voltage.csv" \
      --startup_warmup_s "${REPORT_START_WARMUP}" \
      --out_dir "${TX_OUTPUT_DIR}"
  '
