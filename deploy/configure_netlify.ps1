# Configure Netlify NEXT_PUBLIC_API_BASE_URL and trigger production rebuild (Windows PowerShell 5.1)
param(
    [Parameter(Mandatory = $true)]
    [string]$ApiBaseUrl,
    [string]$SiteId = "a082b5c4-b99b-4d87-b366-29585cef9ca7"
)

$ErrorActionPreference = "Stop"
$CleanedUrl = $ApiBaseUrl.Trim().TrimEnd("/")
if (-not $CleanedUrl.StartsWith("https://")) {
    throw "Production ApiBaseUrl must start with https:// (got: $CleanedUrl)"
}

Write-Host "==> Setting NEXT_PUBLIC_API_BASE_URL=$CleanedUrl on Netlify site $SiteId..."
npx.cmd -y netlify-cli env:set NEXT_PUBLIC_API_BASE_URL "$CleanedUrl" --context production --scope builds
if ($LASTEXITCODE -ne 0) {
    throw "Failed to set Netlify environment variable. Ensure 'npx netlify-cli login' is authenticated or set NEXT_PUBLIC_API_BASE_URL in Netlify Dashboard -> Site configuration -> Environment variables."
}

Write-Host "==> Triggering Netlify production build in ./frontend..."
Push-Location (Join-Path $PSScriptRoot "..\frontend")
try {
    $env:NEXT_PUBLIC_API_BASE_URL = $CleanedUrl
    npm.cmd run build
    npm.cmd test
    npx.cmd -y netlify-cli deploy --prod --site $SiteId
} finally {
    Pop-Location
}
