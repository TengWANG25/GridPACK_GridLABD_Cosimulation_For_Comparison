#!/usr/bin/env python3
"""Overlay two distribution-side voltage time series with highlighted averages."""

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
    "t_granted",
    "time_s",
    "time",
    "t",
    "Time",
    "hour",
    "hours",
]
AVG_VOLTAGE_CANDIDATES = [
    "vavg_pu",
    "V_avg_mag_pu",
    "V_pos_mag_pu",
]
PHASE_A_CANDIDATES = [
    "va_pu",
    "Va_mag_pu",
]
PHASE_B_CANDIDATES = [
    "vb_pu",
    "Vb_mag_pu",
]
PHASE_C_CANDIDATES = [
    "vc_pu",
    "Vc_mag_pu",
]
BUS_CANDIDATES = [
    "dist_bus",
    "bus",
    "name",
]

AVG_STYLES = {
    "a": {"color": "#009E73", "linewidth": 3.2, "linestyle": "-", "alpha": 1.0, "zorder": 4},
    "b": {"color": "#000000", "linewidth": 3.2, "linestyle": "--", "alpha": 1.0, "zorder": 4},
}
PHASE_STYLES = {
    "va": {"color": "#0072B2", "linewidth": 1.2, "alpha": 0.45},
    "vb": {"color": "#D55E00", "linewidth": 1.2, "alpha": 0.45},
    "vc": {"color": "#7B3294", "linewidth": 1.2, "alpha": 0.45},
}
CASE_LINESTYLES = {
    "a": "-",
    "b": "--",
}


@dataclass
class CaseSeries:
    label: str
    path: Path
    time: list[float]
    vavg: list[float]
    va: list[float]
    vb: list[float]
    vc: list[float]
    time_col: str
    vavg_col: str
    va_col: str
    vb_col: str
    vc_col: str
    bus_name: str | None
    auto_filter_note: str | None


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


def find_column(
    fieldnames: list[str],
    explicit: str | None,
    candidates: list[str],
    series_name: str,
    quantity: str,
    path: Path,
) -> str:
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


def maybe_auto_filter_next_step(
    rows: list[dict[str, str]],
    fieldnames: list[str],
) -> tuple[list[dict[str, str]], str | None]:
    if "state" not in fieldnames:
        return rows, None

    next_step_rows = [row for row in rows if row.get("state") == "NEXT_STEP"]
    if not next_step_rows:
        return rows, None

    return next_step_rows, f"auto-filtered state=NEXT_STEP ({len(rows)} -> {len(next_step_rows)} rows)"


def load_case(
    path: Path,
    label: str,
    time_col: str | None,
    vavg_col: str | None,
    va_col: str | None,
    vb_col: str | None,
    vc_col: str | None,
    state_col: str | None,
    state_value: str | None,
    time_unit_in: str,
    time_unit_out: str,
) -> CaseSeries:
    rows, fieldnames = read_csv_rows(path)
    auto_filter_note = None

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
    else:
        rows, auto_filter_note = maybe_auto_filter_next_step(rows, fieldnames)

    resolved_time_col = find_column(fieldnames, time_col, TIME_CANDIDATES, label, "time", path)
    resolved_vavg_col = find_column(
        fieldnames, vavg_col, AVG_VOLTAGE_CANDIDATES, label, "average voltage", path
    )
    resolved_va_col = find_column(fieldnames, va_col, PHASE_A_CANDIDATES, label, "phase A voltage", path)
    resolved_vb_col = find_column(fieldnames, vb_col, PHASE_B_CANDIDATES, label, "phase B voltage", path)
    resolved_vc_col = find_column(fieldnames, vc_col, PHASE_C_CANDIDATES, label, "phase C voltage", path)

    resolved_bus_col = None
    for candidate in BUS_CANDIDATES:
        if candidate in fieldnames:
            resolved_bus_col = candidate
            break

    in_factor = TIME_FACTORS[time_unit_in]
    out_factor = TIME_FACTORS[time_unit_out]

    parsed_rows: list[tuple[float, float, float, float, float]] = []
    bus_names: set[str] = set()
    for row in rows:
        raw_time = parse_float(row[resolved_time_col], label, resolved_time_col, path)
        time_value = (raw_time * in_factor) / out_factor
        parsed_rows.append(
            (
                time_value,
                parse_float(row[resolved_vavg_col], label, resolved_vavg_col, path),
                parse_float(row[resolved_va_col], label, resolved_va_col, path),
                parse_float(row[resolved_vb_col], label, resolved_vb_col, path),
                parse_float(row[resolved_vc_col], label, resolved_vc_col, path),
            )
        )
        if resolved_bus_col:
            bus_name = row.get(resolved_bus_col, "").strip()
            if bus_name:
                bus_names.add(bus_name)

    parsed_rows.sort(key=lambda values: values[0])

    bus_name = None
    if len(bus_names) == 1:
        bus_name = next(iter(bus_names))
    elif len(bus_names) > 1:
        bus_name = "multiple buses"

    return CaseSeries(
        label=label,
        path=path,
        time=[row[0] for row in parsed_rows],
        vavg=[row[1] for row in parsed_rows],
        va=[row[2] for row in parsed_rows],
        vb=[row[3] for row in parsed_rows],
        vc=[row[4] for row in parsed_rows],
        time_col=resolved_time_col,
        vavg_col=resolved_vavg_col,
        va_col=resolved_va_col,
        vb_col=resolved_vb_col,
        vc_col=resolved_vc_col,
        bus_name=bus_name,
        auto_filter_note=auto_filter_note,
    )


