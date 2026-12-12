FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    fontconfig \
    fonts-dejavu-core \
    fonts-liberation \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.docker.txt .
RUN pip install --no-cache-dir -r requirements.docker.txt

COPY app ./app

# Create writable workspaces across Cloud Run & non-root container runtimes
RUN mkdir -p /app/storage/hf_cache /app/storage/outputs /app/storage/temp /app/outputs /app/temp /app/data \
    && chmod -R 777 /app/storage /app/outputs /app/temp /app/data

ENV BACKEND_HOST=0.0.0.0
ENV BACKEND_PORT=8080
ENV PORT=8080
ENV STORAGE_DIR=/app/storage
ENV DATABASE_PATH=/app/data/reelfactory.db
ENV HF_HOME=/app/storage/hf_cache

EXPOSE 8080

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1 --timeout-keep-alive 300"]
