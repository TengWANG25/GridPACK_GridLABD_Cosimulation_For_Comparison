#!/usr/bin/env python3
"""plot_gpk_118.py

Parse and plot GridPACK/GridLAB-D co-simulation log exported as gpk_118.csv (log-style).

This script:
  1) Parses time blocks and complex three-phase S (Sa,Sb,Sc) and V (Va,Vb,Vc)
  2) Computes:
       - three-phase voltage magnitudes
       - aggregated voltage: positive-sequence magnitude |V1| and average magnitude
       - three-phase P/Q and aggregated P_total/Q_total
  3) Produces 4 figures and saves them as PNGs
  4) Writes a clean numeric CSV (default: gpk_118_parsed.csv)

Usage:
  python plot_gpk_118.py --in gpk_118.csv --out_csv gpk_118_parsed.csv --out_dir plots

Notes:
  - Input file is NOT a standard CSV table. It is a 1-column log-like text file.
  - Complex values appear like: Sa: (re,im) ... Va: (re,im)
"""

import argparse
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from plot_gld_debug import plot_voltage, read_gld_recorder_csv


TIME_RE = re.compile(r"Time\s*\(s\)\s*:\s*([0-9]+(?:\.[0-9]+)?)")
# Matches: Sa: (0.0415448,0.00586483)
PAIR_RE = re.compile(r"([SV][abc])\s*:\s*\(\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*\)")


def parse_loglike_csv(path: Path) -> pd.DataFrame:
    """Parse a log-like CSV/text file into a structured DataFrame."""
    text = path.read_text(encoding="utf-8", errors="ignore")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    records = []
    cur = {"t": None}

    def flush(cur_dict):
        need = ["Sa", "Sb", "Sc", "Va", "Vb", "Vc"]
        if cur_dict.get("t") is not None and all(k in cur_dict for k in need):
            records.append(cur_dict.copy())

    for ln in lines:
        tm = TIME_RE.search(ln)
        if tm:
            flush(cur)
            cur = {"t": float(tm.group(1))}
            continue

        for m in PAIR_RE.finditer(ln):
            key = m.group(1)  # Sa,Sb,Sc,Va,Vb,Vc
            re_part = float(m.group(2))
            im_part = float(m.group(3))
            cur[key] = complex(re_part, im_part)

    flush(cur)

    df = pd.DataFrame(records)
    if df.empty:
        raise ValueError(
            f"No records parsed from {path}. "
            "Check that the file contains 'Time (s):' lines and '(re,im)' complex pairs."
        )
    return df.sort_values("t").reset_index(drop=True)


def add_derived_quantities(df: pd.DataFrame) -> pd.DataFrame:
    """Add magnitudes, positive-sequence voltage, and aggregated P/Q."""
    out = df.copy()

    # Voltage magnitudes
    out["Va_mag"] = np.abs(out["Va"])
    out["Vb_mag"] = np.abs(out["Vb"])
    out["Vc_mag"] = np.abs(out["Vc"])

    # Aggregated voltage definitions
    # Positive-sequence: V1 = (Va + a*Vb + a^2*Vc) / 3
    a = complex(-0.5, math.sqrt(3) / 2)  # e^{j120}
    a2 = a * a
    out["V_pos"] = (out["Va"] + a * out["Vb"] + a2 * out["Vc"]) / 3.0
    out["V_pos_mag"] = np.abs(out["V_pos"])

    # Simple average of magnitudes
    out["V_avg_mag"] = (out["Va_mag"] + out["Vb_mag"] + out["Vc_mag"]) / 3.0

    # Power aggregation
    out["S_total"] = out["Sa"] + out["Sb"] + out["Sc"]
    out["Pa"] = np.real(out["Sa"])
    out["Pb"] = np.real(out["Sb"])
    out["Pc"] = np.real(out["Sc"])
    out["Qa"] = np.imag(out["Sa"])
    out["Qb"] = np.imag(out["Sb"])
    out["Qc"] = np.imag(out["Sc"])
    out["P_total"] = np.real(out["S_total"])
    out["Q_total"] = np.imag(out["S_total"])

    return out