def plot_cases(
    case_a: CaseSeries,
    case_b: CaseSeries,
    out_path: Path,
    time_unit_out: str,
    title: str,
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(11, 6.5))

    phase_series = [
        ("va", case_a.va, case_b.va, "Phase A"),
        ("vb", case_a.vb, case_b.vb, "Phase B"),
        ("vc", case_a.vc, case_b.vc, "Phase C"),
    ]

    for quantity, values_a, values_b, phase_label in phase_series:
        ax.plot(
            case_a.time,
            values_a,
            color=PHASE_STYLES[quantity]["color"],
            linewidth=PHASE_STYLES[quantity]["linewidth"],
            alpha=PHASE_STYLES[quantity]["alpha"],
            linestyle=CASE_LINESTYLES["a"],
            label=f"{case_a.label} {phase_label} |V|",
            zorder=2,
        )
        ax.plot(
            case_b.time,
            values_b,
            color=PHASE_STYLES[quantity]["color"],
            linewidth=PHASE_STYLES[quantity]["linewidth"],
            alpha=PHASE_STYLES[quantity]["alpha"],
            linestyle=CASE_LINESTYLES["b"],
            label=f"{case_b.label} {phase_label} |V|",
            zorder=2,
        )

    ax.plot(
        case_a.time,
        case_a.vavg,
        **AVG_STYLES["a"],
        label=f"{case_a.label} Average |V|",
    )
    ax.plot(
        case_b.time,
        case_b.vavg,
        **AVG_STYLES["b"],
        label=f"{case_b.label} Average |V|",
    )

    bus_label = case_a.bus_name or case_b.bus_name or "distribution bus"
    ax.set_xlabel(f"Time ({time_unit_out})")
    ax.set_ylabel("Voltage magnitude |V| (pu)")
    ax.set_title(f"Distribution bus {bus_label} voltage")
    ax.grid(True)
    ax.set_ylim(0.90, 0.95)
    ax.legend(ncol=2)

    fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def main() -> None:
    script_dir = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser(
        description="Overlay two distribution-side voltage time series on one figure."
    )
    parser.add_argument(
        "--csv-a",
        type=Path,
        default=script_dir / "build" / "dist_voltage_summary.csv",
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
        default="GridPACK-GridLAB-D",
        help="Legend label for the first CSV.",
    )
    parser.add_argument(
        "--label-b",
        default="ANDES-OpenDSS",
        help="Legend label for the second CSV.",
    )
    parser.add_argument("--time-col-a", help="Optional time column name for CSV A.")
    parser.add_argument("--time-col-b", help="Optional time column name for CSV B.")
    parser.add_argument("--v-col-a", help="Optional average-voltage column name for CSV A.")
    parser.add_argument("--v-col-b", help="Optional average-voltage column name for CSV B.")
    parser.add_argument("--va-col-a", help="Optional phase-A voltage column name for CSV A.")
    parser.add_argument("--va-col-b", help="Optional phase-A voltage column name for CSV B.")
    parser.add_argument("--vb-col-a", help="Optional phase-B voltage column name for CSV A.")
    parser.add_argument("--vb-col-b", help="Optional phase-B voltage column name for CSV B.")
    parser.add_argument("--vc-col-a", help="Optional phase-C voltage column name for CSV A.")
    parser.add_argument("--vc-col-b", help="Optional phase-C voltage column name for CSV B.")
    parser.add_argument("--state-col-a", help="Optional state/filter column name for CSV A.")
    parser.add_argument("--state-value-a", help="Optional state/filter value for CSV A.")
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
        default="hours",
        help="Time unit to use on the comparison plot.",
    )
    parser.add_argument(
        "--title",
        default="Distribution-Side Voltage Comparison",
        help="Figure title.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=script_dir / "plots" / "gridpack_vs_andes_dist_voltage.png",
        help="Output PNG path.",
    )
    args = parser.parse_args()

    case_a = load_case(
        path=args.csv_a,
        label=args.label_a,
        time_col=args.time_col_a,
        vavg_col=args.v_col_a,
        va_col=args.va_col_a,
        vb_col=args.vb_col_a,
        vc_col=args.vc_col_a,
        state_col=args.state_col_a,
        state_value=args.state_value_a,
        time_unit_in=args.time_unit_a,
        time_unit_out=args.time_unit_out,
    )
    case_b = load_case(
        path=args.csv_b,
        label=args.label_b,
        time_col=args.time_col_b,
        vavg_col=args.v_col_b,
        va_col=args.va_col_b,
        vb_col=args.vb_col_b,
        vc_col=args.vc_col_b,
        state_col=args.state_col_b,
        state_value=args.state_value_b,
        time_unit_in=args.time_unit_b,
        time_unit_out=args.time_unit_out,
    )

    print(
        f"[INFO] {case_a.label}: time={case_a.time_col}, Vavg={case_a.vavg_col}, "
        f"Va={case_a.va_col}, Vb={case_a.vb_col}, Vc={case_a.vc_col}, "
        f"bus={case_a.bus_name or 'n/a'}"
    )
    if case_a.auto_filter_note:
        print(f"[INFO] {case_a.label}: {case_a.auto_filter_note}")

    print(
        f"[INFO] {case_b.label}: time={case_b.time_col}, Vavg={case_b.vavg_col}, "
        f"Va={case_b.va_col}, Vb={case_b.vb_col}, Vc={case_b.vc_col}, "
        f"bus={case_b.bus_name or 'n/a'}"
    )
    if case_b.auto_filter_note:
        print(f"[INFO] {case_b.label}: {case_b.auto_filter_note}")

    plot_cases(
        case_a=case_a,
        case_b=case_b,
        out_path=args.out,
        time_unit_out=args.time_unit_out,
        title=args.title,
    )
    print(f"[INFO] Wrote distribution comparison plot to {args.out}")


if __name__ == "__main__":
    main()
