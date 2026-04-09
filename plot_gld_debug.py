#!/usr/bin/env python3
"""
Plot GridLAB-D recorder outputs (works even when the header line is commented out).

Your recorder files look like this:

  # timestamp,measured_power_A, measured_power_B, measured_power_C
  2000-09-01 12:00:00 PDT,+4.1957e+06+8.03d,+3.80e+06+6.15d,+4.12e+06+2.47d

Because the header starts with '#', pandas (when using comment='#') will drop it.
So we read with header=None and assign generic col names, then map them inside each plot.
"""

import argparse
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

DEFAULT_VOLTAGE_BASE_KV = {
    "source_voltage": 79.6,
    "sub_voltage": 7.199558,
    "downstream_voltage_A": 0.120,
}

MAG_ANG_RE = re.compile(
    r"^\s*(?P<mag>[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"(?P<sign>[+-])(?P<ang>\d+(?:\.\d+)?)[dD]\s*$"
)

def parse_value_to_complex(val: str) -> complex:
    if val is None:
        return complex(np.nan, np.nan)
    s = str(val).strip()
    if s == "" or s.lower() == "nan":
        return complex(np.nan, np.nan)

    # rectangular
    if "j" in s.lower():
        try:
            return complex(s.replace("J", "j"))
        except Exception:
            pass

    # mag-angle degrees
    m = MAG_ANG_RE.match(s)
    if m:
        mag = float(m.group("mag"))
        ang = float(m.group("ang"))
        if m.group("sign") == "-":
            ang = -ang
        a = math.radians(ang)
        return complex(mag * math.cos(a), mag * math.sin(a))

    # float fallback
    try:
        return complex(float(s), 0.0)
    except Exception:
        return complex(np.nan, np.nan)

def _strip_tz(series: pd.Series) -> pd.Series:
    return series.astype(str).str.replace(r"\s+[A-Z]{2,4}$", "", regex=True)

def read_gld_recorder_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, comment="#", skipinitialspace=True, header=None)
    df = df.dropna(how="all")

    ncols = df.shape[1]
    if ncols == 4:
        df.columns = ["timestamp", "col1", "col2", "col3"]
    elif ncols == 3:
        df.columns = ["timestamp", "col1", "col2"]
    else:
        df.columns = ["timestamp"] + [f"col{i}" for i in range(1, ncols)]

    df["timestamp"] = pd.to_datetime(_strip_tz(df["timestamp"]), errors="coerce")
    return df

