#!/usr/bin/env bash
set -euo pipefail

# Startup script for Compute Engine Ollama VM.
# Keeps raw Ollama bound to 127.0.0.1:11434 and serves authenticated TLS/HTTP proxy on :8080 (VPC-only).

export DEBIAN_FRONTEND=noninteractive
METADATA_URL="http://metadata.google.internal/computeMetadata/v1/instance/attributes"
HEADER="Metadata-Flavor: Google"

fetch_attr() {
  local key="$1"
  local default="$2"
  curl -sf -H "${HEADER}" "${METADATA_URL}/${key}" || echo "${default}"
}

OLLAMA_MODEL="$(fetch_attr ollama-model qwen2.5:3b)"
OLLAMA_API_KEY="$(fetch_attr ollama-api-key '')"

apt-get update -y
apt-get install -y --no-install-recommends curl ca-certificates nginx

# Persistent model storage under /var/lib/ollama
mkdir -p /var/lib/ollama/models
if ! id -u ollama >/dev/null 2>&1; then
  useradd -r -s /bin/false -U -m -d /var/lib/ollama ollama || true
fi
chown -R ollama:ollama /var/lib/ollama

if ! command -v ollama >/dev/null 2>&1; then
  curl -fsSL https://ollama.com/install.sh | sh
fi

mkdir -p /etc/systemd/system/ollama.service.d
cat >/etc/systemd/system/ollama.service.d/override.conf <<'EOF'
[Service]
Environment="OLLAMA_HOST=127.0.0.1:11434"
Environment="OLLAMA_MODELS=/var/lib/ollama/models"
Environment="OLLAMA_KEEP_ALIVE=15m"
Restart=always
RestartSec=3
EOF

systemctl daemon-reload
systemctl enable ollama
systemctl restart ollama

for _ in $(seq 1 30); do
  if curl -sf http://127.0.0.1:11434/api/version >/dev/null; then
    break
  fi
  sleep 2
done

# Pull the configured quantized model once onto persistent disk
if ! ollama list | awk '{print $1}' | grep -Fxq "${OLLAMA_MODEL}"; then
  ollama pull "${OLLAMA_MODEL}"
fi

# Authenticated internal reverse proxy on port 8080 (port 11434 never exposed off-host)
cat >/etc/nginx/sites-available/ollama-gateway <<EOF
server {
    listen 8080 default_server;
    server_name _;

    client_max_body_size 2m;

    location = /healthz {
        access_log off;
        return 200 "ok\n";
    }

    location / {
        if (\$http_authorization != "Bearer ${OLLAMA_API_KEY}") {
            return 401 '{"detail":"Unauthorized Ollama gateway token"}';
        }
        proxy_pass http://127.0.0.1:11434;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }
}
EOF

ln -sf /etc/nginx/sites-available/ollama-gateway /etc/nginx/sites-enabled/ollama-gateway
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl enable nginx
systemctl restart nginx
