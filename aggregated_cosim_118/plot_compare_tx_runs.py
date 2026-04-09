#!/usr/bin/env python3
"""Overlay two transmission-distribution time-series cases on the same axes."""

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt


TIME_FACTORS = {
    "seconds": 1.0,
    "minutes": 60.0,
    "hours": 3600.0,
}

TIME_CANDIDATES = [
    "time_s",
    "time",
    "t",
    "Time",
    "t_granted",
    "hour",
    "hours",
]
P_CANDIDATES = [
    "S_total_real_pu",
    "P_total",
    "p_total",
    "Ptot_MW",
    "P",
]
Q_CANDIDATES = [
    "S_total_imag_pu",
    "Q_total",
    "q_total",
    "Qtot_Mvar",
    "Q",
]
V_CANDIDATES = [
    "bus2_V_mag_pu",
    "V_pos_mag",
    "V_bus2",
    "Bus2_V",
    "bus2_voltage_pu",
    "V2",
    "Vmag",
]

SERIES_STYLES = {
    "p": {
        "a": {"color": "#0072B2", "linewidth": 2},
        "b": {"color": "#CC79A7", "linestyle": "--", "linewidth": 2.4},
    },
    "q": {
        "a": {"color": "#E69F00", "linewidth": 2},
        "b": {"color": "#D55E00", "linestyle": "--", "linewidth": 2.4},
    },
    "v": {
        "a": {"color": "#009E73", "linewidth": 2},
        "b": {"color": "#000000", "linestyle": "--", "linewidth": 2.4},
    },
}


@dataclass
class CaseSeries:
    label: str
    path: Path
    time: list[float]
    p: list[float]
    q: list[float]
    v: list[float]
    time_col: str
    p_col: str
    q_col: str
    v_col: str


