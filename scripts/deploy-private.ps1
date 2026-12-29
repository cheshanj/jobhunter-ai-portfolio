[CmdletBinding()]
param(
    [string]$EnvFile = ".env.private",
    [switch]$NoBuild
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$composeFile = Join-Path $projectRoot "compose.private.yml"
$resolvedEnvFile = if ([IO.Path]::IsPathRooted($EnvFile)) {
    $EnvFile
} else {
    Join-Path $projectRoot $EnvFile
}

if (-not (Test-Path -LiteralPath $resolvedEnvFile -PathType Leaf)) {
    throw "Private deployment environment file not found: $resolvedEnvFile. Copy .env.private.example first."
}

$envText = Get-Content -LiteralPath $resolvedEnvFile -Raw
$requiredKeys = @(
    "PRIVATE_OWNER_EMAIL",
    "AUTH_SECRET_KEY",
    "AUTH_BASE_URL",
    "CORS_ALLOW_ORIGINS",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "SMTP_HOST",
    "SMTP_FROM"
)
foreach ($key in $requiredKeys) {
    if ($envText -notmatch "(?m)^$([regex]::Escape($key))=.+$") {
        throw "Missing required private deployment setting: $key"
    }
}
if ($envText -match "(?i)replace-with|owner@example\.com|jobs\.example\.com") {
    throw "Replace every placeholder in $resolvedEnvFile before deployment."
}

$env:PRIVATE_ENV_FILE = $resolvedEnvFile
$composeArgs = @(
    "compose",
    "--env-file", $resolvedEnvFile,
    "-f", $composeFile
)

& docker @composeArgs config --quiet
if ($LASTEXITCODE -ne 0) { throw "Docker Compose validation failed." }

if (-not $NoBuild) {
    & docker @composeArgs build
    if ($LASTEXITCODE -ne 0) { throw "Private deployment image build failed." }
}

& docker @composeArgs up -d
if ($LASTEXITCODE -ne 0) { throw "Private deployment startup failed." }

$healthy = $false
for ($attempt = 1; $attempt -le 30; $attempt++) {
    & docker @composeArgs exec -T app python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/v1/health', timeout=3).read()" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $healthy = $true
        break
    }
    Start-Sleep -Seconds 2
}
if (-not $healthy) {
    & docker @composeArgs logs --tail 100 app
    throw "Private deployment did not become healthy."
}

& docker @composeArgs exec -T app python main.py deploy readiness --strict
if ($LASTEXITCODE -ne 0) { throw "Private deployment readiness failed." }

& docker @composeArgs exec -T app python main.py deploy google-oauth --production --strict
if ($LASTEXITCODE -ne 0) { throw "Hosted Google OAuth readiness failed." }

Write-Host "Private JobHunter AI deployment is healthy and ready."
Write-Host "Origin: $(($envText -split "`n" | Where-Object { $_ -match '^AUTH_BASE_URL=' }) -replace '^AUTH_BASE_URL=', '')"
