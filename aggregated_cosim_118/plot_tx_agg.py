#!/usr/bin/env python3
"""Plot aggregated co-simulation CSV outputs."""

import argparse
import csv
from pathlib import Path

import matplotlib.pyplot as plt


def read_csv_rows(path: Path) -> list[dict[str, float]]:
    with path.open(newline="", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        rows = []
        for row in reader:
            rows.append({key: float(value) for key, value in row.items()})
    if not rows:
        raise ValueError(f"No data rows found in {path}")
    return rows


def plot_time_series(rows: list[dict[str, float]], out_path: Path) -> None:
    time_s = [row["time_s"] for row in rows]
    time = [t / 3600 for t in time_s]  # convert to hours
    p_total = [row["S_total_real_pu"] for row in rows]
    q_total = [row["S_total_imag_pu"] for row in rows]
    v_bus2 = [row["bus2_V_mag_pu"] for row in rows]

    fig, axes = plt.subplots(2, 1, figsize=(10, 7), sharex=True)

    axes[0].plot(time, p_total, label="P_total (pu)", linewidth=2)
    axes[0].plot(time, q_total, label="Q_total (pu)", linewidth=2)
    axes[0].set_ylabel("Total Load (pu)")
    axes[0].set_title("Aggregated feeder load")
    axes[0].grid(True)
    axes[0].legend()

    axes[1].plot(time, v_bus2, color="tab:green", label="Bus 2 |V|", linewidth=2)
    # axes[1].axhline(v_bus2[0], color="tab:gray", linestyle="--", linewidth=1, label="Initial |V|")
    axes[1].set_xlabel("Time (hours)")
    axes[1].set_ylabel("Bus 2 |V| (pu)")
    axes[1].set_title("Transmission bus 2 voltage")
    axes[1].grid(True)
    axes[1].legend()

    fig.suptitle("GridPACK-GridLABD Co-simulation: Load and Voltage vs Time", fontsize=14)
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

    parser = argparse.ArgumentParser(description="Plot aggregated co-simulation CSV outputs.")
    parser.add_argument(
        "--time_csv",
        type=Path,
        default=script_dir / "build" / "tx_agg_bus2.csv",
        help="Path to the aggregated time-series CSV.",
    )
    parser.add_argument(
        "--voltage_csv",
        type=Path,
        default=script_dir / "build" / "tx_bus_voltages_agg.csv",
        help="Path to the final transmission voltage CSV.",
    )
    parser.add_argument(
        "--out_dir",
        type=Path,
        default=default_out_dir,
        help="Directory where PNG files will be written.",
    )
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)

    time_rows = read_csv_rows(args.time_csv)
    voltage_rows = read_csv_rows(args.voltage_csv)

    plot_time_series(time_rows, args.out_dir / "tx_agg_bus2_timeseries.png")
    plot_bus_profile(voltage_rows, args.out_dir / "tx_bus_voltages_agg.png")


if __name__ == "__main__":
    main()
