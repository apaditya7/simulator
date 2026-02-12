# Fly.io Dockerfile for SGX Order Book Simulator
FROM python:3.11-slim

WORKDIR /app

# Install curl for healthcheck
RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY main.py .
COPY simulator/ simulator/
COPY data.csv .

# Precompute a fast-to-load pickle for quicker startups
RUN python - <<'PY'
import pandas as pd
import os
print('Preprocessing data.csv...')
df = pd.read_csv('data.csv')
# Convert datetime upfront
df['DATETIME'] = pd.to_datetime(df['DATETIME'], utc=True, errors='coerce')
# Coerce numeric columns
num_cols = [c for c in df.columns if c != 'DATETIME']
df[num_cols] = df[num_cols].apply(pd.to_numeric, errors='coerce')
df.to_pickle('data.pkl')
print(f'✓ Precomputed data.pkl with {len(df):,} rows')
print(f'  File size: {os.path.getsize("data.pkl") / 1024 / 1024:.2f} MB')
PY

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD curl -f http://localhost:8000/health || exit 1

# Run the application (respect $PORT if provided by the platform)
CMD ["/bin/sh", "-lc", "uvicorn simulator.backend.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
