#!/usr/bin/env bash
set -euo pipefail

# Cost-aware GCP Cloud Run Deployment Script for ReelFactory AI
# Prerequisites:
#   1. Google Cloud SDK (`gcloud`) installed & authenticated (`gcloud auth login`)
#   2. Billing enabled on your GCP project
#   3. Set GCP_PROJECT_ID (or run `gcloud config set project <id>`)
#
# Quick Secret Manager Setup (run once before deploying, replace placeholder values):
#   printf "%s" "YOUR_GEMINI_API_KEY" | gcloud secrets create reelfactory-gemini-api-key --data-file=-
#   printf "%s" "YOUR_OPENAI_API_KEY" | gcloud secrets create reelfactory-openai-api-key --data-file=-
#   printf "%s" "YOUR_PEXELS_API_KEY" | gcloud secrets create reelfactory-pexels-api-key --data-file=-
#   printf "%s" "YOUR_JWT_SECRET_KEY" | gcloud secrets create reelfactory-jwt-secret-key --data-file=-
#
# Or pass inline env overrides on Cloud Run deploy:
#   gcloud run services update reelfactory-api --region=us-central1 \
#     --update-env-vars="GEMINI_API_KEY=...,OPENAI_API_KEY=...,PEXELS_API_KEY=...,JWT_SECRET_KEY=..."

export CLOUDSDK_METRICS_ENVIRONMENT="${CLOUDSDK_METRICS_ENVIRONMENT:-datacloud.antigravity}"

PROJECT_ID="${GCP_PROJECT_ID:-$(gcloud config get-value project 2>/dev/null || true)}"
REGION="${GCP_REGION:-us-central1}"
ZONE="${GCP_ZONE:-${REGION}-a}"
FRONTEND_ORIGIN="${FRONTEND_ORIGIN:-https://reelfactory-ai.netlify.app}"
SERVICE_NAME="${CLOUD_RUN_SERVICE:-reelfactory-api}"
REPO_NAME="${ARTIFACT_REPO:-reelfactory}"
SQL_INSTANCE="${CLOUD_SQL_INSTANCE:-reelfactory-pg}"
SQL_DB="${CLOUD_SQL_DB:-reelfactory}"
SQL_USER="${CLOUD_SQL_USER:-reelfactory}"
GCS_BUCKET="${GCS_BUCKET:-${PROJECT_ID}-reelfactory-media}"
TASKS_QUEUE="${CLOUD_TASKS_QUEUE:-reelfactory-renders}"
VPC_CONNECTOR="${VPC_CONNECTOR_NAME:-reelfactory-vpc-conn}"
OLLAMA_VM="${OLLAMA_VM_NAME:-reelfactory-ollama-vm}"
OLLAMA_MODEL="${OLLAMA_MODEL:-qwen2.5:3b}"
DEPLOY_CLOUD_SQL="${DEPLOY_CLOUD_SQL:-true}"
# Ollama VM stays OPT-IN (false by default) to avoid unintended ~$97/mo compute charges.
DEPLOY_OLLAMA_VM="${DEPLOY_OLLAMA_VM:-false}"
ZERO_COST="${ZERO_COST:-false}"
AUTO_APPROVE="${AUTO_APPROVE:-false}"

if [[ "${ZERO_COST}" == "true" ]]; then
  DEPLOY_CLOUD_SQL="false"
  DEPLOY_OLLAMA_VM="false"
  if [[ "${REGION}" != "us-central1" && "${REGION}" != "us-west1" && "${REGION}" != "us-east1" ]]; then
    echo "NOTE: Switching region from '${REGION}' to 'us-central1' for GCP Always Free tier."
    REGION="us-central1"
  fi
fi

CLOUD_RUN_CPU="2"
CLOUD_RUN_MEM="4Gi"
CLOUD_RUN_MAX="3"
CPU_THROTTLE_FLAG=("--no-cpu-throttling")
if [[ "${ZERO_COST}" == "true" ]]; then
  CLOUD_RUN_CPU="2"
  CLOUD_RUN_MEM="4Gi"
  CLOUD_RUN_MAX="3"
  CPU_THROTTLE_FLAG=("--no-cpu-throttling")
fi

if [[ -z "${PROJECT_ID}" ]]; then
  echo "ERROR: GCP_PROJECT_ID is empty. Run 'export GCP_PROJECT_ID=your-project-id' first." >&2
  exit 1
fi

