#!/usr/bin/env python3
"""Plot aggregated co-simulation CSV outputs."""

import argparse
from bisect import bisect_right
import cmath
import csv
import os
import math
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt


DIST_VOLTAGE_BASE_LN_V = 7199.558
DIST_BUS_NAME = "regxfmr_hvmv_sub_lsb"


def read_csv_rows(path: Path) -> list[dict[str, float]]:
    with path.open(newline="", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        rows = []
        extra_columns_warned = False
        for line_no, row in enumerate(reader, start=2):
            extra_fields = row.pop(None, None)
            if extra_fields is not None and not extra_columns_warned:
                print(
                    f"[WARN] Row {line_no} in {path} has extra CSV fields that "
                    "are not in the header. Ignoring the extra fields; this often "
                    "means an older output file was appended after the CSV format changed."
                )
                extra_columns_warned = True

            if any(value is None or value.strip() == "" for value in row.values()):
                print(
                    f"[WARN] Skipping incomplete CSV row {line_no} in {path}. "
                    "The co-simulation output may have been truncated."
                )
                continue
            try:
                rows.append({key: float(value) for key, value in row.items()})
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Failed to parse numeric row {line_no} in {path}: {row}") from exc
    if not rows:
        raise ValueError(f"No complete data rows found in {path}")
    return rows


def skip_reported_seconds(
    rows: list[dict[str, float]],
    skip_s: float,
    *,
    label: str,
    time_keys: tuple[str, ...] = ("time_s",),
) -> list[dict[str, float]]:
    if skip_s <= 0.0:
        return rows

    filtered = [row for row in rows if row["time_s"] + 1e-9 >= skip_s]
    if not filtered:
        raise ValueError(f"No {label} rows remain after skipping {skip_s} reported seconds")

    for row in filtered:
        for key in time_keys:
            if key in row:
                row[key] -= skip_s
    return filtered


def parse_recorder_timestamp(value: str) -> datetime:
    clean = value.strip()
    if " " in clean:
        clean = clean.rsplit(" ", 1)[0]
    return datetime.strptime(clean, "%Y-%m-%d %H:%M:%S")


def parse_complex_value(value: str) -> complex:
    return complex(value.strip().replace("J", "j"))


def read_distribution_voltage_rows(
    path: Path,
    startup_warmup_s: float = 0.0,
) -> list[dict[str, float]]:
    rows: list[dict[str, float]] = []
    t0 = None
    a = complex(-0.5, math.sqrt(3.0) / 2.0)
    a2 = a * a

    with path.open(encoding="utf-8", errors="replace") as recorder_file:
        bad_rows = 0
        for line_no, raw_line in enumerate(recorder_file, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue

            parts = [part.strip() for part in line.split(",")]
            if len(parts) < 4:
                bad_rows += 1
                print(
                    f"[WARN] Skipping malformed recorder row {line_no} in {path}. "
                    "The GridLAB-D recorder output may have been truncated."
                )
                continue

            try:
                timestamp = parse_recorder_timestamp(parts[0])
                va = parse_complex_value(parts[1])
                vb = parse_complex_value(parts[2])
                vc = parse_complex_value(parts[3])
            except ValueError:
                bad_rows += 1
                if bad_rows <= 5:
                    print(
                        f"[WARN] Skipping malformed recorder row {line_no} in {path}. "
                        "The GridLAB-D recorder output may have been truncated."
                    )
                continue
            if t0 is None:
                t0 = timestamp

            v_pos = (va + a * vb + a2 * vc) / 3.0
            rows.append(
                {
                    "time_s": (timestamp - t0).total_seconds(),
                    "t_granted": (timestamp - t0).total_seconds(),
                    "dist_bus": DIST_BUS_NAME,
                    "Va_real_V": va.real,
                    "Va_imag_V": va.imag,
                    "Vb_real_V": vb.real,
                    "Vb_imag_V": vb.imag,
                    "Vc_real_V": vc.real,
                    "Vc_imag_V": vc.imag,
                    "Va_mag_pu": abs(va) / DIST_VOLTAGE_BASE_LN_V,
                    "Vb_mag_pu": abs(vb) / DIST_VOLTAGE_BASE_LN_V,
                    "Vc_mag_pu": abs(vc) / DIST_VOLTAGE_BASE_LN_V,
                    "va_pu": abs(va) / DIST_VOLTAGE_BASE_LN_V,
                    "vb_pu": abs(vb) / DIST_VOLTAGE_BASE_LN_V,
                    "vc_pu": abs(vc) / DIST_VOLTAGE_BASE_LN_V,
                    "V_pos_real_pu": v_pos.real / DIST_VOLTAGE_BASE_LN_V,
                    "V_pos_imag_pu": v_pos.imag / DIST_VOLTAGE_BASE_LN_V,
                    "V_pos_mag_pu": abs(v_pos) / DIST_VOLTAGE_BASE_LN_V,
                    "V_pos_ang_deg": math.degrees(cmath.phase(v_pos)),
                    "V_avg_mag_pu": (abs(va) + abs(vb) + abs(vc))
                    / (3.0 * DIST_VOLTAGE_BASE_LN_V),
                    "vavg_pu": (abs(va) + abs(vb) + abs(vc))
                    / (3.0 * DIST_VOLTAGE_BASE_LN_V),
                }
            )

    if not rows:
        raise ValueError(f"No data rows found in {path}")

    if startup_warmup_s > 0.0:
        rows = [row for row in rows if row["time_s"] + 1e-9 >= startup_warmup_s]
        if not rows:
            raise ValueError(
                f"No distribution rows remain in {path} after applying "
                f"startup warmup of {startup_warmup_s} s"
            )
        for row in rows:
            row["time_s"] -= startup_warmup_s
            row["t_granted"] -= startup_warmup_s
    return rows


def write_distribution_voltage_csv(rows: list[dict[str, float]], out_path: Path) -> None:
    fieldnames = [
        "t_granted",
        "dist_bus",
        "source_v_pu",
        "source_ang_deg",
        "vavg_pu",
        "va_pu",
        "vb_pu",
        "vc_pu",
        "time_s",
        "Va_real_V",
        "Va_imag_V",
        "Vb_real_V",
        "Vb_imag_V",
        "Vc_real_V",
        "Vc_imag_V",
        "Va_mag_pu",
        "Vb_mag_pu",
        "Vc_mag_pu",
        "V_pos_real_pu",
        "V_pos_imag_pu",
        "V_pos_mag_pu",
        "V_pos_ang_deg",
        "V_avg_mag_pu",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def print_distribution_voltage_summary(rows: list[dict[str, float]], path: Path) -> None:
    vavg = [row["vavg_pu"] for row in rows]
    first = rows[0]
    last = rows[-1]
    print(
        f"[INFO] Distribution voltage source: {path} "
        f"({len(rows)} samples, {rows[-1]['time_s']:.0f} s, bus={last['dist_bus']})"
    )
    print(
        "[INFO] Distribution low-side average |V| (pu): "
        f"initial={first['vavg_pu']:.6f} "
        f"final={last['vavg_pu']:.6f} "
        f"min={min(vavg):.6f} "
        f"max={max(vavg):.6f}"
    )
    print(
        "[INFO] Final distribution phase |V| (pu): "
        f"Va={last['va_pu']:.6f} "
        f"Vb={last['vb_pu']:.6f} "
        f"Vc={last['vc_pu']:.6f}"
    )


def interpolate_tx_series(
    tx_rows: list[dict[str, float]],
    tx_times: list[float],
    target_time_s: float,
    column: str,
) -> float:
    idx = bisect_right(tx_times, target_time_s)
    if idx <= 0:
        return tx_rows[0][column]
    if idx >= len(tx_rows):
        return tx_rows[-1][column]

    left = tx_rows[idx - 1]
    right = tx_rows[idx]
    t0 = left["time_s"]
    t1 = right["time_s"]
    if abs(t1 - t0) < 1e-12:
        return left[column]
    ratio = (target_time_s - t0) / (t1 - t0)
    return left[column] + ratio * (right[column] - left[column])


def attach_source_voltage(dist_rows: list[dict[str, float]], tx_rows: list[dict[str, float]]) -> None:
    tx_times = [row["time_s"] for row in tx_rows]
    for row in dist_rows:
        row["source_v_pu"] = interpolate_tx_series(
            tx_rows,
            tx_times,
            row["time_s"],
            "bus2_V_mag_pu",
        )
        row["source_ang_deg"] = interpolate_tx_series(
            tx_rows,
            tx_times,
            row["time_s"],
            "bus2_V_ang_deg",
        )


def plot_time_series(
    tx_rows: list[dict[str, float]],
    out_path: Path,
    dist_rows: list[dict[str, float]] | None = None,
) -> None:
    tx_time_s = [row["time_s"] for row in tx_rows]
    tx_time = [t / 3600 for t in tx_time_s]
    p_total = [row["S_total_real_pu"] for row in tx_rows]
    q_total = [row["S_total_imag_pu"] for row in tx_rows]
    v_bus2 = [row["bus2_V_mag_pu"] for row in tx_rows]

    fig, axes = plt.subplots(
        3 if dist_rows else 2,
        1,
        figsize=(10, 9 if dist_rows else 7),
        sharex=False,
    )

    axes[0].plot(tx_time, p_total, label="P_total (pu)", linewidth=2)
    axes[0].plot(tx_time, q_total, label="Q_total (pu)", linewidth=2)
    axes[0].set_ylabel("Total Load (pu)")
    axes[0].set_title("Aggregated feeder load")
    axes[0].grid(True)
    axes[0].legend()

    axes[1].plot(tx_time, v_bus2, color="tab:green", label="Bus 2 |V|", linewidth=2)
    axes[1].set_xlabel("Time (hours)")
    axes[1].set_ylabel("Bus 2 |V| (pu)")
    axes[1].set_ylim(0.9, 1.0)
    axes[1].set_title("Transmission bus 2 voltage")
    axes[1].grid(True)
    axes[1].legend()

    if dist_rows:
        dist_time = [row["time_s"] / 3600 for row in dist_rows]
        dist_v_pos = [row["V_pos_mag_pu"] for row in dist_rows]
        dist_v_avg = [row["vavg_pu"] for row in dist_rows]
        dist_va = [row["va_pu"] for row in dist_rows]
        dist_vb = [row["vb_pu"] for row in dist_rows]
        dist_vc = [row["vc_pu"] for row in dist_rows]

        axes[2].plot(
            dist_time,
            dist_v_avg,
            color="tab:orange",
            label=f"{DIST_BUS_NAME} average |V|",
            linewidth=2,
        )
        axes[2].plot(
            dist_time,
            dist_v_pos,
            color="tab:brown",
            linestyle="--",
            label="Positive-sequence |V1|",
            linewidth=1.5,
        )
        axes[2].plot(
            dist_time,
            dist_va,
            color="tab:blue",
            alpha=0.85,
            label="Phase A |V|",
            linewidth=1.2,
        )
        axes[2].plot(
            dist_time,
            dist_vb,
            color="tab:red",
            alpha=0.85,
            label="Phase B |V|",
            linewidth=1.2,
        )
        axes[2].plot(
            dist_time,
            dist_vc,
            color="tab:purple",
            alpha=0.85,
            label="Phase C |V|",
            linewidth=1.2,
        )
        axes[2].set_xlabel("Time (hours)")
        axes[2].set_ylabel("Low-side |V| (pu)")
        axes[2].set_title("Distribution low-side voltage")
        axes[2].set_ylim(0.90, 0.95)
        axes[2].grid(True)
        axes[2].legend()

    fig.suptitle("GridPACK-GridLAB-D Co-simulation: Load and Voltage vs Time", fontsize=14)
    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def plot_distribution_bus_voltage(rows: list[dict[str, float]], out_path: Path) -> None:
    time_s = [row["time_s"] for row in rows]
    use_hours = (max(time_s) - min(time_s)) >= 3600.0 if len(time_s) >= 2 else False
    time = [t / 3600.0 for t in time_s] if use_hours else time_s
    xlabel = "Time (hours)" if use_hours else "Time (s)"
    vavg = [row["vavg_pu"] for row in rows]

    fig, ax = plt.subplots(figsize=(8.5, 4.5))
    ax.plot(time, vavg, color="tab:green", linewidth=2, label=f"{DIST_BUS_NAME} |V|")
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Voltage magnitude |V| (pu)")
    ax.set_title(f"Distribution bus {DIST_BUS_NAME} voltage")
    ax.grid(True)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def plot_bus_profile(rows: list[dict[str, float]], out_path: Path) -> None:
    bus_numbers = [int(row["Original Bus Number"]) for row in rows]
    v_mag = [row["Voltage Magnitude (pu)"] for row in rows]

    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.plot(bus_numbers, v_mag, marker="o", markersize=3, linewidth=1.5)

    if 2 in bus_numbers:
        bus2_idx = bus_numbers.index(2)
        ax.scatter(
            [bus_numbers[bus2_idx]],
            [v_mag[bus2_idx]],
            color="tab:red",
            s=50,
            zorder=3,
            label=f"Bus 2 = {v_mag[bus2_idx]:.6f} pu",
        )
        ax.legend()

    v_min = min(v_mag)
    v_max = max(v_mag)
    margin = max(0.005, (v_max - v_min) * 0.1)
    ax.set_ylim(v_min - margin, v_max + margin)
    ax.set_xlabel("Bus number")
    ax.set_ylabel("Voltage magnitude (pu)")
    ax.set_title("Final transmission voltage profile")
    ax.grid(True)
    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def main() -> None:
    script_dir = Path(__file__).resolve().parent
    default_out_dir = script_dir / "plots"
    default_dist_voltage_csv = script_dir.parent / "sub_voltage.csv"

    parser = argparse.ArgumentParser(description="Plot aggregated co-simulation CSV outputs.")
    parser.add_argument(
        "--time_csv",
        type=Path,
        default=script_dir / "build" / "tx_agg_bus2.csv",
        help="Path to the aggregated transmission time-series CSV.",
    )
    parser.add_argument(
        "--voltage_csv",
        type=Path,
        default=script_dir / "build" / "tx_bus_voltages_agg.csv",
        help="Path to the final transmission voltage CSV.",
    )
    parser.add_argument(
        "--dist_voltage_csv",
        type=Path,
        default=default_dist_voltage_csv if default_dist_voltage_csv.exists() else None,
        help="Optional GridLAB-D distribution voltage recorder CSV (for example, sub_voltage.csv).",
    )
    parser.add_argument(
        "--out_dir",
        type=Path,
        default=default_out_dir,
        help="Directory where PNG and summary CSV files will be written.",
    )
    parser.add_argument(
        "--startup_warmup_s",
        type=float,
        default=float(os.environ.get("TX_STARTUP_WARMUP", "0")),
        help="Warmup duration in seconds to exclude from reported distribution recorder data.",
    )
    parser.add_argument(
        "--post_coupling_settle_s",
        type=float,
        default=0.0,
        help=(
            "Additional reported seconds to skip from both transmission and distribution "
            "series when replotting an existing run that still includes handoff settling."
        ),
    )
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)

    tx_rows = read_csv_rows(args.time_csv)
    tx_rows = skip_reported_seconds(
        tx_rows,
        max(0.0, args.post_coupling_settle_s),
        label="transmission",
    )
    voltage_rows = read_csv_rows(args.voltage_csv)

    dist_rows = None
    if args.dist_voltage_csv is not None:
        if not args.dist_voltage_csv.exists():
            raise FileNotFoundError(
                f"Distribution voltage CSV not found: {args.dist_voltage_csv}"
            )
        dist_rows = read_distribution_voltage_rows(
            args.dist_voltage_csv,
            startup_warmup_s=max(0.0, args.startup_warmup_s),
        )
        dist_rows = skip_reported_seconds(
            dist_rows,
            max(0.0, args.post_coupling_settle_s),
            label="distribution",
            time_keys=("time_s", "t_granted"),
        )
        attach_source_voltage(dist_rows, tx_rows)
        dist_csv_out = args.out_dir / "dist_voltage_summary.csv"
        write_distribution_voltage_csv(dist_rows, dist_csv_out)
        if args.startup_warmup_s > 0.0:
            print(
                f"[INFO] Reporting distribution voltage after a startup warmup of "
                f"{args.startup_warmup_s:.0f} s"
            )
        print_distribution_voltage_summary(dist_rows, args.dist_voltage_csv)
        print(f"[INFO] Wrote distribution voltage summary CSV to {dist_csv_out}")
        plot_distribution_bus_voltage(
            dist_rows,
            args.out_dir / "dist_bus_voltage_vs_time.png",
        )

    plot_time_series(tx_rows, args.out_dir / "tx_agg_bus2_timeseries.png", dist_rows)
    plot_bus_profile(voltage_rows, args.out_dir / "tx_bus_voltages_agg.png")


if __name__ == "__main__":
    main()
