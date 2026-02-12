from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import List, Set

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

try:
    # When imported as a package: simulator.backend.app
    from .engine import Engine
except ImportError:
    # When running from backend folder: python app.py or uvicorn app:app
    from engine import Engine


class WSManager:
    def __init__(self) -> None:
        self.connections: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self.connections.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self.connections.discard(ws)

    async def broadcast(self, payload: dict) -> None:
        async with self._lock:
            conns = list(self.connections)
        if not conns:
            return
        dead: List[WebSocket] = []
        for ws in conns:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self.connections.discard(ws)


manager = WSManager()
engine: Engine | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global engine
    engine = Engine.from_csv()
    # Quick diagnostics
    bid = engine.snapshot_book["bid"][0]["price"]
    ask = engine.snapshot_book["ask"][0]["price"]
    crossed = ask <= bid
    depth_buy = sum(l["size"] for l in engine.snapshot_book["ask"]) < 50
    depth_sell = sum(l["size"] for l in engine.snapshot_book["bid"]) < 50
    print({
        "startup_crossed_locked": crossed,
        "insufficient_depth_buy": depth_buy,
        "insufficient_depth_sell": depth_sell,
    })
    yield


app = FastAPI(lifespan=lifespan)

# Allow local frontend dev without CORS pain
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

# Compress JSON responses to reduce payload size over slow links
app.add_middleware(GZipMiddleware, minimum_size=500)


if __name__ == "__main__":
    import uvicorn
    # Allow single-file execution: python app.py
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)


@app.post("/reset")
async def reset(idx: int = 0):
    if engine is None:
        raise HTTPException(status_code=503, detail="Engine not initialized")

    # Clamp idx to valid range
    idx = max(0, min(idx, len(engine.rows) - 1))
    engine.reset(idx)
    state = engine.current_state()
    await manager.broadcast(state)
    return JSONResponse({"ok": True, "state": state})


@app.post("/next_tick")
async def next_tick():
    if engine is None:
        raise HTTPException(status_code=503, detail="Engine not initialized")

    engine.next_tick()
    state = engine.current_state()
    await manager.broadcast(state)
    return JSONResponse({"ok": True, "state": state})


@app.post("/market_order")
async def market_order(payload: dict):
    if engine is None:
        raise HTTPException(status_code=503, detail="Engine not initialized")

    side = str(payload.get("side", "")).lower()
    lots = int(payload.get("lots", 0))

    res = engine.execute_market_order(side, lots)
    state = engine.current_state()
    await manager.broadcast(state)
    return JSONResponse({"ok": True, "result": res.__dict__, "state": state})


@app.get("/health")
async def health_check():
    """Health check endpoint for monitoring and load balancers"""
    if engine is None:
        return JSONResponse({"status": "initializing"}, status_code=503)
    return JSONResponse({
        "status": "healthy",
        "ready": True,
        "total_snapshots": len(engine.rows),
        "current_idx": engine.idx,
        "websocket_connections": len(manager.connections)
    })


@app.get("/init")
async def init_check():
    """Quick endpoint to check if engine is ready (for frontend polling)"""
    return JSONResponse({"ready": engine is not None})


@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket):
    if engine is None:
        await websocket.close(code=1011, reason="Engine not initialized")
        return

    await manager.connect(websocket)
    try:
        # Send initial state
        await websocket.send_json(engine.current_state())
        while True:
            # We don't expect client messages; keep the socket alive
            await websocket.receive_text()
    except WebSocketDisconnect:
        await manager.disconnect(websocket)
    except Exception:
        await manager.disconnect(websocket)
