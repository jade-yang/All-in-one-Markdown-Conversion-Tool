FROM python:3.13-slim-bullseye

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    exiftool \
    wget \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy the core markitdown package and install with all optional deps
COPY packages/markitdown /app/markitdown-core
RUN pip install --no-cache-dir /app/markitdown-core[all]

# Install backend dependencies
RUN pip install --no-cache-dir fastapi uvicorn[standard] python-multipart aiosqlite

# Copy backend source
COPY packages/markitdown-web/backend/app/ ./app/

RUN mkdir -p /app/storage/uploads /app/storage/results

ENV STORAGE_DIR=/app/storage
ENV MAX_FILE_SIZE_MB=50
ENV RESULT_TTL_HOURS=24

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health')" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