echo "==> Planned GCP Resources & Cost Preview (Project: ${PROJECT_ID}, Region: ${REGION})"
echo "  - Cloud Run (${SERVICE_NAME}): 4Gi RAM / 2 vCPU, min-instances=0 (scale-to-zero, ~\$0-\$15/mo)"
echo "  - Private GCS Bucket (gs://${GCS_BUCKET}) + Cloud Tasks + Secret Manager + Artifact Registry (~\$0-\$3/mo)"
if [[ "${DEPLOY_CLOUD_SQL}" == "true" ]]; then
  echo "  - Cloud SQL Postgres 16 (${SQL_INSTANCE}, db-f1-micro, always-on): ~\$9-\$12/mo"
fi
if [[ "${DEPLOY_OLLAMA_VM}" == "true" ]]; then
  echo "  - Private GCE Ollama VM (${OLLAMA_VM}, e2-standard-4, always-on): ~\$97/mo"
else
  echo "  - Private GCE Ollama VM: SKIPPED (set DEPLOY_OLLAMA_VM=true to provision)"
fi

if [[ "${AUTO_APPROVE}" != "true" ]]; then
  read -r -p "Proceed with GCP provisioning? [y/N]: " ans
  if [[ ! "${ans}" =~ ^[Yy]$ ]]; then
    echo "Aborted cleanly without modifying GCP resources."
    exit 0
  fi
fi

gcloud config set project "${PROJECT_ID}"

echo "==> Enabling required GCP APIs..."
APIS=(
  run.googleapis.com
  cloudbuild.googleapis.com
  artifactregistry.googleapis.com
  storage.googleapis.com
  cloudtasks.googleapis.com
  secretmanager.googleapis.com
  logging.googleapis.com
  monitoring.googleapis.com
)
if [[ "${DEPLOY_CLOUD_SQL}" == "true" ]]; then
  APIS+=(sqladmin.googleapis.com)
fi
if [[ "${DEPLOY_OLLAMA_VM}" == "true" ]]; then
  APIS+=(compute.googleapis.com vpcaccess.googleapis.com)
fi
gcloud services enable "${APIS[@]}"

PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')"
RUNTIME_SA="${SERVICE_ACCOUNT_EMAIL:-${PROJECT_NUMBER}-compute@developer.gserviceaccount.com}"

upsert_secret() {
  local name="$1"
  local value="$2"
  if ! gcloud secrets describe "${name}" >/dev/null 2>&1; then
    printf "%s" "${value}" | gcloud secrets create "${name}" --replication-policy="automatic" --data-file=-
  else
    printf "%s" "${value}" | gcloud secrets versions add "${name}" --data-file=-
  fi
  gcloud secrets add-iam-policy-binding "${name}" \
    --member="serviceAccount:${RUNTIME_SA}" \
    --role="roles/secretmanager.secretAccessor" >/dev/null
}

rand_hex() {
  openssl rand -hex 24
}

API_AUTH_TOKEN="${API_AUTH_TOKEN:-$(rand_hex)}"
INTERNAL_TASK_SECRET="${INTERNAL_TASK_SECRET:-$(rand_hex)}"
MEDIA_SIGNING_SECRET="${MEDIA_SIGNING_SECRET:-$(rand_hex)}"
OLLAMA_API_KEY="${OLLAMA_API_KEY:-$(rand_hex)}"
SQL_PASSWORD="${CLOUD_SQL_PASSWORD:-$(rand_hex)}"

echo "==> Provisioning Artifact Registry repo (${REPO_NAME})..."
if ! gcloud artifacts repositories describe "${REPO_NAME}" --location="${REGION}" >/dev/null 2>&1; then
  gcloud artifacts repositories create "${REPO_NAME}" \
    --repository-format=docker \
    --location="${REGION}" \
    --description="ReelFactory AI container images"
fi

echo "==> Provisioning Private GCS Bucket (gs://${GCS_BUCKET})..."
if ! gcloud storage buckets describe "gs://${GCS_BUCKET}" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://${GCS_BUCKET}" --location="${REGION}" --uniform-bucket-level-access --public-access-prevention
fi
gcloud storage buckets add-iam-policy-binding "gs://${GCS_BUCKET}" \
  --member="serviceAccount:${RUNTIME_SA}" \
  --role="roles/storage.objectAdmin" >/dev/null

