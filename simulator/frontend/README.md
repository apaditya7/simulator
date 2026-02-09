Frontend (React + Vite)

Run locally
- cd simulator/frontend
- npm install
- npm run dev

Environment
- VITE_API_BASE: default http://localhost:8000
- VITE_WS_URL: default ws://localhost:8000/ws

Controls
- Next Tick: POST /next_tick
- Play/Pause: repeatedly POST /next_tick at the given speed in ms
- Reset: POST /reset
- Buy/Sell: POST /market_order with {side, lots}

Display
- Metrics: best bid/ask, mid, spread bps, total sizes, OBI_5
- Book ladder: 10 bid levels and 10 ask levels
- Last order: details of the latest simulated market order

