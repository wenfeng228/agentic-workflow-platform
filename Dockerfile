FROM node:24-bookworm-slim AS console
WORKDIR /console
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run typecheck && npm run build

FROM ghcr.io/astral-sh/uv:0.9.26 AS uv
FROM python:3.12-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app/backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/app/backend/.venv/bin:$PATH"
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache && useradd --uid 10001 --no-create-home relay
COPY backend/control ./control
COPY backend/workflow ./workflow
COPY backend/manage.py ./
COPY --from=console /console/dist /app/frontend/dist
USER 10001:10001
EXPOSE 8000
CMD ["gunicorn", "control.wsgi:application", "--bind=0.0.0.0:8000", "--workers=2", "--timeout=45"]