def save_plots(df: pd.DataFrame, out_dir: Path, show: bool = False) -> None:
    """Create and save the requested plots as PNGs."""
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1) Three-phase voltage magnitudes
    plt.figure()
    plt.plot(df["t"], df["Va_mag"], label="|Va|")
    plt.plot(df["t"], df["Vb_mag"], label="|Vb|")
    plt.plot(df["t"], df["Vc_mag"], label="|Vc|")
    plt.ylim(0.8, 0.99)  # Zoom in around nominal voltage
    plt.xlabel("Time (s)")
    plt.ylabel("Voltage magnitude (p.u.)")
    plt.title("Three-phase voltage magnitude vs time")
    plt.legend()
    plt.grid(True)
    plt.tight_layout()
    plt.savefig(out_dir / "voltage_3ph_magnitude.png", dpi=200)

    # 2) Aggregated voltage
    plt.figure()
    plt.plot(df["t"], df["V_pos_mag"], label="|V1| (positive-sequence)")
    plt.plot(df["t"], df["V_avg_mag"], "--", label="Average(|Va|,|Vb|,|Vc|)")
    plt.ylim(0.8, 0.99)  # Zoom in around nominal voltage
    plt.xlabel("Time (s)")
    plt.ylabel("Aggregated voltage (p.u.)")
    plt.title("Aggregated voltage vs time")
    plt.legend()
    plt.grid(True)
    plt.tight_layout()
    plt.savefig(out_dir / "voltage_aggregated.png", dpi=200)

    # 3) Active power per phase + total
    plt.figure()
    plt.plot(df["t"], df["Pa"], label="Pa")
    plt.plot(df["t"], df["Pb"], label="Pb")
    plt.plot(df["t"], df["Pc"], label="Pc")
    plt.plot(df["t"], df["P_total"], label="P_total", linewidth=2)
    plt.xlabel("Time (s)")
    plt.ylabel("Active Power")
    plt.title("Three-phase active power and aggregated active power vs time")
    plt.legend()
    plt.grid(True)
    plt.tight_layout()
    plt.savefig(out_dir / "power_active_3ph_and_total.png", dpi=200)

    # 4) Reactive power per phase + total
    plt.figure()
    plt.plot(df["t"], df["Qa"], label="Qa")
    plt.plot(df["t"], df["Qb"], label="Qb")
    plt.plot(df["t"], df["Qc"], label="Qc")
    plt.plot(df["t"], df["Q_total"], label="Q_total", linewidth=2)
    plt.xlabel("Time (s)")
    plt.ylabel("Reactive Power (p.u.)")
    plt.title("Three-phase reactive power and aggregated reactive power vs time")
    plt.legend()
    plt.grid(True)
    plt.tight_layout()
    plt.savefig(out_dir / "power_reactive_3ph_and_total.png", dpi=200)

    # 5) Power versus aggregated voltage (dual y-axis for visibility)
    fig, ax1 = plt.subplots()
    ax1.plot(df["t"], df["Q_total"], label="Q_total", color="tab:blue")
    ax1.plot(df["t"], df["P_total"], label="P_total", color="tab:orange")
    ax1.set_xlabel("Time (s)")
    ax1.set_ylabel("Power (p.u.)")
    ax1.grid(True)

    ax2 = ax1.twinx()
    ax2.plot(df["t"], df["V_pos_mag"], label="V_pos_mag", color="tab:green")
    ax2.set_ylim(0.8, 0.99)  # Zoom in around nominal voltage
    ax2.set_ylabel("Voltage (p.u.)")

    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="best")
    plt.title("Power vs aggregated voltage")
    plt.tight_layout()
    plt.savefig(out_dir / "power_vs_aggregated_voltage.png", dpi=200)

    # 6) Voltage deviation to expose small dynamics clearly
    plt.figure()
    v_ref = df["V_pos_mag"].iloc[0]
    v_dev_mpu = (df["V_pos_mag"] - v_ref) * 1000.0  # milli-p.u.
    plt.plot(df["t"], v_dev_mpu, label="V_pos deviation")
    plt.xlabel("Time (s)")
    plt.ylabel("Voltage deviation (milli-p.u.)")
    plt.title("Aggregated voltage deviation from t=1")
    plt.grid(True)
    plt.legend()
    plt.tight_layout()
    plt.savefig(out_dir / "voltage_deviation_mpu.png", dpi=200)

    # 7) Active and reactive power
    plt.figure()
    fig, axs = plt.subplots(2, 1, figsize=(10, 4)) # 1 row, 2 columns
    axs[0].plot(df["t"], df["Qa"], label="Qa")
    axs[0].plot(df["t"], df["Qb"], label="Qb")
    axs[0].plot(df["t"], df["Qc"], label="Qc")
    axs[0].plot(df["t"], df["Q_total"], label="Q_total", linewidth=2)
    axs[0].set_xlabel("Time (s)")
    axs[0].set_ylabel("Reactive Power (p.u.)")
    axs[0].set_title("Reactive power vs time")
    axs[0].legend()
    axs[0].grid(True)

    axs[1].plot(df["t"], df["Pa"], label="Pa")
    axs[1].plot(df["t"], df["Pb"], label="Pb")
    axs[1].plot(df["t"], df["Pc"], label="Pc")
    axs[1].plot(df["t"], df["P_total"], label="P_total", linewidth=2)


    axs[1].set_xlabel("Time (s)")
    axs[1].set_ylabel("Power (p.u.)")
    axs[1].set_title("Active power vs time")
    axs[1].legend()
    axs[1].grid(True)
    plt.tight_layout()
    plt.savefig(out_dir / "power_active_and_reactive_3ph.png", dpi=200)  
    
    if show:
        plt.show()
    else:
        plt.close("all")


