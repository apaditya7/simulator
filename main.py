import numpy as np
import pandas as pd
from typing import Optional, Tuple, List

# Load the raw CSV and make sure time is usable for duration math
data = pd.read_csv("data.csv")


REQUIRED_COLUMNS: List[str] = (
    [f"L{i}_BID_PRICE" for i in range(1, 11)]
    + [f"L{i}_ASK_PRICE" for i in range(1, 11)]
    + [f"L{i}_BID_SIZE" for i in range(1, 11)]
    + [f"L{i}_ASK_SIZE" for i in range(1, 11)]
    + ["DATETIME"]  # row_number is optional; we can synthesize it if missing
)


def validate_schema(df: pd.DataFrame) -> None:
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        head = ", ".join(missing[:10])
        raise ValueError(f"Missing columns: {head} ... total_missing={len(missing)}")


def coerce_numeric(df: pd.DataFrame) -> pd.DataFrame:
    # Make sure numeric fields are actually numeric
    num_cols = [
        c
        for c in df.columns
        if c != "DATETIME"
    ]
    df[num_cols] = df[num_cols].apply(pd.to_numeric, errors="coerce")
    return df


def prepare_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    # Keep rows in the order they arrived at the exchange
    # (timestamp first, then row_number within the same timestamp)
    if "DATETIME" in df.columns:
        df["DATETIME"] = pd.to_datetime(df["DATETIME"], utc=True, errors="coerce")
    # If the file doesn't carry row_number, build one per timestamp based on file order
    if "row_number" not in df.columns and "DATETIME" in df.columns:
        df["row_number"] = df.groupby("DATETIME", sort=False).cumcount() + 1

    sort_cols = [c for c in ["DATETIME", "row_number"] if c in df.columns]
    if sort_cols:
        # Stable sort prevents accidental reordering on ties
        df = df.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)
    return df


def add_derived_columns(df: pd.DataFrame) -> pd.DataFrame:
    # Best levels are L1
    best_bid = df["L1_BID_PRICE"]
    best_ask = df["L1_ASK_PRICE"]
    mid = (best_bid + best_ask) / 2.0
    # Guard against non-positive/NaN mids
    df["BID_ASK_SPREAD_BPS"] = ((best_ask - best_bid) / mid * 10_000).where(mid > 0)

    # Aggregate depth on both sides across 10 levels
    bid_size_cols = [f"L{i}_BID_SIZE" for i in range(1, 11) if f"L{i}_BID_SIZE" in df.columns]
    ask_size_cols = [f"L{i}_ASK_SIZE" for i in range(1, 11) if f"L{i}_ASK_SIZE" in df.columns]
    df["TOTAL_BID_SIZE"] = df[bid_size_cols].sum(axis=1, min_count=1)
    df["TOTAL_ASK_SIZE"] = df[ask_size_cols].sum(axis=1, min_count=1)

    # Duration to the next event in seconds
    if "DATETIME" in df.columns:
        next_time = df["DATETIME"].shift(-1)
        dur = (next_time - df["DATETIME"]).dt.total_seconds()
        # Make sure duration is never negative
        df["DURATION_SEC"] = dur.where(dur >= 0, 0.0)
    else:
        df["DURATION_SEC"] = pd.NA

    return df


def simulate_order_for_row(row: pd.Series, side: str, lots: int = 50) -> Tuple[Optional[float], Optional[float]]:
    # Walk the book from L1 to L10 and compute a volume‑weighted average fill price
    if side.lower() == "ask":
        price_cols = [f"L{i}_ASK_PRICE" for i in range(1, 11)]
        size_cols = [f"L{i}_ASK_SIZE" for i in range(1, 11)]
        ref_price = row.get("L1_ASK_PRICE")
        exec_cost_sign = 1  # cost = avg - best ask
    elif side.lower() == "bid":
        price_cols = [f"L{i}_BID_PRICE" for i in range(1, 11)]
        size_cols = [f"L{i}_BID_SIZE" for i in range(1, 11)]
        ref_price = row.get("L1_BID_PRICE")
        exec_cost_sign = -1  # cost = best bid - avg => -(avg - best bid)
    else:
        raise ValueError("side must be 'ask' or 'bid'")

    # If the reference best price is missing, don't attempt to compute fills
    if pd.isna(ref_price):
        return None, None

    remaining = float(lots)
    notional = 0.0

    for p_col, s_col in zip(price_cols, size_cols):
        price = row.get(p_col)
        size = row.get(s_col)
        if pd.isna(price) or pd.isna(size) or size <= 0:
            continue
        take = min(remaining, float(size))
        notional += take * float(price)
        remaining -= take
        if remaining <= 0:
            break

    if remaining > 0:  # not enough depth to complete the order
        return None, None

    avg_price = notional / lots
    exec_cost = exec_cost_sign * (avg_price - ref_price)
    return avg_price, exec_cost


