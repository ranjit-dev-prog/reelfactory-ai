#!/usr/bin/env bash
set -euo pipefail

# 1-Click Free ReelFactory Backend Runner + Cloudflare Quick Tunnel (Linux / macOS / WSL)
# Zero cloud account, zero billing, zero credit card required.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
cd "$BACKEND_DIR"

export ENVIRONMENT="${ENVIRONMENT:-development}"
export REQUIRE_USER_AUTH="false"
export ALLOW_ALL_CORS="true"
export CORS_ORIGINS="*"
export DATABASE_PATH="${DATABASE_PATH:-./data/reelfactory.db}"
export STORAGE_DIR="${STORAGE_DIR:-./storage}"
export PORT="${PORT:-8000}"

mkdir -p ./data ./storage/outputs ./storage/temp

if [[ -x ".venv/bin/python" ]]; then
  PYTHON_BIN=".venv/bin/python"
elif [[ -x ".venv/Scripts/python.exe" ]]; then
  PYTHON_BIN=".venv/Scripts/python.exe"
else
  PYTHON_BIN="$(command -v python3 || command -v python)"
fi

if ! command -v cloudflared >/dev/null 2>&1; then
  echo "Downloading cloudflared binary to /tmp/cloudflared..."
  ARCH="$(uname -m)"
  if [[ "$ARCH" == "aarch64" || "$ARCH" == "arm64" ]]; then
    CF_URL="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-arm64"
  else
    CF_URL="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
  fi
  curl -fsSL "$CF_URL" -o /tmp/cloudflared
  chmod +x /tmp/cloudflared
  CLOUDFLARED_BIN="/tmp/cloudflared"
else
  CLOUDFLARED_BIN="$(command -v cloudflared)"
fi

cleanup() {
  echo ""
  echo "Stopping ReelFactory backend & Cloudflare tunnel..."
  kill "${UVICORN_PID:-}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

"$PYTHON_BIN" -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1 --timeout-keep-alive 300 > /tmp/reelfactory_backend.log 2>&1 &
UVICORN_PID=$!

for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo "Local backend healthy at http://127.0.0.1:${PORT}/health"
echo "Starting Cloudflare Quick Tunnel (copy the https://*.trycloudflare.com URL below into Vercel NEXT_PUBLIC_API_URL)..."

"$CLOUDFLARED_BIN" tunnel --url "http://localhost:${PORT}" --no-autoupdate 2>&1 | while IFS= read -r line; do
  echo "$line"
  if [[ "$line" =~ (https://[a-zA-Z0-9-]+\.trycloudflare\.com) ]]; then
    echo ""
    echo "======================================================================"
    echo "LIVE FREE BACKEND URL: ${BASH_REMATCH[1]}"
    echo "Set in Vercel -> Environment Variables -> NEXT_PUBLIC_API_URL=${BASH_REMATCH[1]}"
    echo "======================================================================"
    echo ""
  fi
done
