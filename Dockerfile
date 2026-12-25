FROM node:24-bookworm-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.11.21 AS uv
FROM python:3.11-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY app/ app/
COPY alembic/ alembic/
COPY alembic.ini ./
COPY scripts/ scripts/
COPY data/ data/
COPY --from=frontend /build/frontend/dist frontend/dist
RUN useradd --uid 10001 --create-home genie && chown -R genie:genie /app
USER genie
ENV PATH="/app/.venv/bin:$PATH" SERVE_FRONTEND=true PORT=8000
EXPOSE 8000
CMD ["python", "-m", "scripts.production", "serve"]
