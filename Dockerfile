# syntax=docker/dockerfile:1

FROM node:22-alpine AS frontend-builder
WORKDIR /app/src/frontend
COPY src/frontend/package*.json ./
RUN npm ci
COPY src/frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    HOST=0.0.0.0 \
    PORT=8005

WORKDIR /app

COPY pyproject.toml ./
RUN python -c "import tomllib, subprocess, sys; deps = tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']; subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--no-cache-dir', *deps])"

COPY src/backend ./src/backend
COPY scripts ./scripts
COPY --from=frontend-builder /app/src/backend/static/dist ./src/backend/static/dist

RUN mkdir -p /app/data /app/.imdb_cache

EXPOSE 8005

CMD ["uvicorn", "src.backend.main:app", "--host", "0.0.0.0", "--port", "8005"]
