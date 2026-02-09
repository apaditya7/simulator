"""
Quick plotting script for the SGX L2 assignment.

It loads the transformed dataset if present (transformed.xlsx), otherwise
falls back to the raw CSV and rebuilds the few columns needed. Figures are
written to ./figures.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
import pandas as pd


def choose_freq(n_points: int) -> str:
    # Keep plots readable on dense data
    if n_points > 20000:
        return "5min"
    if n_points > 5000:
        return "1min"
    if n_points > 1000:
        return "15s"
    return "1s"


def stable_sort(df: pd.DataFrame) -> pd.DataFrame:
    if "DATETIME" in df.columns:
        df["DATETIME"] = pd.to_datetime(df["DATETIME"], utc=True, errors="coerce")
    if "row_number" not in df.columns and "DATETIME" in df.columns:
        df["row_number"] = df.groupby("DATETIME", sort=False).cumcount() + 1
    keys = [c for c in ["DATETIME", "row_number"] if c in df.columns]
    if keys:
        df = df.sort_values(keys, kind="mergesort").reset_index(drop=True)
    return df


def add_basic_columns(df: pd.DataFrame) -> pd.DataFrame:
    # Minimal set for plots
    bid = df["L1_BID_PRICE"].astype(float)
    ask = df["L1_ASK_PRICE"].astype(float)
    mid = (bid + ask) / 2.0
    df["BID_ASK_SPREAD_BPS"] = ((ask - bid) / mid * 10_000).where(mid > 0)
    bid_size_cols = [f"L{i}_BID_SIZE" for i in range(1, 11) if f"L{i}_BID_SIZE" in df.columns]
    ask_size_cols = [f"L{i}_ASK_SIZE" for i in range(1, 11) if f"L{i}_ASK_SIZE" in df.columns]
    df["TOTAL_BID_SIZE"] = df[bid_size_cols].sum(axis=1, min_count=1)
    df["TOTAL_ASK_SIZE"] = df[ask_size_cols].sum(axis=1, min_count=1)
    return df


def collapse_unique_timestamps(df: pd.DataFrame) -> pd.DataFrame:
    if "DATETIME" not in df.columns:
        return df
    if "row_number" in df.columns:
        d = df.sort_values(["DATETIME", "row_number"], kind="mergesort").groupby("DATETIME", as_index=False).tail(1)
    else:
        d = df.sort_values(["DATETIME"], kind="mergesort").groupby("DATETIME", as_index=False).tail(1)
    d = d.sort_values(["DATETIME"], kind="mergesort").reset_index(drop=True)
    return d


def load_dataset() -> Tuple[pd.DataFrame, pd.DataFrame]:
    # First preference: transformed.xlsx produced by main.py
    xlsx = Path("transformed.xlsx")
    if xlsx.exists():
        df_all = pd.read_excel(xlsx, sheet_name="data")
        try:
            df_u = pd.read_excel(xlsx, sheet_name="data_unique_timestamps")
        except Exception:
            df_u = collapse_unique_timestamps(df_all.copy())
        # Parse time
        for d in (df_all, df_u):
            if "DATETIME" in d.columns:
                d["DATETIME"] = pd.to_datetime(d["DATETIME"], errors="coerce")
        return df_all, df_u

    # Fallback: raw CSV. Build what we need.
    csv_path = Path("data.csv")
    if not csv_path.exists():
        raise FileNotFoundError("Neither transformed.xlsx nor data.csv found.")
    df = pd.read_csv(csv_path)
    # Coerce numerics
    num_cols = [c for c in df.columns if c != "DATETIME"]
    df[num_cols] = df[num_cols].apply(pd.to_numeric, errors="coerce")
    df = stable_sort(df)
    df = add_basic_columns(df)
    df_u = collapse_unique_timestamps(df.copy())
    return df, df_u


def ensure_outdir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def plot_spread_over_time(df_u: pd.DataFrame, outdir: Path) -> None:
    import matplotlib.pyplot as plt

    d = df_u[["DATETIME", "BID_ASK_SPREAD_BPS"]].dropna()
    d = d.set_index("DATETIME").sort_index()
    if len(d) == 0:
        return
    freq = choose_freq(len(d))
    d_res = d.resample(freq).median()

    plt.figure(figsize=(10, 3))
    plt.plot(d_res.index, d_res["BID_ASK_SPREAD_BPS"], linewidth=0.8)
    plt.title("Bid-Ask Spread (bps) Over Time")
    plt.ylabel("Spread (bps)")
    plt.xlabel("Time")
    plt.tight_layout()
    plt.savefig(outdir / "spread_over_time.png", dpi=160)
    plt.close()


def plot_total_depth_over_time(df_u: pd.DataFrame, outdir: Path) -> None:
    import matplotlib.pyplot as plt

    cols = ["TOTAL_BID_SIZE", "TOTAL_ASK_SIZE"]
    d = df_u[["DATETIME", *cols]].dropna()
    d = d.set_index("DATETIME").sort_index()
    if len(d) == 0:
        return
    freq = choose_freq(len(d))
    d_res = d.resample(freq).median()

    plt.figure(figsize=(10, 4))
    plt.plot(d_res.index, d_res["TOTAL_BID_SIZE"], label="Bid Size")
    plt.plot(d_res.index, d_res["TOTAL_ASK_SIZE"], label="Ask Size")
    plt.title("Total Depth Over Time")
    plt.ylabel("Total Size (lots)")
    plt.xlabel("Time")
    plt.legend()
    plt.tight_layout()
    plt.savefig(outdir / "total_depth_over_time.png", dpi=160)
    plt.close()


def plot_execution_cost_distribution(df_u: pd.DataFrame, outdir: Path) -> None:
    import matplotlib.pyplot as plt

    ask = df_u["EXECUTION_COST_ASK"].dropna().astype(float)
    bid = df_u["EXECUTION_COST_BID"].dropna().astype(float)
    if len(ask) == 0 and len(bid) == 0:
        return

    plt.figure(figsize=(8, 4))
    if len(ask) > 0:
        plt.hist(ask, bins=50, alpha=0.6, label="Ask")
    if len(bid) > 0:
        plt.hist(bid, bins=50, alpha=0.6, label="Bid")
    plt.title("Execution Cost Distribution")
    plt.xlabel("Execution Cost")
    plt.ylabel("Counts")
    plt.legend()
    plt.tight_layout()
    plt.savefig(outdir / "execution_cost_distribution.png", dpi=160)
    plt.close()


def plot_spread_vs_depth(df_u: pd.DataFrame, outdir: Path) -> None:
    import matplotlib.pyplot as plt
    try:
        import seaborn as sns  # nicer scatter
        use_sns = True
    except Exception:
        use_sns = False

    d = pd.DataFrame(
        {
            "total_depth": (df_u["TOTAL_BID_SIZE"].astype(float) + df_u["TOTAL_ASK_SIZE"].astype(float)),
            "spread_bps": df_u["BID_ASK_SPREAD_BPS"].astype(float),
        }
    ).dropna()
    if len(d) == 0:
        return

    plt.figure(figsize=(6, 4))
    if use_sns:
        sns.scatterplot(x=d["total_depth"], y=d["spread_bps"], alpha=0.3, s=12)
    else:
        plt.scatter(d["total_depth"], d["spread_bps"], alpha=0.3, s=8)
    plt.title("Spread vs Total Depth")
    plt.xlabel("Total Depth (lots)")
    plt.ylabel("Spread (bps)")
    plt.tight_layout()
    plt.savefig(outdir / "spread_vs_total_depth.png", dpi=160)
    plt.close()


def plot_bid_depth_heatmap(df_u: pd.DataFrame, outdir: Path) -> None:
    # Optional; skip silently if columns are missing
    bid_cols = [f"L{i}_BID_SIZE" for i in range(1, 11)]
    if not all(c in df_u.columns for c in bid_cols):
        return
    import matplotlib.pyplot as plt
    try:
        import seaborn as sns
        use_sns = True
    except Exception:
        use_sns = False

    mat = df_u[bid_cols].astype(float).to_numpy().T  # (levels, time)
    if mat.size == 0:
        return

    plt.figure(figsize=(10, 4))
    if use_sns:
        sns.heatmap(mat, cmap="viridis")
    else:
        plt.imshow(mat, aspect="auto", cmap="viridis", origin="upper")
        plt.colorbar()
    plt.title("Bid Side Depth Heatmap (Levels x Time)")
    plt.xlabel("Time Index")
    plt.ylabel("Bid Level (1=top)")
    plt.tight_layout()
    plt.savefig(outdir / "bid_depth_heatmap.png", dpi=160)
    plt.close()


def main() -> None:
    outdir = Path("figures")
    ensure_outdir(outdir)
    df_all, df_u = load_dataset()

    plot_spread_over_time(df_u, outdir)
    plot_total_depth_over_time(df_u, outdir)
    plot_execution_cost_distribution(df_u, outdir)
    plot_spread_vs_depth(df_u, outdir)
    plot_bid_depth_heatmap(df_u, outdir)  # optional visual

    # Quick breadcrumb so you know where to look
    files = [
        "spread_over_time.png",
        "total_depth_over_time.png",
        "execution_cost_distribution.png",
        "spread_vs_total_depth.png",
        "bid_depth_heatmap.png",
    ]
    made = [str(outdir / f) for f in files if (outdir / f).exists()]
    print("Wrote:")
    for p in made:
        print(" -", p)


if __name__ == "__main__":
    main()