def read_csv_rows(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    with path.open(newline="", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        rows = list(reader)
        fieldnames = reader.fieldnames or []
    if not fieldnames:
        raise ValueError(f"No header row found in {path}")
    if not rows:
        raise ValueError(f"No data rows found in {path}")
    return rows, fieldnames


def find_column(fieldnames: list[str],
                explicit: str | None,
                candidates: list[str],
                series_name: str,
                quantity: str,
                path: Path) -> str:
    if explicit:
        if explicit in fieldnames:
            return explicit
        raise ValueError(
            f"{series_name}: requested {quantity} column '{explicit}' was not found in {path}. "
            f"Available columns: {', '.join(fieldnames)}"
        )

    lowered = {name.lower(): name for name in fieldnames}
    for candidate in candidates:
        if candidate in fieldnames:
            return candidate
        match = lowered.get(candidate.lower())
        if match:
            return match

    raise ValueError(
        f"{series_name}: could not auto-detect the {quantity} column in {path}. "
        f"Available columns: {', '.join(fieldnames)}"
    )


def parse_float(value: str, series_name: str, column: str, path: Path) -> float:
    try:
        return float(value)
    except ValueError as exc:
        raise ValueError(
            f"{series_name}: could not parse value '{value}' from column '{column}' in {path}"
        ) from exc


def load_case(path: Path,
              label: str,
              time_col: str | None,
              p_col: str | None,
              q_col: str | None,
              v_col: str | None,
              state_col: str | None,
              state_value: str | None,
              time_unit_in: str,
              time_unit_out: str) -> CaseSeries:
    rows, fieldnames = read_csv_rows(path)

    if state_col or state_value:
        if not state_col or not state_value:
            raise ValueError(
                f"{label}: both state_col and state_value must be provided together for {path}"
            )
        if state_col not in fieldnames:
            raise ValueError(
                f"{label}: requested state column '{state_col}' was not found in {path}. "
                f"Available columns: {', '.join(fieldnames)}"
            )
        rows = [row for row in rows if row.get(state_col) == state_value]
        if not rows:
            raise ValueError(
                f"{label}: no rows matched {state_col}={state_value!r} in {path}"
            )

    resolved_time_col = find_column(
        fieldnames, time_col, TIME_CANDIDATES, label, "time", path
    )
    resolved_p_col = find_column(
        fieldnames, p_col, P_CANDIDATES, label, "real power", path
    )
    resolved_q_col = find_column(
        fieldnames, q_col, Q_CANDIDATES, label, "reactive power", path
    )
    resolved_v_col = find_column(
        fieldnames, v_col, V_CANDIDATES, label, "voltage", path
    )

    in_factor = TIME_FACTORS[time_unit_in]
    out_factor = TIME_FACTORS[time_unit_out]

    parsed_rows: list[tuple[float, float, float, float]] = []
    for row in rows:
        raw_time = parse_float(row[resolved_time_col], label, resolved_time_col, path)
        time_value = (raw_time * in_factor) / out_factor
        parsed_rows.append((
            time_value,
            parse_float(row[resolved_p_col], label, resolved_p_col, path),
            parse_float(row[resolved_q_col], label, resolved_q_col, path),
            parse_float(row[resolved_v_col], label, resolved_v_col, path),
        ))

    parsed_rows.sort(key=lambda values: values[0])

    return CaseSeries(
        label=label,
        path=path,
        time=[row[0] for row in parsed_rows],
        p=[row[1] for row in parsed_rows],
        q=[row[2] for row in parsed_rows],
        v=[row[3] for row in parsed_rows],
        time_col=resolved_time_col,
        p_col=resolved_p_col,
        q_col=resolved_q_col,
        v_col=resolved_v_col,
    )


def plot_cases(case_a: CaseSeries,
               case_b: CaseSeries,
               out_path: Path,
               time_unit_out: str,
               title: str,
               hold_final_a: bool,
               hold_final_b: bool) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)

    fig, axes = plt.subplots(2, 1, figsize=(11, 8), sharex=True)
    x_min = min(case_a.time[0], case_b.time[0])
    x_max = max(case_a.time[-1], case_b.time[-1])

    def plot_series(axis, case: CaseSeries, values: list[float], hold_final: bool, **kwargs) -> None:
        if hold_final:
            axis.plot([x_min, x_max], [values[-1], values[-1]], **kwargs)
        else:
            axis.plot(case.time, values, **kwargs)

    plot_series(
        axes[0],
        case_a,
        case_a.p,
        hold_final_a,
        **SERIES_STYLES["p"]["a"],
        label=f"{case_a.label} P",
    )
    plot_series(
        axes[0],
        case_b,
        case_b.p,
        hold_final_b,
        **SERIES_STYLES["p"]["b"],
        label=f"{case_b.label} P",
    )
    plot_series(
        axes[0],
        case_a,
        case_a.q,
        hold_final_a,
        **SERIES_STYLES["q"]["a"],
        label=f"{case_a.label} Q",
    )
    plot_series(
        axes[0],
        case_b,
        case_b.q,
        hold_final_b,
        **SERIES_STYLES["q"]["b"],
        label=f"{case_b.label} Q",
    )
    axes[0].set_ylabel("Power")
    axes[0].set_title("Total feeder power")
    axes[0].grid(True)
    axes[0].legend(ncol=2)

    plot_series(
        axes[1],
        case_a,
        case_a.v,
        hold_final_a,
        **SERIES_STYLES["v"]["a"],
        label=f"{case_a.label} Bus 2 |V|",
    )
    plot_series(
        axes[1],
        case_b,
        case_b.v,
        hold_final_b,
        **SERIES_STYLES["v"]["b"],
        label=f"{case_b.label} Bus 2 |V|",
    )
    axes[1].set_xlabel(f"Time ({time_unit_out})")
    axes[1].set_ylabel("Voltage (pu)")
    axes[1].set_title("Bus 2 voltage")
    axes[1].set_ylim(0.9, 1.0)
    axes[1].grid(True)
    axes[1].legend()

    fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def main() -> None:
    script_dir = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser(
        description="Overlay two transmission-distribution time-series cases on one figure."
    )
    parser.add_argument(
        "--csv-a",
        type=Path,
        default=script_dir / "build" / "tx_agg_bus2.csv",
        help="Path to the first CSV.",
    )
    parser.add_argument(
        "--csv-b",
        type=Path,
        required=True,
        help="Path to the second CSV.",
    )
    parser.add_argument(
        "--label-a",
        default="Case A",
        help="Legend label for the first CSV.",
    )
    parser.add_argument(
        "--label-b",
        default="Case B",
        help="Legend label for the second CSV.",
    )
    parser.add_argument("--time-col-a", help="Optional time column name for CSV A.")
    parser.add_argument("--p-col-a", help="Optional real power column name for CSV A.")
    parser.add_argument("--q-col-a", help="Optional reactive power column name for CSV A.")
    parser.add_argument("--v-col-a", help="Optional voltage column name for CSV A.")
    parser.add_argument("--state-col-a", help="Optional state/filter column name for CSV A.")
    parser.add_argument("--state-value-a", help="Optional state/filter value for CSV A.")
    parser.add_argument("--time-col-b", help="Optional time column name for CSV B.")
    parser.add_argument("--p-col-b", help="Optional real power column name for CSV B.")
    parser.add_argument("--q-col-b", help="Optional reactive power column name for CSV B.")
    parser.add_argument("--v-col-b", help="Optional voltage column name for CSV B.")
    parser.add_argument("--state-col-b", help="Optional state/filter column name for CSV B.")
    parser.add_argument("--state-value-b", help="Optional state/filter value for CSV B.")
    parser.add_argument(
        "--time-unit-a",
        choices=sorted(TIME_FACTORS),
        default="seconds",
        help="Time unit used by CSV A.",
    )
    parser.add_argument(
        "--time-unit-b",
        choices=sorted(TIME_FACTORS),
        default="seconds",
        help="Time unit used by CSV B.",
    )
    parser.add_argument(
        "--time-unit-out",
        choices=sorted(TIME_FACTORS),
        default="seconds",
        help="Time unit to use on the comparison plot.",
    )
    parser.add_argument(
        "--title",
        default="Transmission-Distribution Time-Series Comparison",
        help="Figure title.",
    )
    parser.add_argument(
        "--hold-final-a",
        action="store_true",
        help="Plot CSV A as a constant line using its final values across the full x-axis span.",
    )
    parser.add_argument(
        "--hold-final-b",
        action="store_true",
        help="Plot CSV B as a constant line using its final values across the full x-axis span.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=script_dir / "plots" / "tx_case_comparison.png",
        help="Output PNG path.",
    )
    args = parser.parse_args()

    case_a = load_case(
        path=args.csv_a,
        label=args.label_a,
        time_col=args.time_col_a,
        p_col=args.p_col_a,
        q_col=args.q_col_a,
        v_col=args.v_col_a,
        state_col=args.state_col_a,
        state_value=args.state_value_a,
        time_unit_in=args.time_unit_a,
        time_unit_out=args.time_unit_out,
    )
    case_b = load_case(
        path=args.csv_b,
        label=args.label_b,
        time_col=args.time_col_b,
        p_col=args.p_col_b,
        q_col=args.q_col_b,
        v_col=args.v_col_b,
        state_col=args.state_col_b,
        state_value=args.state_value_b,
        time_unit_in=args.time_unit_b,
        time_unit_out=args.time_unit_out,
    )

    print(
        f"[INFO] {case_a.label}: time={case_a.time_col}, P={case_a.p_col}, "
        f"Q={case_a.q_col}, V={case_a.v_col}"
    )
    print(
        f"[INFO] {case_b.label}: time={case_b.time_col}, P={case_b.p_col}, "
        f"Q={case_b.q_col}, V={case_b.v_col}"
    )

    plot_cases(
        case_a,
        case_b,
        args.out,
        args.time_unit_out,
        args.title,
        hold_final_a=args.hold_final_a,
        hold_final_b=args.hold_final_b,
    )
    print(f"[INFO] Wrote comparison plot to {args.out}")


if __name__ == "__main__":
    main()