DATABASE_URL="${DATABASE_URL:-}"
SQL_FLAG=()
if [[ "${DEPLOY_CLOUD_SQL}" == "true" ]]; then
  echo "==> Provisioning Cloud SQL PostgreSQL 16 (${SQL_INSTANCE})..."
  if ! gcloud sql instances describe "${SQL_INSTANCE}" >/dev/null 2>&1; then
    gcloud sql instances create "${SQL_INSTANCE}" \
      --database-version=POSTGRES_16 \
      --tier=db-f1-micro \
      --region="${REGION}" \
      --backup-start-time=03:00 \
      --enable-point-in-time-recovery \
      --storage-size=10GB \
      --storage-auto-increase
  fi
  if ! gcloud sql databases describe "${SQL_DB}" --instance="${SQL_INSTANCE}" >/dev/null 2>&1; then
    gcloud sql databases create "${SQL_DB}" --instance="${SQL_INSTANCE}"
  fi
  if ! gcloud sql users list --instance="${SQL_INSTANCE}" --format="value(name)" | grep -Fxq "${SQL_USER}"; then
    gcloud sql users create "${SQL_USER}" --instance="${SQL_INSTANCE}" --password="${SQL_PASSWORD}"
  else
    gcloud sql users set-password "${SQL_USER}" --instance="${SQL_INSTANCE}" --password="${SQL_PASSWORD}"
  fi
  SQL_CONNECTION_NAME="${PROJECT_ID}:${REGION}:${SQL_INSTANCE}"
  DATABASE_URL="postgresql://${SQL_USER}:${SQL_PASSWORD}@/${SQL_DB}?host=/cloudsql/${SQL_CONNECTION_NAME}"
  SQL_FLAG=(--add-cloudsql-instances="${SQL_CONNECTION_NAME}")
fi

if [[ -z "${DATABASE_URL}" ]]; then
  echo "ERROR: DATABASE_URL must be provided when DEPLOY_CLOUD_SQL=false." >&2
  exit 1
fi

echo "==> Storing secrets in Google Secret Manager..."
upsert_secret "reelfactory-database-url" "${DATABASE_URL}"
upsert_secret "reelfactory-api-auth-token" "${API_AUTH_TOKEN}"
upsert_secret "reelfactory-internal-task-secret" "${INTERNAL_TASK_SECRET}"
upsert_secret "reelfactory-media-signing-secret" "${MEDIA_SIGNING_SECRET}"
if [[ -n "${GEMINI_API_KEY:-}" ]]; then
  upsert_secret "reelfactory-gemini-api-key" "${GEMINI_API_KEY}"
fi

echo "==> Creating Cloud Tasks queue (${TASKS_QUEUE})..."
if ! gcloud tasks queues describe "${TASKS_QUEUE}" --location="${REGION}" >/dev/null 2>&1; then
  gcloud tasks queues create "${TASKS_QUEUE}" \
    --location="${REGION}" \
    --max-concurrent-dispatches=2 \
    --max-attempts=3
fi

OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-}"
VPC_FLAG=()
SECRET_BINDINGS="DATABASE_URL=reelfactory-database-url:latest,API_AUTH_TOKEN=reelfactory-api-auth-token:latest,INTERNAL_TASK_SECRET=reelfactory-internal-task-secret:latest,MEDIA_SIGNING_SECRET=reelfactory-media-signing-secret:latest"

if [[ "${DEPLOY_OLLAMA_VM}" == "true" ]]; then
  echo "==> Configuring Serverless VPC Connector + private GCE Ollama VM (${OLLAMA_VM})..."
  upsert_secret "reelfactory-ollama-api-key" "${OLLAMA_API_KEY}"
  SECRET_BINDINGS="${SECRET_BINDINGS},OLLAMA_API_KEY=reelfactory-ollama-api-key:latest"

  if ! gcloud compute networks vpc-access connectors describe "${VPC_CONNECTOR}" --region="${REGION}" >/dev/null 2>&1; then
    gcloud compute networks vpc-access connectors create "${VPC_CONNECTOR}" \
      --region="${REGION}" \
      --network=default \
      --range=10.8.0.0/28
  fi
  VPC_FLAG=(--vpc-connector="${VPC_CONNECTOR}" --vpc-egress=private-ranges-only)

  if ! gcloud compute firewall-rules describe allow-internal-ollama-proxy >/dev/null 2>&1; then
    gcloud compute firewall-rules create allow-internal-ollama-proxy \
      --network=default \
      --allow=tcp:8080 \
      --source-ranges=10.8.0.0/28,10.128.0.0/9 \
      --target-tags=reelfactory-ollama
  fi

  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  if ! gcloud compute instances describe "${OLLAMA_VM}" --zone="${ZONE}" >/dev/null 2>&1; then
    gcloud compute instances create "${OLLAMA_VM}" \
      --zone="${ZONE}" \
      --machine-type=e2-standard-4 \
      --boot-disk-size=50GB \
      --boot-disk-type=pd-ssd \
      --image-family=ubuntu-2204-lts \
      --image-project=ubuntu-os-cloud \
      --tags=reelfactory-ollama \
      --metadata="ollama-model=${OLLAMA_MODEL},ollama-api-key=${OLLAMA_API_KEY}" \
      --metadata-from-file="startup-script=${SCRIPT_DIR}/ollama-vm-startup.sh"
  fi

  VM_INTERNAL_IP="$(gcloud compute instances describe "${OLLAMA_VM}" --zone="${ZONE}" --format='get(networkInterfaces[0].networkIP)')"
  OLLAMA_BASE_URL="http://${VM_INTERNAL_IP}:8080"
