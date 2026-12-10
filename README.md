# ReelFactory AI — Curiosity.exe Vertical Video Studio

Zero-investment, open-source AI-assisted short-video production platform for generating complete **1080×1920 (9:16, H.264, 30 FPS)** Instagram Reels, YouTube Shorts, and Facebook Reels without manual timeline editing.

Optimized for **8 GB RAM laptops with no GPU**.

---

## Current Milestone Status

**Milestone 1 (Complete & Verified):**
1. Open the SaaS dark-mode dashboard (`/dashboard`)
2. Enter a custom topic or discover non-duplicate topics (`/topics`)
3. Generate or edit/approve a 30–45s structured script (`/scripts` or `/studio`)
4. Generate or import 6 vertical 1080×1920 scene images (`/studio`)
5. Generate English voiceover MP3 + synchronized word-highlighted subtitles (`/studio`)
6. Automatically assemble zoom/pan motion, transitions, music, SFX & subtitles via FFmpeg (no default watermark)
7. Preview and download the finished vertical MP4 (`/studio` and `/library`)

*Phase 9 (5-video sequential batch queue) and automated calendar publishing are intentionally held behind Milestone 1 verification.*

---

## Architecture & Technology Stack

- **Frontend (`frontend/`):** Next.js 15 (App Router), TypeScript, Tailwind CSS, Lucide Icons (Netlify CDN)
- **Backend (`backend/`):** Python 3.12, FastAPI, Uvicorn, dual **SQLite (`WAL`)** & **Cloud SQL PostgreSQL** (`psycopg[binary,pool]`)
- **Storage & Async Workers:** Local persistent storage + **Google Cloud Storage (`GCS_BUCKET`)** & **S3/R2** hydration, plus **Google Cloud Tasks (`QUEUE_MODE=cloud_tasks`)** for stateless Cloud Run FFmpeg renders
- **Video Engine:** FFmpeg (`imageio-ffmpeg` bundled fallback or system `ffmpeg`), supporting both **AI Reels Generator (`9:16`)** and **Clip Video Editor (`9:16`, `16:9`, `1:1`)**
- **Voiceover:** `edge-tts` (free Microsoft Edge neural voices + WordBoundary timestamps) with offline `pyttsx3` Windows SAPI5 fallback
- **Subtitles:** `faster-whisper` (`tiny.en`, CPU `int8` ~150–300 MB RAM) with WordBoundary & script alignment fallback; exports `.srt` and `.ass`
- **Image Processing:** Pillow (`1080×1920` smart vertical fitting, EXIF correction, local studio card renderer)

---

## Free-Tier Limitations & Transparency

No paid APIs are mandatory. Every external dependency has an honest free or local alternative:

| Capability | Free / Local Options | Known Free-Tier Limitations |
|---|---|---|
| **Topic & Script AI** | Google Gemini Free Tier (`GEMINI_API_KEY`), Local Ollama (`qwen2.5:3b`), or Wikipedia Public API | Gemini free tier is rate-limited (RPM/RPD quotas vary by model/region). Ollama requires ~2–3 GB RAM for 3B quantized models. Wikipedia mode synthesizes factual outlines without creative LLM phrasing. |
| **Visuals (6 Scenes)** | User image upload (single or 6-file batch), NASA Images API, Wikimedia Commons API, Local Pillow Studio Renderer, optional Hugging Face (`HF_API_TOKEN`) | Free AI image APIs (e.g., Hugging Face Inference) enforce strict monthly credits/rate limits and cold-start queues. Local Pillow Studio & NASA/Wikimedia require zero API keys. |
| **Voiceover** | `edge-tts` neural voices, offline Windows SAPI5 (`pyttsx3`) | `edge-tts` depends on Microsoft Edge's public online endpoint (no SLA, requires internet). Offline SAPI works without internet with classic OS voices. |
| **Subtitles** | `faster-whisper` (`tiny.en` `int8` CPU) or TTS WordBoundary timing | First `faster-whisper` run downloads ~75 MB model weights from Hugging Face. |

---

## Installation & Running Locally (Windows PowerShell)

### 1. Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
copy ..\.env.example .env
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend Setup
```powershell
cd frontend
npm.cmd install
copy .env.local.example .env.local
npm.cmd run dev
```

