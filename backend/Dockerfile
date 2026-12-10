FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    fonts-dejavu-core \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Create UID 1000 writable workspace for Hugging Face Spaces & non-root Cloud Run
RUN mkdir -p /app/storage/hf_cache && chmod -R 777 /app/storage

ENV BACKEND_HOST=0.0.0.0
ENV BACKEND_PORT=8000
ENV HF_HOME=/app/storage/hf_cache

EXPOSE 8000 7860

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
