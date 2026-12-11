#!/usr/bin/env bash
set -euo pipefail

# ReelFactory AI — Zero-Credit Local/WSL/Linux + Free Cloudflare Tunnel Runner
# Runs FastAPI backend on port 8000 and exposes a free public HTTPS URL via cloudflared.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="${ROOT_DIR}/backend"
VENV_DIR="${BACKEND_DIR}/.venv"
PORT="${PORT:-8000}"

cleanup() {
  echo ""
  echo "==> Shutting down ReelFactory backend & tunnel..."
  [[ -n "${CF_PID:-}" ]] && kill "${CF_PID}" 2>/dev/null || true
  [[ -n "${UVICORN_PID:-}" ]] && kill "${UVICORN_PID}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "INFO: 'ffmpeg' not found on PATH; imageio-ffmpeg fallback or system install recommended."
fi

PYTHON_BIN="python3"
if ! command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python"
fi

if [[ ! -d "${VENV_DIR}" ]]; then
  echo "==> Creating Python virtual environment in ${VENV_DIR}..."
  "${PYTHON_BIN}" -m venv "${VENV_DIR}"
fi

# Support both Linux (.venv/bin/python) and Windows Git-Bash (.venv/Scripts/python)
if [[ -x "${VENV_DIR}/bin/python" ]]; then
  PY="${VENV_DIR}/bin/python"
else
  PY="${VENV_DIR}/Scripts/python.exe"
fi

if ! "${PY}" -c "import fastapi, uvicorn, edge_tts" >/dev/null 2>&1; then
  echo "==> Installing backend Python dependencies..."
  "${PY}" -m pip install -q --no-cache-dir -r "${BACKEND_DIR}/requirements.docker.txt"
fi

CLOUDFLARED_BIN="$(command -v cloudflared || true)"
if [[ -z "${CLOUDFLARED_BIN}" ]]; then
  OS_NAME="$(uname -s)"
  ARCH_NAME="$(uname -m)"
  if [[ "${OS_NAME}" == "Linux" ]]; then
    CF_TMP="/tmp/cloudflared"
    if [[ ! -x "${CF_TMP}" ]]; then
      echo "==> Downloading official cloudflared binary for Linux (${ARCH_NAME})..."
      if [[ "${ARCH_NAME}" == "aarch64" || "${ARCH_NAME}" == "arm64" ]]; then
        CF_URL="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-arm64"
      else
        CF_URL="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
      fi
      curl -fsSL "${CF_URL}" -o "${CF_TMP}"
      chmod +x "${CF_TMP}"
    fi
    CLOUDFLARED_BIN="${CF_TMP}"
  else
    echo "ERROR: 'cloudflared' not found on PATH. Install it (https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/) or run the Google Colab notebook deploy/free_colab_runner.ipynb." >&2
    exit 1
  fi
fi

export ENVIRONMENT="${ENVIRONMENT:-development}"
export REQUIRE_USER_AUTH="${REQUIRE_USER_AUTH:-false}"
export ALLOW_ALL_CORS="${ALLOW_ALL_CORS:-true}"
export CORS_ORIGINS="${CORS_ORIGINS:-*}"
export ENABLE_LOCAL_WHISPER="${ENABLE_LOCAL_WHISPER:-false}"
export BACKEND_HOST="0.0.0.0"
export BACKEND_PORT="${PORT}"
export PORT="${PORT}"
export STORAGE_DIR="${STORAGE_DIR:-${BACKEND_DIR}/storage}"
mkdir -p "${STORAGE_DIR}"

echo "==> Starting ReelFactory FastAPI backend on http://0.0.0.0:${PORT}..."
cd "${BACKEND_DIR}"
"${PY}" -m uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT}" \
  --workers 1 \
  --timeout-keep-alive 300 \
  >"/tmp/reelfactory_uvicorn.log" 2>&1 &
UVICORN_PID=$!

for _ in $(seq 1 30); do
  if curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

if ! curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
  echo "ERROR: FastAPI failed to boot cleanly. Logs:" >&2
  cat /tmp/reelfactory_uvicorn.log >&2 || true
  exit 1
fi

echo "==> Backend healthy at http://127.0.0.1:${PORT}/health"
echo "==> Launching free Cloudflare Quick Tunnel..."
CF_LOG="/tmp/reelfactory_cloudflared.log"
"${CLOUDFLARED_BIN}" tunnel --url "http://localhost:${PORT}" --no-autoupdate >"${CF_LOG}" 2>&1 &
CF_PID=$!

TUNNEL_URL=""
for _ in $(seq 1 40); do
  TUNNEL_URL="$(grep -Eo 'https://[a-zA-Z0-9-]+\.trycloudflare\.com' "${CF_LOG}" | head -n 1 || true)"
  if [[ -n "${TUNNEL_URL}" ]]; then
    break
  fi
  sleep 1
done

if [[ -z "${TUNNEL_URL}" ]]; then
  echo "ERROR: Failed to obtain trycloudflare.com URL. Logs:" >&2
  cat "${CF_LOG}" >&2 || true
  exit 1
fi

echo ""
echo "======================================================================"
echo "ReelFactory AI Free Backend LIVE!"
echo "NEXT_PUBLIC_API_URL=${TUNNEL_URL}"
echo "Health Endpoint: ${TUNNEL_URL}/health"
echo "Paste this URL into Vercel/Netlify -> NEXT_PUBLIC_API_URL and redeploy."
echo "Press Ctrl+C to stop backend and tunnel."
echo "======================================================================"
wait "${UVICORN_PID}"