fi

if gcloud secrets describe "reelfactory-gemini-api-key" >/dev/null 2>&1; then
  SECRET_BINDINGS="${SECRET_BINDINGS},GEMINI_API_KEY=reelfactory-gemini-api-key:latest"
fi
if gcloud secrets describe "reelfactory-openai-api-key" >/dev/null 2>&1; then
  SECRET_BINDINGS="${SECRET_BINDINGS},OPENAI_API_KEY=reelfactory-openai-api-key:latest"
fi
if gcloud secrets describe "reelfactory-pexels-api-key" >/dev/null 2>&1; then
  SECRET_BINDINGS="${SECRET_BINDINGS},PEXELS_API_KEY=reelfactory-pexels-api-key:latest"
fi
if gcloud secrets describe "reelfactory-jwt-secret-key" >/dev/null 2>&1; then
  SECRET_BINDINGS="${SECRET_BINDINGS},JWT_SECRET_KEY=reelfactory-jwt-secret-key:latest"
fi

IMAGE_URI="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO_NAME}/reelfactory-api:latest"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(cd "${SCRIPT_DIR}/../../backend" && pwd)"

echo "==> Building backend container with Cloud Build..."
gcloud builds submit "${BACKEND_DIR}" --tag "${IMAGE_URI}"

echo "==> Deploying Cloud Run service (${SERVICE_NAME})..."
gcloud run deploy "${SERVICE_NAME}" \
  --image="${IMAGE_URI}" \
  --region="${REGION}" \
  --platform=managed \
  --allow-unauthenticated \
  --port=8080 \
  --memory="${CLOUD_RUN_MEM}" \
  --cpu="${CLOUD_RUN_CPU}" \
  --timeout=900 \
  --cpu-boost \
  "${CPU_THROTTLE_FLAG[@]}" \
  --min-instances=0 \
  --max-instances="${CLOUD_RUN_MAX}" \
  "${SQL_FLAG[@]}" \
  "${VPC_FLAG[@]}" \
  --set-env-vars="ENVIRONMENT=production,REQUIRE_USER_AUTH=false,QUEUE_MODE=local,GCS_BUCKET=${GCS_BUCKET},GCS_BUCKET_NAME=${GCS_BUCKET},GCP_PROJECT_ID=${PROJECT_ID},GCP_REGION=${REGION},CLOUD_TASKS_QUEUE=${TASKS_QUEUE},FRONTEND_ORIGIN=${FRONTEND_ORIGIN},OLLAMA_BASE_URL=${OLLAMA_BASE_URL},OLLAMA_MODEL=${OLLAMA_MODEL},SERVICE_ACCOUNT_EMAIL=${RUNTIME_SA},LOG_LEVEL=INFO" \
  --set-secrets="${SECRET_BINDINGS}"

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --region="${REGION}" --format='value(status.url)')"
gcloud run services update "${SERVICE_NAME}" \
  --region="${REGION}" \
  --update-env-vars="CLOUD_RUN_SERVICE_URL=${SERVICE_URL}"

echo ""
echo "=========================================================="
echo "GCP Backend Deployment Complete"
echo "Cloud Run URL  : ${SERVICE_URL}"
echo "Health Endpoint: ${SERVICE_URL}/health"
echo "Private GCS    : gs://${GCS_BUCKET}"
echo "Ollama Endpoint: ${OLLAMA_BASE_URL:-disabled (using Gemini / Wikimedia)}"
echo ""
echo "Next steps:"
echo "  1. Migrate SQLite/assets: python backend/scripts/migrate_sqlite_to_postgres.py --upload-gcs"
echo "  2. Update Netlify NEXT_PUBLIC_API_BASE_URL=${SERVICE_URL} and redeploy frontend."
echo "=========================================================="
