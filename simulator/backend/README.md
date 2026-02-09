Real-time Order Book Replay + Market-Order Simulator (Backend)

Overview

This backend replays historical SGX Level-2 order book snapshots from a CSV and lets you apply simulated market orders against the in-memory book. It exposes control endpoints (reset, next tick, market order) and pushes the full state to clients over WebSockets.

Key points
- Deterministic: snapshots are replayed in sorted order (DATETIME, row_number).
- Two-layer book: snapshot state from CSV; simulated state mutated by user orders; resets to snapshot on each tick.
- No database: all state lives in memory inside a single process/worker.
- WebSocket push: server is the source of truth; clients render what they receive.

Endpoints
- POST /reset
- POST /next_tick
- POST /market_order {"side":"buy|sell","lots":50}
- GET  /ws (WebSocket)

Run locally

1) Create a virtual environment and install deps:
   pip install -r simulator/backend/requirements.txt

2) Launch the server (choose one):
   - From repo root: uvicorn simulator.backend.app:app --reload --port 8000
   - From backend folder: uvicorn app:app --reload --port 8000
   - Or: python serve_backend.py (repo root helper)
   - Or: python -m simulator.backend

3) Configure the CSV path via env (optional):
   export BOOK_CSV=./data.csv

Notes
- The server reads the CSV at startup and keeps it in memory.
- If the CSV has no row_number, a per-timestamp row_number is created from file order.
- Execution cost uses: buy = avg - best_ask_before; sell = best_bid_before - avg.
- If depth is insufficient for the requested lots, the order is rejected (no partial).

Payload shape (WebSocket)

{
  "datetime": "2023-10-12T01:02:03.456Z",
  "idx": 12345,
  "book": {
    "bid": [{"level":1,"price":453.20,"size":12}, ...],
    "ask": [{"level":1,"price":453.30,"size":10}, ...]
  },
  "metrics": {
    "best_bid": 453.20,
    "best_ask": 453.30,
    "mid": 453.25,
    "spread_bps": 2.20,
    "total_bid_size": 65,
    "total_ask_size": 72,
    "obi_5": 0.12
  },
  "last_order": {
    "side": "buy",
    "lots": 50,
    "filled": 50,
    "avg_price": 453.59,
    "best_price_before": 453.50,
    "exec_cost": 0.09,
    "levels_touched": 3
  }
}

Diagnostics
- Startup prints: % crossed/locked best prices, % insufficient depth for 50 lots.
- Invariants: sizes never negative; prices never changed by orders; best bid < best ask.