def add_time_seconds(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    t0 = df["timestamp"].iloc[0]
    df["t_seconds"] = (df["timestamp"] - t0).dt.total_seconds()
    return df

def plot_measured_power(df: pd.DataFrame, outdir: Path, prefix: str):
    df = add_time_seconds(df)

    if not {"col1", "col2", "col3"}.issubset(df.columns):
        raise KeyError(f"Measured power file should have 3 value columns. Columns: {list(df.columns)}")

    df = df.rename(columns={"col1": "measured_power_A", "col2": "measured_power_B", "col3": "measured_power_C"})

    for ph in ["A", "B", "C"]:
        z = df[f"measured_power_{ph}"].map(parse_value_to_complex)
        df[f"P_{ph}_MW"] = np.real(z) / 1e6
        df[f"Q_{ph}_MVAr"] = np.imag(z) / 1e6
        df[f"S_{ph}_MVA"] = np.abs(z) / 1e6

    plt.figure()
    for ph in ["A", "B", "C"]:
        plt.plot(df["t_seconds"], df[f"P_{ph}_MW"], label=f"P{ph}")
    plt.xlabel("Time (s)")
    plt.ylabel("P (MW)")
    plt.title(f"{prefix}: feeder-head measured P")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(outdir / f"{prefix}_P_MW.png", dpi=200)

    plt.figure()
    for ph in ["A", "B", "C"]:
        plt.plot(df["t_seconds"], df[f"Q_{ph}_MVAr"], label=f"Q{ph}")
    plt.xlabel("Time (s)")
    plt.ylabel("Q (MVAr)")
    plt.title(f"{prefix}: feeder-head measured Q")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(outdir / f"{prefix}_Q_MVAr.png", dpi=200)

    plt.figure()
    for ph in ["A", "B", "C"]:
        plt.plot(df["t_seconds"], df[f"S_{ph}_MVA"], label=f"|S|{ph}")
    plt.xlabel("Time (s)")
    plt.ylabel("|S| (MVA)")
    plt.title(f"{prefix}: feeder-head |S|")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(outdir / f"{prefix}_S_MVA.png", dpi=200)

def plot_voltage(
    df: pd.DataFrame,
    outdir: Path,
    prefix: str,
    nominal_voltage_kv: float | None = None,
):
    df = add_time_seconds(df)

    if {"col1", "col2", "col3"}.issubset(df.columns):
        df = df.rename(columns={"col1": "voltage_A", "col2": "voltage_B", "col3": "voltage_C"})
        cols = [("A", "voltage_A"), ("B", "voltage_B"), ("C", "voltage_C")]
    elif {"col1", "col2"}.issubset(df.columns):
        df = df.rename(columns={"col1": "voltage_1", "col2": "voltage_2"})
        cols = [("1", "voltage_1"), ("2", "voltage_2")]
    else:
        raise KeyError(f"Voltage file has unexpected columns: {list(df.columns)}")

    for ph, c in cols:
        z = df[c].map(parse_value_to_complex)
        df[f"Vmag_{ph}_kV"] = np.abs(z) / 1e3
        df[f"Vang_{ph}_deg"] = np.degrees(np.angle(z))

    if nominal_voltage_kv is None:
        nominal_voltage_kv = DEFAULT_VOLTAGE_BASE_KV.get(prefix)

    plt.figure()
    for ph, _ in cols:
        plt.plot(df["t_seconds"], df[f"Vmag_{ph}_kV"], label=f"|V|{ph}")
    plt.xlabel("Time (s)")
    plt.ylabel("Voltage magnitude (kV)")
    plt.title(f"{prefix}: voltage magnitude")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(outdir / f"{prefix}_Vmag_kV.png", dpi=200)

    if nominal_voltage_kv and nominal_voltage_kv > 0:
        plt.figure()
        for ph, _ in cols:
            df[f"Vmag_{ph}_pu"] = df[f"Vmag_{ph}_kV"] / nominal_voltage_kv
            plt.plot(df["t_seconds"], df[f"Vmag_{ph}_pu"], label=f"|V|{ph}")
        plt.xlabel("Time (s)")
        plt.ylabel("Voltage magnitude (p.u.)")
        plt.title(f"{prefix}: voltage magnitude")
        plt.grid(True, alpha=0.3)
        plt.legend()
        plt.tight_layout()
        plt.savefig(outdir / f"{prefix}_Vmag_pu.png", dpi=200)

    plt.figure()
    for ph, _ in cols:
        plt.plot(df["t_seconds"], df[f"Vang_{ph}_deg"], label=f"∠V{ph}")
    plt.xlabel("Time (s)")
    plt.ylabel("Voltage angle (deg)")
    plt.title(f"{prefix}: voltage angle")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(outdir / f"{prefix}_Vang_deg.png", dpi=200)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--measured", default="sub_measured_power.csv")
    ap.add_argument("--voltage", default="sub_voltage.csv")
    ap.add_argument(
        "--voltage-base-kv",
        type=float,
        default=None,
        help="Optional line-neutral nominal voltage base in kV for per-unit plots",
    )
    ap.add_argument("--downstream-voltage", default=None)
    ap.add_argument(
        "--downstream-voltage-base-kv",
        type=float,
        default=None,
        help="Optional line-neutral nominal voltage base in kV for downstream per-unit plots",
    )
    ap.add_argument("--outdir", default="plots")
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args()

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    mp = Path(args.measured)
    if mp.exists():
        dfS = read_gld_recorder_csv(mp)
        plot_measured_power(dfS, outdir, mp.stem)
        print(f"[OK] saved measured-power plots to {outdir.resolve()}")
    else:
        print(f"[WARN] missing measured file: {mp}")

    vv = Path(args.voltage)
    if vv.exists():
        dfV = read_gld_recorder_csv(vv)
        plot_voltage(dfV, outdir, vv.stem, nominal_voltage_kv=args.voltage_base_kv)
        print(f"[OK] saved voltage plots to {outdir.resolve()}")
    else:
        print(f"[WARN] missing voltage file: {vv}")

    if args.downstream_voltage:
        dv = Path(args.downstream_voltage)
        if dv.exists():
            dfDV = read_gld_recorder_csv(dv)
            plot_voltage(
                dfDV,
                outdir,
                dv.stem,
                nominal_voltage_kv=args.downstream_voltage_base_kv,
            )
            print(f"[OK] saved downstream voltage plots to {outdir.resolve()}")
        else:
            print(f"[WARN] missing downstream voltage file: {dv}")

    if args.show:
        plt.show()

if __name__ == "__main__":
    main()
