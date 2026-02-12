from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


L = 10  # levels


def _stable_sort(df: pd.DataFrame) -> pd.DataFrame:
    if "DATETIME" in df.columns:
        df["DATETIME"] = pd.to_datetime(df["DATETIME"], utc=True, errors="coerce")
    if "row_number" not in df.columns and "DATETIME" in df.columns:
        df["row_number"] = df.groupby("DATETIME", sort=False).cumcount() + 1
    cols = [c for c in ["DATETIME", "row_number"] if c in df.columns]
    if cols:
        df = df.sort_values(cols, kind="mergesort").reset_index(drop=True)
    return df


def _require_columns(df: pd.DataFrame) -> None:
    req = (
        [f"L{i}_BID_PRICE" for i in range(1, L + 1)]
        + [f"L{i}_ASK_PRICE" for i in range(1, L + 1)]
        + [f"L{i}_BID_SIZE" for i in range(1, L + 1)]
        + [f"L{i}_ASK_SIZE" for i in range(1, L + 1)]
        + ["DATETIME"]
    )
    missing = [c for c in req if c not in df.columns]
    if missing:
        raise ValueError(f"Missing columns: {missing[:10]} ... total_missing={len(missing)}")


def _coerce_numeric(df: pd.DataFrame) -> pd.DataFrame:
    num_cols = [c for c in df.columns if c != "DATETIME"]
    df[num_cols] = df[num_cols].apply(pd.to_numeric, errors="coerce")
    return df


def _book_from_row(row: pd.Series) -> Dict[str, List[Dict[str, float]]]:
    bid = []
    ask = []
    for i in range(1, L + 1):
        bid.append({"level": i, "price": float(row[f"L{i}_BID_PRICE"]), "size": float(row[f"L{i}_BID_SIZE"])})
        ask.append({"level": i, "price": float(row[f"L{i}_ASK_PRICE"]), "size": float(row[f"L{i}_ASK_SIZE"])})
    return {"bid": bid, "ask": ask}


def _copy_book_sizes(book: Dict[str, List[Dict[str, float]]]) -> Dict[str, List[Dict[str, float]]]:
    # Copy size only; preserve price references
    bid = [{"level": lvl["level"], "price": lvl["price"], "size": float(lvl["size"])} for lvl in book["bid"]]
    ask = [{"level": lvl["level"], "price": lvl["price"], "size": float(lvl["size"])} for lvl in book["ask"]]
    return {"bid": bid, "ask": ask}


def _metrics(book: Dict[str, List[Dict[str, float]]]) -> Dict[str, Optional[float]]:
    best_bid = book["bid"][0]["price"]
    best_ask = book["ask"][0]["price"]
    mid = (best_bid + best_ask) / 2.0 if np.isfinite(best_bid) and np.isfinite(best_ask) else np.nan
    spread_bps = ((best_ask - best_bid) / mid * 10_000) if (np.isfinite(mid) and mid > 0) else np.nan
    total_bid = float(sum(lvl["size"] for lvl in book["bid"]))
    total_ask = float(sum(lvl["size"] for lvl in book["ask"]))
    # OBI_5: top-5 imbalance
    bid5 = float(sum(book["bid"][i]["size"] for i in range(min(5, L))))
    ask5 = float(sum(book["ask"][i]["size"] for i in range(min(5, L))))
    denom = bid5 + ask5
    obi5 = (bid5 - ask5) / denom if denom > 0 else np.nan
    return {
        "best_bid": best_bid,
        "best_ask": best_ask,
        "mid": mid,
        "spread_bps": spread_bps,
        "total_bid_size": total_bid,
        "total_ask_size": total_ask,
        "obi_5": obi5,
    }


@dataclass
class OrderResult:
    side: str
    lots: int
    filled: int
    avg_price: Optional[float]
    best_price_before: Optional[float]
    exec_cost: Optional[float]
    levels_touched: Optional[int]


