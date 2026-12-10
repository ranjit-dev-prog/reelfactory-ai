# Production GCP Infrastructure & Deployment script (Windows PowerShell 5.1)
param(
    [string]$ProjectId = $env:GCP_PROJECT_ID,
    [string]$Region = $(if ($env:GCP_REGION) { $env:GCP_REGION } else { "us-central1" }),
    [string]$FrontendOrigin = $(if ($env:FRONTEND_ORIGIN) { $env:FRONTEND_ORIGIN } else { "https://reelfactory-ai.netlify.app" }),
    [string]$OllamaModel = $(if ($env:OLLAMA_MODEL) { $env:OLLAMA_MODEL } else { "qwen2.5:3b" }),
    [switch]$SkipOllamaVm
)

$ErrorActionPreference = "Stop"
$env:CLOUDSDK_METRICS_ENVIRONMENT = "datacloud.antigravity"

if (-not (Get-Command gcloud -ErrorAction SilentlyContinue)) {
    throw "Google Cloud SDK (gcloud) is not installed on PATH. Install from https://cloud.google.com/sdk/docs/install and run 'gcloud auth login'."
}

if (-not $ProjectId) {
    $ProjectId = (gcloud config get-value project 2>$null | Out-String).Trim()
}
if (-not $ProjectId) {
    throw "GCP Project ID is missing. Pass -ProjectId <your-project-id> or set `$env:GCP_PROJECT_ID."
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

Write-Host "==> Using GCP Project: $ProjectId ($Region)"
gcloud config set project $ProjectId

gcloud services enable `
    run.googleapis.com `
    sqladmin.googleapis.com `
    storage.googleapis.com `
    cloudtasks.googleapis.com `
    secretmanager.googleapis.com `
    artifactregistry.googleapis.com `
    cloudbuild.googleapis.com `
    compute.googleapis.com `
    vpcaccess.googleapis.com

$ProjectNumber = (gcloud projects describe $ProjectId --format="value(projectNumber)").Trim()
$RuntimeSa = if ($env:SERVICE_ACCOUNT_EMAIL) { $env:SERVICE_ACCOUNT_EMAIL } else { "$ProjectNumber-compute@developer.gserviceaccount.com" }

$ApiAuthToken = if ($env:API_AUTH_TOKEN) { $env:API_AUTH_TOKEN } else { New-RandomHex }
$InternalTaskSecret = if ($env:INTERNAL_TASK_SECRET) { $env:INTERNAL_TASK_SECRET } else { New-RandomHex }
$OllamaApiKey = if ($env:OLLAMA_API_KEY) { $env:OLLAMA_API_KEY } else { New-RandomHex }
$SqlPassword = if ($env:CLOUD_SQL_PASSWORD) { $env:CLOUD_SQL_PASSWORD } else { New-RandomHex }

gcloud artifacts repositories describe $RepoName --location="$Region" *> $null
if ($LASTEXITCODE -ne 0) {
    gcloud artifacts repositories create $RepoName --repository-format=docker --location="$Region"
}

gcloud storage buckets describe "gs://$GcsBucket" *> $null
if ($LASTEXITCODE -ne 0) {
    gcloud storage buckets create "gs://$GcsBucket" --location="$Region" --uniform-bucket-level-access
}
$CorsTmp = [System.IO.Path]::GetTempFileName()
[System.IO.File]::WriteAllText($CorsTmp, "[{`"origin`":[`"$FrontendOrigin`"],`"method`":[`"GET`",`"HEAD`"],`"responseHeader`":[`"Content-Type`",`"Content-Length`",`"Accept-Ranges`"],`"maxAgeSeconds`":3600}]")
gcloud storage buckets update "gs://$GcsBucket" --cors-file="$CorsTmp"
Remove-Item $CorsTmp -Force -ErrorAction SilentlyContinue
gcloud storage buckets add-iam-policy-binding "gs://$GcsBucket" --member="serviceAccount:$RuntimeSa" --role="roles/storage.objectAdmin" *> $null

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

Upsert-Secret "reelfactory-database-url" $DatabaseUrl $RuntimeSa
Upsert-Secret "reelfactory-api-auth-token" $ApiAuthToken $RuntimeSa
Upsert-Secret "reelfactory-internal-task-secret" $InternalTaskSecret $RuntimeSa
Upsert-Secret "reelfactory-ollama-api-key" $OllamaApiKey $RuntimeSa
if ($env:GEMINI_API_KEY) {
    Upsert-Secret "reelfactory-gemini-api-key" $env:GEMINI_API_KEY $RuntimeSa
}

gcloud tasks queues describe $TasksQueue --location="$Region" *> $null
if ($LASTEXITCODE -ne 0) {
    gcloud tasks queues create $TasksQueue --location="$Region" --max-concurrent-dispatches=2 --max-attempts=3
}

$OllamaBaseUrl = if ($env:OLLAMA_BASE_URL) { $env:OLLAMA_BASE_URL } else { "http://127.0.0.1:11434" }
$VpcArgs = @()
if (-not $SkipOllamaVm) {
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

$ImageUri = "$Region-docker.pkg.dev/$ProjectId/$RepoName/reelfactory-api:latest"
$BackendDir = Resolve-Path (Join-Path $PSScriptRoot "..\..\backend")
gcloud builds submit "$BackendDir" --tag "$ImageUri"

$SecretBindings = "DATABASE_URL=reelfactory-database-url:latest,API_AUTH_TOKEN=reelfactory-api-auth-token:latest,INTERNAL_TASK_SECRET=reelfactory-internal-task-secret:latest,OLLAMA_API_KEY=reelfactory-ollama-api-key:latest"
gcloud secrets describe reelfactory-gemini-api-key *> $null
if ($LASTEXITCODE -eq 0) {
    $SecretBindings += ",GEMINI_API_KEY=reelfactory-gemini-api-key:latest"
}

$EnvList = "ENVIRONMENT=production,REQUIRE_USER_AUTH=true,QUEUE_MODE=cloud_tasks,GCS_BUCKET=$GcsBucket,GCP_PROJECT_ID=$ProjectId,GCP_REGION=$Region,CLOUD_TASKS_QUEUE=$TasksQueue,FRONTEND_ORIGIN=$FrontendOrigin,OLLAMA_BASE_URL=$OllamaBaseUrl,OLLAMA_MODEL=$OllamaModel,SERVICE_ACCOUNT_EMAIL=$RuntimeSa"

$DeployArgs = @(
    "run", "deploy", $ServiceName,
    "--image=$ImageUri",
    "--region=$Region",
    "--platform=managed",
    "--allow-unauthenticated",
    "--memory=4Gi",
    "--cpu=2",
    "--timeout=900",
    "--no-cpu-throttling",
    "--min-instances=0",
    "--max-instances=4",
    "--add-cloudsql-instances=$SqlConnectionName",
    "--set-env-vars=$EnvList",
    "--set-secrets=$SecretBindings"
) + $VpcArgs

& gcloud @DeployArgs
$ServiceUrl = (gcloud run services describe $ServiceName --region="$Region" --format="value(status.url)").Trim()
gcloud run services update $ServiceName --region="$Region" --update-env-vars="CLOUD_RUN_SERVICE_URL=$ServiceUrl"

Write-Host ""
Write-Host "=========================================================="
Write-Host "Cloud Run Backend URL: $ServiceUrl"
Write-Host "Next: set NEXT_PUBLIC_API_BASE_URL=$ServiceUrl in Netlify!"
Write-Host "=========================================================="
