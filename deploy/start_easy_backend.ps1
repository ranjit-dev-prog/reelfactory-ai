$ErrorActionPreference = "Stop"

# 1-Click Free ReelFactory Backend Runner + Cloudflare Quick Tunnel (Windows PowerShell)
# Zero cloud account, zero billing, zero credit card required.

$RootDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$BackendDir = Join-Path $RootDir "backend"

$env:ENVIRONMENT = if ($env:ENVIRONMENT) { $env:ENVIRONMENT } else { "development" }
$env:REQUIRE_USER_AUTH = "false"
$env:ALLOW_ALL_CORS = "true"
$env:CORS_ORIGINS = "*"
$env:DATABASE_PATH = if ($env:DATABASE_PATH) { $env:DATABASE_PATH } else { "./data/reelfactory.db" }
$env:STORAGE_DIR = if ($env:STORAGE_DIR) { $env:STORAGE_DIR } else { "./storage" }
$Port = if ($env:PORT) { $env:PORT } else { "8000" }
$env:PORT = $Port

New-Item -ItemType Directory -Force -Path (Join-Path $BackendDir "data") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $BackendDir "storage\outputs") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $BackendDir "storage\temp") | Out-Null

$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$PythonExe = if (Test-Path $VenvPython) { $VenvPython } else { "python" }

$CloudflaredCmd = Get-Command cloudflared -ErrorAction SilentlyContinue
if ($CloudflaredCmd) {
    $CloudflaredExe = $CloudflaredCmd.Source
} else {
    $CloudflaredExe = Join-Path $env:TEMP "cloudflared-windows-amd64.exe"
    if (-not (Test-Path $CloudflaredExe)) {
        Write-Host "Downloading official cloudflared binary to $CloudflaredExe ..." -ForegroundColor Cyan
        Invoke-WebRequest -Uri "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe" -OutFile $CloudflaredExe -UseBasicParsing
    }
}

$UvicornLog = Join-Path $env:TEMP "reelfactory_backend.log"
$UvicornErr = Join-Path $env:TEMP "reelfactory_backend.err.log"

$UvicornProc = Start-Process -FilePath $PythonExe `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", $Port, "--workers", "1", "--timeout-keep-alive", "300" `
    -WorkingDirectory $BackendDir `
    -RedirectStandardOutput $UvicornLog `
    -RedirectStandardError $UvicornErr `
    -PassThru

try {
    $Ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        try {
            $Resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2 -UseBasicParsing
            if ($Resp.StatusCode -eq 200) {
                $Ready = $true
                break
            }
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    if (-not $Ready) {
        throw "FastAPI backend failed to respond on /health. Check $UvicornErr"
    }

    Write-Host "Local backend healthy at http://127.0.0.1:$Port/health" -ForegroundColor Green
    Write-Host "Opening Cloudflare Quick Tunnel (copy the https://*.trycloudflare.com URL into Vercel NEXT_PUBLIC_API_URL)..." -ForegroundColor Cyan

    $PrintedBanner = $false
    & $CloudflaredExe tunnel --url "http://localhost:$Port" --no-autoupdate 2>&1 | ForEach-Object {
        $Line = $_.ToString()
        Write-Host $Line
        if (-not $PrintedBanner -and $Line -match "(https://[a-zA-Z0-9-]+\.trycloudflare\.com)") {
            $TunnelUrl = $Matches[1]
            $PrintedBanner = $true
            Write-Host ""
            Write-Host "======================================================================" -ForegroundColor Green
            Write-Host "LIVE FREE BACKEND URL: $TunnelUrl" -ForegroundColor Yellow
            Write-Host "Set in Vercel -> Environment Variables -> NEXT_PUBLIC_API_URL=$TunnelUrl" -ForegroundColor White
            Write-Host "======================================================================" -ForegroundColor Green
            Write-Host ""
        }
    }
} finally {
    if ($UvicornProc -and -not $UvicornProc.HasExited) {
        Stop-Process -Id $UvicornProc.Id -Force -ErrorAction SilentlyContinue
        Write-Host "Stopped FastAPI backend." -ForegroundColor DarkGray
    }
}