def add_execution_columns(df: pd.DataFrame) -> pd.DataFrame:
    # Vectorized 50‑lot VWAP fill using cumulative sizes and notional
    def vectorized_vwap(side: str, lots: int = 50) -> Tuple[pd.Series, pd.Series]:
        if side == "ask":
            p_cols = [f"L{i}_ASK_PRICE" for i in range(1, 11)]
            s_cols = [f"L{i}_ASK_SIZE" for i in range(1, 11)]
            ref = df["L1_ASK_PRICE"].to_numpy()
            sign = 1.0
        elif side == "bid":
            p_cols = [f"L{i}_BID_PRICE" for i in range(1, 11)]
            s_cols = [f"L{i}_BID_SIZE" for i in range(1, 11)]
            ref = df["L1_BID_PRICE"].to_numpy()
            sign = -1.0
        else:
            raise ValueError("side must be 'ask' or 'bid'")

        prices = np.column_stack([df[c].to_numpy(dtype=float) for c in p_cols])
        sizes = np.column_stack([df[c].to_numpy(dtype=float) for c in s_cols])

        # Treat NaNs or negatives as zero liquidity
        sizes = np.where(np.isfinite(sizes) & (sizes > 0), sizes, 0.0)
        prices = np.where(np.isfinite(prices), prices, np.nan)
        # Zero out sizes where prices are invalid (can't trade at NaN price)
        sizes = np.where(np.isfinite(prices), sizes, 0.0)

        cum_sizes = np.cumsum(sizes, axis=1)
        # First level that completes the order
        reached = cum_sizes >= float(lots)
        first_idx = np.argmax(reached, axis=1)  # returns 0 when all False; guard below
        depth_ok = cum_sizes[:, -1] >= float(lots)

        # Cumulative notional for full levels (NaNs already handled via size zeroing at line 142)
        cum_notional = np.cumsum(prices * sizes, axis=1)
        idx = np.arange(len(df))
        prev_cum_sizes = np.where(first_idx > 0, cum_sizes[idx, first_idx - 1], 0.0)
        prev_cum_notional = np.where(first_idx > 0, cum_notional[idx, first_idx - 1], 0.0)
        price_at_fill = prices[idx, first_idx]
        # If price_at_fill is NaN (e.g., no price but size), treat as not fillable
        valid_price_at_fill = np.isfinite(price_at_fill)

        partial_qty = float(lots) - prev_cum_sizes
        notional = prev_cum_notional + partial_qty * price_at_fill

        avg_px = np.where(depth_ok & valid_price_at_fill, notional / float(lots), np.nan)

        # If best reference price is NaN, return NaN for both
        ref_ok = np.isfinite(ref)
        avg_px = np.where(ref_ok, avg_px, np.nan)
        exec_cost = np.where(ref_ok & np.isfinite(avg_px), sign * (avg_px - ref), np.nan)

        return pd.Series(avg_px), pd.Series(exec_cost)

    ask_avg, ask_cost = vectorized_vwap("ask", lots=50)
    bid_avg, bid_cost = vectorized_vwap("bid", lots=50)

    df["AVG_TRADE_PRICE_ASK"] = ask_avg
    df["EXECUTION_COST_ASK"] = ask_cost
    df["AVG_TRADE_PRICE_BID"] = bid_avg
    df["EXECUTION_COST_BID"] = bid_cost
    return df


def time_weighted_average(series: pd.Series, weights: pd.Series) -> float:
    # Use duration as weights and ignore rows where the metric is missing
    mask = (~series.isna()) & (~weights.isna()) & (weights > 0)
    if not mask.any():
        return float("nan")
    return (series[mask] * weights[mask]).sum() / weights[mask].sum()


def collapse_to_last_snapshot_per_timestamp(df: pd.DataFrame) -> pd.DataFrame:
    # When multiple book updates share the same timestamp, keep the final state at that time
    if "DATETIME" not in df.columns:
        return df.copy()
    cols = df.columns
    if "row_number" in cols:
        # Sort so that the last row within each timestamp is the true last snapshot
        d = df.sort_values(["DATETIME", "row_number"], kind="mergesort").groupby("DATETIME", as_index=False).tail(1)
    else:
        d = df.sort_values(["DATETIME"], kind="mergesort").groupby("DATETIME", as_index=False).tail(1)
    d = d.sort_values(["DATETIME"], kind="mergesort").reset_index(drop=True)
    # Recompute duration across unique timestamps
    next_time = d["DATETIME"].shift(-1)
    dur = (next_time - d["DATETIME"]).dt.total_seconds()
    # Guard against negative durations (consistent with add_derived_columns)
    d["DURATION_SEC"] = dur.where(dur >= 0, 0.0)
    return d