Open **http://localhost:3000** in your browser.

### 3. Running Automated Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

### 4. Local Ollama AI Engine (Optional / Recommended Offline Mode)
```powershell
winget install -e --id Ollama.Ollama
ollama pull qwen2.5:3b
```
Ollama stays bound to `127.0.0.1:11434` locally (never exposed publicly) and is accessed through `/api/ai/generate`.

### 5. Docker Compose Stack (Local / VPS)
```powershell
copy .env.example .env
# Edit .env to set API_AUTH_TOKEN and optional GEMINI_API_KEY
docker compose up -d --build
```
Nginx exposes the unified app on port `80` (`APP_PORT`), routing `/api/*` and `/media/*` to FastAPI and `/` to Next.js while keeping SQLite and Ollama strictly internal on `reelfactory-net`.

### 6. Google Cloud Production Migration & Deployment (Mobile / Laptop-Off Ready)
To run backend, PostgreSQL, media storage, and Ollama remotely in GCP (connecting Netlify HTTPS frontend to Cloud Run HTTPS):
```powershell
# 1. Install & initialize Google Cloud SDK (https://cloud.google.com/sdk/docs/install)
gcloud init
gcloud auth application-default login

# 2A. Recommended $0/mo Always-Free Stack (free Neon/Supabase Postgres + GCP Always Free Cloud Run/GCS/Tasks):
.\deploy\gcp\deploy_gcp.ps1 -ProjectId "<YOUR_GCP_PROJECT_ID>" -ZeroCost -DatabaseUrl "<FREE_POSTGRES_URL>"

# 2B. Or full managed Cloud SQL Stack (~$9-$12/mo Cloud SQL db-f1-micro; Ollama VM opt-in via -WithOllamaVm):
# .\deploy\gcp\deploy_gcp.ps1 -ProjectId "<YOUR_GCP_PROJECT_ID>" -Region "us-central1"

# 3. Migrate existing local SQLite rows & media files into Cloud SQL + GCS non-destructively
cd backend
.\.venv\Scripts\python.exe scripts\migrate_sqlite_to_postgres.py --database-url "<POSTGRES_URL>" --upload-gcs

# 4. Point Netlify NEXT_PUBLIC_API_BASE_URL to your Cloud Run HTTPS URL and trigger production rebuild
.\deploy\configure_netlify.ps1 -ApiBaseUrl "https://<YOUR_CLOUD_RUN_URL>"
```
CI/CD is defined in [cloudbuild.yaml](cloudbuild.yaml) (`pytest` -> Docker build -> Artifact Registry push -> Cloud Run revision).

### 7. Cloud Rollback Strategy & Estimated Monthly Cost
- **Backend Rollback (Cloud Run):** Every deploy creates an immutable revision (`gcloud run revisions list --service=reelfactory-api --region=us-central1`). Roll back immediately without rebuilding:
  `gcloud run services update-traffic reelfactory-api --region=us-central1 --to-revisions=<PREVIOUS_REVISION>=100`
- **Database Safety:** Cloud SQL PostgreSQL runs automated daily backups + Point-in-Time Recovery (PITR); `migrate_sqlite_to_postgres.py` uses non-destructive `ON CONFLICT` inserts.
- **Estimated GCP Monthly Cost (`us-central1`, light creator/SMB usage):**
  - Cloud Run (`reelfactory-api`, scale-to-zero `min-instances=0`, `4Gi / 2 vCPU`): ~\$0–\$15/mo within free tier / pay-per-request
  - Cloud SQL Postgres 16 (`db-f1-micro` shared core, 10 GB SSD, always-on): ~\$9–\$12/mo (or \$0/mo via `-SkipCloudSql -DatabaseUrl "<NEON_OR_SUPABASE_URL>"`)
  - Private GCS Bucket + Cloud Tasks + Secret Manager + Artifact Registry: ~\$0–\$3/mo
  - Private Ollama GCE VM (`e2-standard-4`, 4 vCPU / 16 GB RAM CPU, **opt-in via `-WithOllamaVm`**): ~\$97/mo if running 24/7 (disabled by default to keep baseline cost ~\$12–\$25/mo)
