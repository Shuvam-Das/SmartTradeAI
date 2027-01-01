FROM python:3.11-slim

# Install system dependencies required for C-extensions
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    libpq-dev \
    build-essential \
    curl \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Optimize pip for container builds
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=5

# ── Layer 1: Heavy ML dependencies (cached separately for faster rebuilds) ──
RUN pip install "numpy<2.0.0" pandas scipy scikit-learn

# ── Layer 2: Vector store + embeddings ────────────────────────────────────────
RUN pip install chromadb sentence-transformers

# ── Layer 3: Remaining application dependencies ───────────────────────────────
COPY requirements.txt .
RUN pip install -r requirements.txt

# ── Layer 4: Application source code ─────────────────────────────────────────
COPY . .

# ── Layer 5: MCP Servers (Node.js) ───────────────────────────────────────────
# NOTE: trading-mcp is a git submodule and may not be present in CI.
# The Python server works fully without MCP tools — they enhance but are optional.
# We install only if the directory has a valid package.json.
RUN if [ -d "mcp_servers" ] && [ -f "mcp_servers/package.json" ]; then \
        echo "Installing mcp_servers root dependencies..." && \
        cd mcp_servers && npm install --omit=dev --no-audit --no-fund 2>/dev/null \
        || echo "⚠️  mcp_servers npm install failed — skipping MCP tools"; \
    else \
        echo "ℹ️  mcp_servers not found — MCP tools disabled (submodule not checked out)"; \
    fi

# ── Runtime setup ─────────────────────────────────────────────────────────────
RUN mkdir -p data logs

EXPOSE 55555

CMD ["uvicorn", "backend.server:app", "--host", "0.0.0.0", "--port", "55555"]
