#!/usr/bin/env bash
set -euo pipefail

# Post-deploy Cloud Run smoke verification for ReelFactory AI
# Usage: ./deploy/gcp/test_cloudrun.sh https://reelfactory-api-xxxxx-uc.a.run.app

CLOUD_RUN_URL="${1:-${CLOUD_RUN_URL:-}}"
if [[ -z "${CLOUD_RUN_URL}" ]]; then
  echo "Usage: $0 <CLOUD_RUN_URL>" >&2
  exit 1
fi
CLOUD_RUN_URL="${CLOUD_RUN_URL%/}"
TEST_ORIGIN="${TEST_ORIGIN:-https://reelfactory-ai.netlify.app}"

echo "==> 1. Checking CORS preflight for ${TEST_ORIGIN}..."
CORS_HEADERS="$(curl -sSI -X OPTIONS "${CLOUD_RUN_URL}/api/pipeline/generate" \
  -H "Origin: ${TEST_ORIGIN}" \
  -H "Access-Control-Request-Method: POST" \
  -H "Access-Control-Request-Headers: Content-Type")"
if ! grep -qi "access-control-allow-origin" <<<"${CORS_HEADERS}"; then
  echo "FAIL: Missing access-control-allow-origin header from ${CLOUD_RUN_URL}" >&2
  echo "${CORS_HEADERS}" >&2
  exit 1
fi
echo "OK: CORS headers verified."

echo "==> 2. Checking GET ${CLOUD_RUN_URL}/health..."
HEALTH_STATUS="$(curl -s -o /tmp/rf_health.json -w "%{http_code}" "${CLOUD_RUN_URL}/health")"
if [[ "${HEALTH_STATUS}" != "200" ]]; then
  echo "FAIL: /health returned HTTP ${HEALTH_STATUS}" >&2
  cat /tmp/rf_health.json || true
  exit 1
fi
echo "OK: /health -> $(cat /tmp/rf_health.json)"

echo "==> 3. Triggering 15s test reel job via POST /api/pipeline/generate..."
GEN_RESP="$(curl -sf -X POST "${CLOUD_RUN_URL}/api/pipeline/generate" \
  -H "Content-Type: application/json" \
  -d '{"prompt":"Test mystery reel on Cloud Run","tone":"Suspense","duration_seconds":15,"voice_name":"en-US-AndrewNeural"}')"
JOB_ID="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["job_id"])' <<<"${GEN_RESP}")"
echo "Queued Job ID: ${JOB_ID}"

echo "==> 4. Polling GET /api/pipeline/jobs/${JOB_ID}..."
VIDEO_URL=""
for attempt in $(seq 1 90); do
  JOB_JSON="$(curl -sf "${CLOUD_RUN_URL}/api/pipeline/jobs/${JOB_ID}")"
  STATUS="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["status"])' <<<"${JOB_JSON}")"
  PROGRESS="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["progress"])' <<<"${JOB_JSON}")"
  STEP="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("current_step",""))' <<<"${JOB_JSON}")"
  echo "  [${attempt}/90] status=${STATUS} progress=${PROGRESS}% step=${STEP}"
  if [[ "${STATUS}" == "completed" ]]; then
    VIDEO_URL="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("video_url") or "")' <<<"${JOB_JSON}")"
    break
  fi
  if [[ "${STATUS}" == "failed" ]]; then
    echo "FAIL: Pipeline job failed: ${JOB_JSON}" >&2
    exit 1
  fi
  sleep 3
done

if [[ -z "${VIDEO_URL}" ]]; then
  echo "FAIL: Timed out or missing video_url for job ${JOB_ID}" >&2
  exit 1
fi

if [[ "${VIDEO_URL}" != http* ]]; then
  VIDEO_URL="${CLOUD_RUN_URL}${VIDEO_URL}"
fi

echo "==> 5. Verifying MP4 download at ${VIDEO_URL}..."
VIDEO_HEADERS="$(curl -sSLI "${VIDEO_URL}")"
VIDEO_CODE="$(curl -sSL -o /tmp/rf_smoke.mp4 -w "%{http_code}" "${VIDEO_URL}")"
if [[ "${VIDEO_CODE}" != "200" ]]; then
  echo "FAIL: Expected HTTP 200 for video_url, got ${VIDEO_CODE}" >&2
  exit 1
fi
if ! grep -qi "video/mp4" <<<"${VIDEO_HEADERS}"; then
  echo "FAIL: video_url did not advertise video/mp4 Content-Type" >&2
  echo "${VIDEO_HEADERS}" >&2
  exit 1
fi
BYTES="$(wc -c < /tmp/rf_smoke.mp4)"
echo "PASS: Cloud Run smoke test succeeded! Rendered MP4 (${BYTES} bytes) served with HTTP 200 (video/mp4)."
