# Cost-aware GCP Infrastructure & Deployment script (Windows PowerShell 5.1)
param(
    [string]$ProjectId = $env:GCP_PROJECT_ID,
    [string]$Region = $(if ($env:GCP_REGION) { $env:GCP_REGION } else { "us-central1" }),
    [string]$FrontendOrigin = $(if ($env:FRONTEND_ORIGIN) { $env:FRONTEND_ORIGIN } else { "https://reelfactory-ai.netlify.app" }),
    [string]$OllamaModel = $(if ($env:OLLAMA_MODEL) { $env:OLLAMA_MODEL } else { "qwen2.5:3b" }),
    [string]$DatabaseUrl = $env:DATABASE_URL,
    [switch]$ZeroCost,
    [switch]$SkipCloudSql,
    [switch]$WithOllamaVm,
    [switch]$AutoApprove
)

$ErrorActionPreference = "Stop"
$env:CLOUDSDK_METRICS_ENVIRONMENT = "datacloud.antigravity"

if ($ZeroCost) {
    $SkipCloudSql = $true
    $WithOllamaVm = $false
    $AllowedFreeRegions = @("us-central1", "us-west1", "us-east1")
    if ($AllowedFreeRegions -notcontains $Region) {
        Write-Warning "Switching region from '$Region' to 'us-central1' to stay inside GCP Always Free Storage/Cloud Run tier."
        $Region = "us-central1"
    }
}

$CloudRunCpu = if ($ZeroCost) { "1" } else { "2" }
$CloudRunMem = if ($ZeroCost) { "2Gi" } else { "4Gi" }
$CloudRunMaxInstances = if ($ZeroCost) { "2" } else { "4" }

if (-not (Get-Command gcloud -ErrorAction SilentlyContinue)) {
    throw "Google Cloud SDK (gcloud) is not installed on PATH. Install from https://cloud.google.com/sdk/docs/install and run 'gcloud init'."
}

if (-not $ProjectId) {
    $ProjectId = (gcloud config get-value project 2>$null | Out-String).Trim()
}
if (-not $ProjectId) {
    throw "GCP Project ID is missing. Pass -ProjectId <your-project-id> or run 'gcloud config set project <id>'."
}

$Zone = "$Region-a"
$ServiceName = "reelfactory-api"
$RepoName = "reelfactory"
$SqlInstance = "reelfactory-pg"
$SqlDb = "reelfactory"
$SqlUser = "reelfactory"
$GcsBucket = "$ProjectId-reelfactory-media"
$TasksQueue = "reelfactory-renders"
$VpcConnector = "reelfactory-vpc-conn"
$OllamaVm = "reelfactory-ollama-vm"

$RunCostNote = if ($ZeroCost) { "`$0/mo within Always Free (50 compute-hrs, 2M req/mo)" } else { "~`$0-`$15/mo" }
Write-Host "==> Planned GCP Resources & Estimated Monthly Cost (Project: $ProjectId, Region: $Region)"
Write-Host "  - Cloud Run ($ServiceName, $CloudRunMem / $CloudRunCpu vCPU, min-instances=0 scale-to-zero): $RunCostNote"
Write-Host "  - Private GCS Bucket (gs://$GcsBucket, 5 GB Always Free in $Region) + Cloud Tasks (1M ops/mo free) + Secret Manager (<=5 secrets free): `$0/mo within free tier"
if (-not $SkipCloudSql) {
    Write-Host "  - Cloud SQL Postgres 16 ($SqlInstance, db-f1-micro, always-on): ~`$9-`$12/mo"
} else {
    Write-Host "  - Cloud SQL: SKIPPED (`$0/mo using external Neon/Supabase Postgres free tier)"
}
if ($WithOllamaVm) {
    Write-Host "  - Private GCE Ollama VM ($OllamaVm, e2-standard-4, always-on): ~`$97/mo"
} else {
    Write-Host "  - Private GCE Ollama VM: SKIPPED (`$0/mo - using Gemini Free Tier / Wikimedia)"
}

if (-not $AutoApprove) {
    $reply = Read-Host "Proceed with GCP resource provisioning? [y/N]"
    if ($reply -notmatch "^[Yy]$") {
        Write-Host "Aborted cleanly without provisioning resources."
        return
    }
}

