FROM node:24-bookworm-slim AS frontend
WORKDIR /web
COPY web/package*.json ./
RUN ONNXRUNTIME_NODE_INSTALL=skip npm ci --no-audit --no-fund
COPY web/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.10.11 /uv /usr/local/bin/uv
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 libgl1 libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 resolveiq
COPY pyproject.toml uv.lock ./
RUN uv sync --no-dev --no-install-project --frozen --no-cache
COPY server/ ./server/
COPY models/ ./models/
COPY tests/fixtures/catalog/products.json ./data/catalog/products.json
COPY --from=frontend /web/out ./web/out
COPY --from=frontend /web/public ./web/public
ARG INCLUDE_MODELS=1
RUN if [ "$INCLUDE_MODELS" = 1 ]; then python -m server.download; fi
ENV MALLOC_ARENA_MAX=2 MALLOC_TRIM_THRESHOLD_=131072 RESOLVEIQ_LOW_MEMORY=1
USER resolveiq
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn server.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
