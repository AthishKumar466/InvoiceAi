# One image: the compiled frontend served by the FastAPI application.

FROM node:24-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

# Runs as an unprivileged user.
RUN useradd --create-home --uid 1000 app
WORKDIR /app
COPY backend/requirements.lock backend/requirements.lock
RUN pip install -r backend/requirements.lock
COPY --chown=app backend/app backend/app
COPY --chown=app backend/data_generation backend/data_generation
COPY --chown=app sample_data sample_data
COPY --chown=app --from=frontend /app/frontend/dist frontend/dist
RUN mkdir -p /app/data && chown app /app/data

USER app
WORKDIR /app/backend
ENV APP_MODE=hosted DATA_DIR=/app/data
# Tesseract starts one thread per visible core. On a free instance's small CPU share those
# threads fight each other: a scanned page took 60 s on Render. One thread avoids that.
ENV OMP_THREAD_LIMIT=1
# One worker: the rate limiter and audit lock live in this process.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