function New-RandomHex {
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    ($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
}

function Upsert-Secret($SecretName, $SecretValue, $RuntimeSa) {
    $tmp = [System.IO.Path]::GetTempFileName()
    [System.IO.File]::WriteAllText($tmp, $SecretValue)
    try {
        gcloud secrets describe $SecretName *> $null
        if ($LASTEXITCODE -ne 0) {
            gcloud secrets create $SecretName --replication-policy="automatic" --data-file="$tmp"
        } else {
            gcloud secrets versions add $SecretName --data-file="$tmp"
        }
        gcloud secrets add-iam-policy-binding $SecretName `
            --member="serviceAccount:$RuntimeSa" `
            --role="roles/secretmanager.secretAccessor" *> $null
    } finally {
        Remove-Item $tmp -Force -ErrorAction SilentlyContinue
    }
}

gcloud config set project $ProjectId

$Apis = @(
    "run.googleapis.com",
    "cloudbuild.googleapis.com",
    "artifactregistry.googleapis.com",
    "storage.googleapis.com",
    "cloudtasks.googleapis.com",
    "secretmanager.googleapis.com",
    "logging.googleapis.com",
    "monitoring.googleapis.com"
)
if (-not $SkipCloudSql) { $Apis += "sqladmin.googleapis.com" }
if ($WithOllamaVm) { $Apis += @("compute.googleapis.com", "vpcaccess.googleapis.com") }
& gcloud services enable @Apis

$ProjectNumber = (gcloud projects describe $ProjectId --format="value(projectNumber)").Trim()
$RuntimeSa = if ($env:SERVICE_ACCOUNT_EMAIL) { $env:SERVICE_ACCOUNT_EMAIL } else { "$ProjectNumber-compute@developer.gserviceaccount.com" }

$ApiAuthToken = if ($env:API_AUTH_TOKEN) { $env:API_AUTH_TOKEN } else { New-RandomHex }
$InternalTaskSecret = if ($env:INTERNAL_TASK_SECRET) { $env:INTERNAL_TASK_SECRET } else { New-RandomHex }
$MediaSigningSecret = if ($env:MEDIA_SIGNING_SECRET) { $env:MEDIA_SIGNING_SECRET } else { New-RandomHex }
$OllamaApiKey = if ($env:OLLAMA_API_KEY) { $env:OLLAMA_API_KEY } else { New-RandomHex }
$SqlPassword = if ($env:CLOUD_SQL_PASSWORD) { $env:CLOUD_SQL_PASSWORD } else { New-RandomHex }

gcloud artifacts repositories describe $RepoName --location="$Region" *> $null
if ($LASTEXITCODE -ne 0) {
    gcloud artifacts repositories create $RepoName --repository-format=docker --location="$Region"
}

gcloud storage buckets describe "gs://$GcsBucket" *> $null
if ($LASTEXITCODE -ne 0) {
    gcloud storage buckets create "gs://$GcsBucket" --location="$Region" --uniform-bucket-level-access --public-access-prevention
}
gcloud storage buckets add-iam-policy-binding "gs://$GcsBucket" --member="serviceAccount:$RuntimeSa" --role="roles/storage.objectAdmin" *> $null

$SqlArgs = @()
if (-not $SkipCloudSql) {
    gcloud sql instances describe $SqlInstance *> $null
    if ($LASTEXITCODE -ne 0) {
        gcloud sql instances create $SqlInstance `
            --database-version=POSTGRES_16 `
            --tier=db-f1-micro `
            --region="$Region" `
            --backup-start-time=03:00 `
            --enable-point-in-time-recovery `
            --storage-size=10GB `
            --storage-auto-increase
    }
    gcloud sql databases describe $SqlDb --instance="$SqlInstance" *> $null
    if ($LASTEXITCODE -ne 0) {
        gcloud sql databases create $SqlDb --instance="$SqlInstance"
    }
    $ExistingUsers = (gcloud sql users list --instance="$SqlInstance" --format="value(name)") -split "`r?`n"
    if ($ExistingUsers -contains $SqlUser) {
        gcloud sql users set-password $SqlUser --instance="$SqlInstance" --password="$SqlPassword"
    } else {
        gcloud sql users create $SqlUser --instance="$SqlInstance" --password="$SqlPassword"
    }
    $SqlConnectionName = "${ProjectId}:${Region}:${SqlInstance}"
    $DatabaseUrl = "postgresql://${SqlUser}:${SqlPassword}@/${SqlDb}?host=/cloudsql/${SqlConnectionName}"
    $SqlArgs = @("--add-cloudsql-instances=$SqlConnectionName")
}

if (-not $DatabaseUrl) {
    throw "DatabaseUrl is required when -SkipCloudSql is passed."
}

Upsert-Secret "reelfactory-database-url" $DatabaseUrl $RuntimeSa
Upsert-Secret "reelfactory-api-auth-token" $ApiAuthToken $RuntimeSa
Upsert-Secret "reelfactory-internal-task-secret" $InternalTaskSecret $RuntimeSa
Upsert-Secret "reelfactory-media-signing-secret" $MediaSigningSecret $RuntimeSa
if ($env:GEMINI_API_KEY) {
    Upsert-Secret "reelfactory-gemini-api-key" $env:GEMINI_API_KEY $RuntimeSa
}

gcloud tasks queues describe $TasksQueue --location="$Region" *> $null
if ($LASTEXITCODE -ne 0) {
    gcloud tasks queues create $TasksQueue --location="$Region" --max-concurrent-dispatches=2 --max-attempts=3
}

$OllamaBaseUrl = if ($env:OLLAMA_BASE_URL) { $env:OLLAMA_BASE_URL } else { "" }
$VpcArgs = @()
$SecretBindings = "DATABASE_URL=reelfactory-database-url:latest,API_AUTH_TOKEN=reelfactory-api-auth-token:latest,INTERNAL_TASK_SECRET=reelfactory-internal-task-secret:latest,MEDIA_SIGNING_SECRET=reelfactory-media-signing-secret:latest"

if ($WithOllamaVm) {
    Upsert-Secret "reelfactory-ollama-api-key" $OllamaApiKey $RuntimeSa
    $SecretBindings += ",OLLAMA_API_KEY=reelfactory-ollama-api-key:latest"

    gcloud compute networks vpc-access connectors describe $VpcConnector --region="$Region" *> $null
    if ($LASTEXITCODE -ne 0) {
        gcloud compute networks vpc-access connectors create $VpcConnector --region="$Region" --network=default --range=10.8.0.0/28
    }
    $VpcArgs = @("--vpc-connector=$VpcConnector", "--vpc-egress=private-ranges-only")

    gcloud compute firewall-rules describe allow-internal-ollama-proxy *> $null
    if ($LASTEXITCODE -ne 0) {
        gcloud compute firewall-rules create allow-internal-ollama-proxy `
            --network=default `
            --allow=tcp:8080 `
            --source-ranges=10.8.0.0/28,10.128.0.0/9 `
            --target-tags=reelfactory-ollama
    }

    $StartupScript = Join-Path $PSScriptRoot "ollama-vm-startup.sh"
    gcloud compute instances describe $OllamaVm --zone="$Zone" *> $null
    if ($LASTEXITCODE -ne 0) {
        gcloud compute instances create $OllamaVm `
            --zone="$Zone" `
            --machine-type=e2-standard-4 `
            --boot-disk-size=50GB `
            --boot-disk-type=pd-ssd `
            --image-family=ubuntu-2204-lts `
            --image-project=ubuntu-os-cloud `
            --tags=reelfactory-ollama `
            --metadata="ollama-model=$OllamaModel,ollama-api-key=$OllamaApiKey" `
            --metadata-from-file="startup-script=$StartupScript"
    }
    $VmIp = (gcloud compute instances describe $OllamaVm --zone="$Zone" --format="get(networkInterfaces[0].networkIP)").Trim()
    $OllamaBaseUrl = "http://${VmIp}:8080"
}

gcloud secrets describe reelfactory-gemini-api-key *> $null
if ($LASTEXITCODE -eq 0) {
    $SecretBindings += ",GEMINI_API_KEY=reelfactory-gemini-api-key:latest"
}

$ImageUri = "$Region-docker.pkg.dev/$ProjectId/$RepoName/reelfactory-api:latest"
$BackendDir = Resolve-Path (Join-Path $PSScriptRoot "..\..\backend")
gcloud builds submit "$BackendDir" --tag "$ImageUri"

$EnvList = "ENVIRONMENT=production,REQUIRE_USER_AUTH=true,QUEUE_MODE=cloud_tasks,GCS_BUCKET=$GcsBucket,GCP_PROJECT_ID=$ProjectId,GCP_REGION=$Region,CLOUD_TASKS_QUEUE=$TasksQueue,FRONTEND_ORIGIN=$FrontendOrigin,OLLAMA_BASE_URL=$OllamaBaseUrl,OLLAMA_MODEL=$OllamaModel,SERVICE_ACCOUNT_EMAIL=$RuntimeSa,LOG_LEVEL=INFO"

$DeployArgs = @(
    "run", "deploy", $ServiceName,
    "--image=$ImageUri",
    "--region=$Region",
    "--platform=managed",
    "--allow-unauthenticated",
    "--memory=$CloudRunMem",
    "--cpu=$CloudRunCpu",
    "--timeout=900",
    "--min-instances=0",
    "--max-instances=$CloudRunMaxInstances",
    "--set-env-vars=$EnvList",
    "--set-secrets=$SecretBindings"
) + $SqlArgs + $VpcArgs
if (-not $ZeroCost) {
    $DeployArgs += "--no-cpu-throttling"
}

& gcloud @DeployArgs
$ServiceUrl = (gcloud run services describe $ServiceName --region="$Region" --format="value(status.url)").Trim()
gcloud run services update $ServiceName --region="$Region" --update-env-vars="CLOUD_RUN_SERVICE_URL=$ServiceUrl"

Write-Host ""
Write-Host "=========================================================="
Write-Host "Cloud Run Backend URL: $ServiceUrl"
Write-Host "Next: run .\deploy\configure_netlify.ps1 -ApiBaseUrl $ServiceUrl"
Write-Host "=========================================================="
