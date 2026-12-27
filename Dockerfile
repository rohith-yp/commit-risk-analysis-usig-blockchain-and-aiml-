# ---- Stage 1: Build React + Vite frontend ----
FROM node:22-slim AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src ./src
RUN npm run build

# ---- Stage 2: Install ethers.js runtime for blockchain bridge ----
FROM node:22-slim AS blockchain-deps
WORKDIR /build/blockchain
COPY blockchain/package.json blockchain/package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund

# ---- Stage 3: Final CommitHub runtime (FastAPI + ONNX + Git + Chromium + Node) ----
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MODEL_DIR=/srv/artifacts \
    DATABASE_PATH=/srv/data/jit_intelligence.db \
    CLONED_REPOS_DIR=/srv/data/cloned_repos \
    CHROMIUM_PATH=/usr/bin/chromium \
    PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends \
      git \
      chromium \
      fonts-liberation \
      ca-certificates \
      nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY jit/__init__.py jit/features.py jit/artifacts.py ./jit/
COPY app ./app
COPY artifacts ./artifacts
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist
COPY --from=blockchain-deps /build/blockchain/node_modules ./blockchain/node_modules
COPY blockchain/package.json ./blockchain/package.json
COPY blockchain/scripts ./blockchain/scripts

RUN useradd --system --no-create-home --home /srv appuser \
    && mkdir -p /srv/data/cloned_repos \
    && chown -R appuser:appuser /srv/data
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://localhost:{os.environ.get(\"PORT\", \"8000\")}/health')"

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
