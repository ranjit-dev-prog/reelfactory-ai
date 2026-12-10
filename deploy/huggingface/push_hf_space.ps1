# Deploy ReelFactory AI Backend to a free ($0/mo, 16 GB RAM) Hugging Face Docker Space
param(
    [Parameter(Mandatory = $true)]
    [string]$SpaceId, # e.g. ranjit-dev-prog/reelfactory-api
    [string]$HfToken = $env:HF_TOKEN
)

$ErrorActionPreference = "Stop"

if (-not $HfToken) {
    throw "Set `$env:HF_TOKEN (Write-scoped token from https://huggingface.co/settings/tokens) or pass -HfToken."
}

$Staging = Join-Path $env:TEMP ("hf_space_stage_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $Staging -Force | Out-Null

try {
    $RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
    Copy-Item (Join-Path $RepoRoot "backend\Dockerfile") $Staging
    Copy-Item (Join-Path $RepoRoot "backend\requirements.txt") $Staging
    Copy-Item (Join-Path $RepoRoot "backend\app") (Join-Path $Staging "app") -Recurse
    Copy-Item (Join-Path $PSScriptRoot "README.md") (Join-Path $Staging "README.md")

    Write-Host "==> Pushing backend Docker context to Hugging Face Space: $SpaceId"
    Push-Location $Staging
    git init
    git branch -M main
    git add .
    git -c user.name="ReelFactory Deploy" -c user.email="deploy@reelfactory.local" commit -m "Deploy ReelFactory AI backend to HF Spaces"
    $RemoteUrl = "https://user:$HfToken@huggingface.co/spaces/$SpaceId"
    git remote add space $RemoteUrl
    git push --force space main
    Pop-Location

    $SpaceSlug = ($SpaceId -replace "/", "-" -replace "_", "-").ToLowerInvariant()
    $LiveUrl = "https://$SpaceSlug.hf.space"
    Write-Host ""
    Write-Host "=========================================================="
    Write-Host "Hugging Face Space pushed cleanly!"
    Write-Host "Expected HTTPS API URL: $LiveUrl"
    Write-Host "Next: configure Space Settings -> Variables & Secrets:"
    Write-Host "  PORT=7860"
    Write-Host "  ENVIRONMENT=production"
    Write-Host "  REQUIRE_USER_AUTH=true"
    Write-Host "  DATABASE_URL=<Supabase Session Pooler IPv4 URI :5432>"
    Write-Host "  FRONTEND_ORIGIN=https://reelfactory-ai.netlify.app"
    Write-Host "  GEMINI_API_KEY=<optional free tier key>"
    Write-Host "Then run: .\deploy\configure_netlify.ps1 -ApiBaseUrl $LiveUrl"
    Write-Host "=========================================================="
} finally {
    Remove-Item $Staging -Recurse -Force -ErrorAction SilentlyContinue
}