def compute_time_weighted_summary(df: pd.DataFrame) -> pd.DataFrame:
    # Roll up the requested metrics into a compact summary using DURATION_SEC as weights
    metrics_df = df[[
        "BID_ASK_SPREAD_BPS",
        "TOTAL_BID_SIZE",
        "TOTAL_ASK_SIZE",
        "AVG_TRADE_PRICE_ASK",
        "EXECUTION_COST_ASK",
        "AVG_TRADE_PRICE_BID",
        "EXECUTION_COST_BID",
    ]].astype(float)

    if "DURATION_SEC" not in df.columns:
        raise ValueError("DURATION_SEC missing; cannot compute time-weighted summary")
    weights = df["DURATION_SEC"].astype(float)
    rows = []
    for name in metrics_df.columns:
        ser = metrics_df[name]
        twa = time_weighted_average(ser, weights)
        mean = ser.mean(skipna=True)
        rows.append({"metric": name, "time_weighted_average": twa, "simple_mean": mean})
    return pd.DataFrame(rows)


def main() -> None:
    validate_schema(data)
    data_numeric = coerce_numeric(data.copy())
    df = prepare_dataframe(data_numeric)
    df = add_derived_columns(df)
    df = add_execution_columns(df)

    # Diagnostics on duration quality and crossed/locked markets
    if "DURATION_SEC" in df.columns:
        d = df["DURATION_SEC"].astype(float)
        print("Duration stats:", d.describe())
        print("Pct duration == 0:", (d == 0).mean())
        print("Pct duration < 0:", (d < 0).mean())
        print("Pct duration isna:", d.isna().mean())
        print("Sum duration (positive only):", d[d > 0].sum())

    crossed = (df["L1_ASK_PRICE"] <= df["L1_BID_PRICE"]).mean()
    print("Pct crossed/locked market:", crossed)
    print(
        "Insufficient depth (50 lots):",
        "ask=",
        df["AVG_TRADE_PRICE_ASK"].isna().mean(),
        ", bid=",
        df["AVG_TRADE_PRICE_BID"].isna().mean(),
    )

    # Collapse to the last snapshot per timestamp for defensible time‑weighting
    df_tw = collapse_to_last_snapshot_per_timestamp(df)
    mask_tw = df_tw["DURATION_SEC"].notna() & (df_tw["DURATION_SEC"] > 0)
    print("Rows used for time-weighting:", mask_tw.sum(), "/", len(df_tw), f"({mask_tw.mean():.2%})")

    summary = compute_time_weighted_summary(df_tw)

    # Quick peek at the result so you can sanity‑check locally
    print("\nDerived columns preview:")
    preview_cols = [
        "BID_ASK_SPREAD_BPS",
        "TOTAL_BID_SIZE",
        "TOTAL_ASK_SIZE",
        "DURATION_SEC",
        "AVG_TRADE_PRICE_ASK",
        "EXECUTION_COST_ASK",
        "AVG_TRADE_PRICE_BID",
        "EXECUTION_COST_BID",
    ]
    print(df[preview_cols].head(10))

    print("\nTime‑weighted summary (collapsed to unique timestamps):")
    print(summary)

    # Save outputs for handoff (dataset + summary in one Excel workbook)
    # Excel can't handle timezone-aware timestamps, so strip timezone first
    df_out = df.copy()
    df_tw_out = df_tw.copy()
    if "DATETIME" in df_out.columns:
        try:
            if isinstance(df_out["DATETIME"].dtype, pd.DatetimeTZDtype):
                df_out["DATETIME"] = df_out["DATETIME"].dt.tz_localize(None)
        except Exception:
            # Best effort: if anything odd happens, leave as-is rather than crash
            pass
    if "DATETIME" in df_tw_out.columns:
        try:
            if isinstance(df_tw_out["DATETIME"].dtype, pd.DatetimeTZDtype):
                df_tw_out["DATETIME"] = df_tw_out["DATETIME"].dt.tz_localize(None)
        except Exception:
            pass

    with pd.ExcelWriter("transformed.xlsx", engine="xlsxwriter") as xl:
        df_out.to_excel(xl, index=False, sheet_name="data")
        df_tw_out.to_excel(xl, index=False, sheet_name="data_unique_timestamps")
        summary.to_excel(xl, index=False, sheet_name="summary")


if __name__ == "__main__":
    main()
