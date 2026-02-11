# Fly.io Dockerfile for SGX Order Book Simulator
FROM python:3.11-slim

WORKDIR /app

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
df = pd.read_csv('data.csv')
df.to_pickle('data.pkl')
print('Precomputed data.pkl with', len(df), 'rows')
PY

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import requests; requests.get('http://localhost:8000/health', timeout=2)"

# Run the application (respect $PORT if provided by the platform)
CMD ["/bin/sh", "-lc", "uvicorn simulator.backend.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
