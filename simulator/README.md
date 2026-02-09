Simulator Monorepo

Folders
- backend: FastAPI + WebSocket server that replays historical L2 snapshots and simulates market orders.
- frontend: React (Vite) single-page app that connects via WebSocket and issues control commands.

Quick start

Backend
- Install deps: pip install -r simulator/backend/requirements.txt
- Run: uvicorn simulator.backend.app:app --reload --port 8000
- Optional: export BOOK_CSV=./data.csv

Frontend
- cd simulator/frontend
- npm install
- npm run dev

By default, the frontend looks for the backend at http://localhost:8000 and ws://localhost:8000/ws. Adjust via Vite env vars VITE_API_BASE and VITE_WS_URL if needed.