def save_distribution_voltage_plot(path: Path, out_dir: Path) -> None:
    """Read a distribution-side recorder CSV and save voltage plots."""
    df = read_gld_recorder_csv(path)
    plot_voltage(df, out_dir, path.stem)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="in_path", required=True, help="Input log-like CSV/text file (e.g., gpk_118.csv)")
    ap.add_argument("--out_csv", default="gpk_118_parsed.csv", help="Output parsed numeric CSV")
    ap.add_argument("--out_dir", default="plots", help="Directory to save plots (PNGs)")
    ap.add_argument(
        "--dist-voltage",
        "--distribution-voltage",
        dest="dist_voltage",
        default=None,
        help="Optional distribution-side voltage CSV (e.g., sub_voltage.csv)",
    )
    ap.add_argument(
        "--downstream-voltage",
        default=None,
        help="Optional downstream distribution voltage CSV (e.g., downstream_voltage_A.csv)",
    )
    ap.add_argument("--show", action="store_true", help="Show plots interactively instead of only saving PNGs")
    args = ap.parse_args()

    in_path = Path(args.in_path)
    out_csv = Path(args.out_csv)
    out_dir = Path(args.out_dir)

    df = parse_loglike_csv(in_path)
    df = add_derived_quantities(df)

    # Save parsed numeric CSV 
    df.to_csv(out_csv, index=False)

    # Save plots
    save_plots(df, out_dir=out_dir, show=args.show)

    for extra_voltage in [args.dist_voltage, args.downstream_voltage]:
        if not extra_voltage:
            continue
        voltage_path = Path(extra_voltage)
        if not voltage_path.exists():
            raise FileNotFoundError(f"Distribution voltage file not found: {voltage_path}")
        save_distribution_voltage_plot(voltage_path, out_dir=out_dir)
        print(f"Wrote distribution voltage plots for: {voltage_path.resolve()}")

    print(f"Parsed records: {len(df)}")
    print(f"Wrote parsed CSV: {out_csv.resolve()}")
    print(f"Wrote plots to     : {out_dir.resolve()}")


if __name__ == "__main__":
    main()