@dataclass
class Engine:
    rows: pd.DataFrame
    idx: int = 0
    snapshot_book: Dict[str, List[Dict[str, float]]] = field(default_factory=dict)
    sim_book: Dict[str, List[Dict[str, float]]] = field(default_factory=dict)
    last_order: Optional[OrderResult] = None
    last_exec_latency_us: float = 0.0  # Microseconds

    @classmethod
    def from_csv(cls, path: Optional[str] = None) -> "Engine":
        # Prefer a precomputed pickle if available to speed startup
        pkl_env = os.getenv("BOOK_PKL")
        pkl_candidate: Optional[str] = None
        for cand in [pkl_env, "data.pkl", os.path.join(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")), "data.pkl")]:
            if cand and os.path.exists(cand):
                pkl_candidate = cand
                break

        if pkl_candidate:
            df = pd.read_pickle(pkl_candidate)
        else:
            # Resolve CSV path robustly: explicit path > env BOOK_CSV > ./data.csv > repo_root/data.csv
            candidate = path or os.getenv("BOOK_CSV")
            if not candidate:
                candidate = "data.csv"
            if not os.path.exists(candidate):
                repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
                fallback = os.path.join(repo_root, "data.csv")
                if os.path.exists(fallback):
                    candidate = fallback
            if not os.path.exists(candidate):
                raise FileNotFoundError(
                    f"Data file not found. Tried PKL env BOOK_PKL and CSV '{path or ''}' env BOOK_CSV and '{os.path.abspath('data.csv')}'"
                )
            df = pd.read_csv(candidate)
        _require_columns(df)
        df = _coerce_numeric(df)
        df = _stable_sort(df)
        engine = cls(rows=df)
        engine.reset(0)
        return engine

    def reset(self, idx: int = 0) -> None:
        self.idx = max(0, min(idx, len(self.rows) - 1))
        self._load_snapshot()
        self.last_order = None

    def _load_snapshot(self) -> None:
        row = self.rows.iloc[self.idx]
        self.snapshot_book = _book_from_row(row)
        self.sim_book = _copy_book_sizes(self.snapshot_book)

    def next_tick(self) -> None:
        if self.idx < len(self.rows) - 1:
            self.idx += 1
        self._load_snapshot()
        self.last_order = None

    def _execute_market_order(self, side: str, lots: int) -> OrderResult:
        side = side.lower()
        if side not in ("buy", "sell"):
            raise ValueError("side must be 'buy' or 'sell'")
        if lots <= 0:
            raise ValueError("lots must be positive")

        book_side = self.sim_book["ask"] if side == "buy" else self.sim_book["bid"]
        best_ref = self.snapshot_book["ask"][0]["price"] if side == "buy" else self.snapshot_book["bid"][0]["price"]
        remaining = float(lots)
        notional = 0.0
        touched = 0

        # Check total depth first; reject if insufficient depth (no partial fill)
        # Only count levels with valid prices and positive sizes
        valid_levels = [lvl for lvl in book_side if np.isfinite(lvl["price"]) and lvl["size"] > 0]
        total_depth = sum(lvl["size"] for lvl in valid_levels)
        if total_depth < remaining:
            return OrderResult(side=side, lots=lots, filled=0, avg_price=None, best_price_before=best_ref, exec_cost=None, levels_touched=None)

        for lvl in book_side:
            if remaining <= 0:
                break
            size = lvl["size"]
            price = lvl["price"]
            # Skip levels with invalid prices or zero/negative size
            if size <= 0 or not np.isfinite(price):
                continue
            take = min(remaining, size)
            notional += take * price
            lvl["size"] = size - take  # mutate simulated book
            remaining -= take
            touched += 1

        filled = int(lots)
        avg_px = notional / filled if filled > 0 else None
        if side == "buy":
            exec_cost = (avg_px - best_ref) if avg_px is not None else None
        else:
            exec_cost = (best_ref - avg_px) if avg_px is not None else None

        return OrderResult(
            side=side,
            lots=lots,
            filled=filled,
            avg_price=avg_px,
            best_price_before=best_ref,
            exec_cost=exec_cost,
            levels_touched=touched if filled > 0 else None,
        )

    def execute_market_order(self, side: str, lots: int) -> OrderResult:
        # Measure execution latency
        start_time = time.perf_counter()

        # Prices should never change
        before_prices = ([lvl["price"] for lvl in self.sim_book["bid"]], [lvl["price"] for lvl in self.sim_book["ask"]])
        res = self._execute_market_order(side, lots)
        after_prices = ([lvl["price"] for lvl in self.sim_book["bid"]], [lvl["price"] for lvl in self.sim_book["ask"]])

        # Check invariants and recover gracefully
        if before_prices != after_prices or any(lvl["size"] < 0 for side_ in ("bid", "ask") for lvl in self.sim_book[side_]):
            # Reset simulated book to snapshot
            self.sim_book = _copy_book_sizes(self.snapshot_book)
            # Return failed order result
            best_ref = self.snapshot_book["ask"][0]["price"] if side == "buy" else self.snapshot_book["bid"][0]["price"]
            res = OrderResult(
                side=side,
                lots=lots,
                filled=0,
                avg_price=None,
                best_price_before=best_ref,
                exec_cost=None,
                levels_touched=None,
            )

        # Record latency in microseconds
        self.last_exec_latency_us = (time.perf_counter() - start_time) * 1_000_000
        self.last_order = res
        return res

    def compute_metrics(self) -> Dict[str, Optional[float]]:
        return _metrics(self.sim_book)

    def current_state(self) -> Dict:
        start_time = time.perf_counter()

        dt = self.rows.iloc[self.idx]["DATETIME"]
        # Send in Z (no tz offset in string) for frontend display
        dt_str = pd.to_datetime(dt).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

        state = {
            "datetime": dt_str,
            "idx": int(self.idx),
            "total_rows": len(self.rows),
            "progress_pct": round(self.idx / (len(self.rows) - 1) * 100, 2) if len(self.rows) > 1 else 0,
            "book": self.sim_book,
            "snapshot_book": self.snapshot_book,  # Original book for comparison
            "metrics": self.compute_metrics(),
            "last_order": None
            if self.last_order is None
            else {
                "side": self.last_order.side,
                "lots": self.last_order.lots,
                "filled": self.last_order.filled,
                "avg_price": self.last_order.avg_price,
                "best_price_before": self.last_order.best_price_before,
                "exec_cost": self.last_order.exec_cost,
                "levels_touched": self.last_order.levels_touched,
                "exec_latency_us": self.last_exec_latency_us,
            },
            "server_latency_us": (time.perf_counter() - start_time) * 1_000_000,
        }

        return state
