<#
.SYNOPSIS
    Start all 3 TechInfoSpace applications in one Windows Terminal window with 3 tabs.
.DESCRIPTION
    Launches:
      1. FastAPI Backend (uvicorn on :8000)
      2. AI Engine Brokerless Outbox Indexing Worker
      3. Next.js Frontend (tech-info-space-web on :3000)
    Uses Windows Terminal (`wt.exe`) to open all 3 in one tabbed window,
    falling back to 3 separate PowerShell console windows if `wt.exe` is unavailable.
#>
param(
    [switch]$NoReload,
    [switch]$WithDocling,
    [switch]$WithChroma
)

$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend\tech-info-space-web"
$VenvPython = Join-Path $RootDir ".venv\Scripts\python.exe"
$VenvUvicorn = Join-Path $RootDir ".venv\Scripts\uvicorn.exe"
$EnvFile = Join-Path $RootDir ".env"

if (-not (Test-Path $VenvPython) -or -not (Test-Path $VenvUvicorn)) {
    throw "Python virtual environment not found at '.venv\Scripts\'. Create it first: python -m venv .venv; pip install -e ./ai-engine -e './backend[dev]'"
}

if (-not (Test-Path $FrontendDir)) {
    throw "Frontend directory not found at '$FrontendDir'."
}

if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
    Write-Warning "Frontend node_modules not found. Run 'npm install --legacy-peer-deps' inside '$FrontendDir' first."
}

if (-not (Test-Path $EnvFile)) {
    Write-Warning "Root .env file not found at '$EnvFile'. Copy .env.example to .env and configure TechInfoSpaceDB credentials."
}

if ($WithDocling) {
    Write-Host "Starting Docling HTTP server container via Docker Compose..."
    Push-Location $RootDir
    try {
        docker compose up -d docling
    } finally {
        Pop-Location
    }
}

if ($WithChroma) {
    Write-Host "Starting optional ChromaDB container via Docker Compose..."
    Push-Location $RootDir
    try {
        docker compose --profile chroma up -d chromadb
    } finally {
        Pop-Location
    }
}

function New-EncodedServiceScript {
    param(
        [Parameter(Mandatory = $true)][string]$Title,
        [Parameter(Mandatory = $true)][string]$Banner,
        [Parameter(Mandatory = $true)][string]$Color,
        [Parameter(Mandatory = $true)][string]$CommandLine
    )

    $Script = @"
`$Host.UI.RawUI.WindowTitle = '$Title'
Write-Host '$Banner' -ForegroundColor $Color
$CommandLine
"@
    return [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($Script))
}

$ReloadFlag = if ($NoReload) { "" } else { " --reload" }

$Services = @(
    @{
        Title   = "Backend (:8000)"
        WorkDir = $BackendDir
        Banner  = "Starting TechInfoSpace FastAPI Backend on http://localhost:8000 ..."
        Color   = "Cyan"
        Cmd     = "& '$VenvUvicorn' app.main:app --host 0.0.0.0 --port 8000$ReloadFlag"
    },
    @{
        Title   = "AI Outbox Worker"
        WorkDir = $RootDir
        Banner  = "Starting TechInfoSpace AI Outbox Indexing Worker ..."
        Color   = "Yellow"
        Cmd     = "& '$VenvPython' -m ai_engine.workers.outbox_worker"
    },
    @{
        Title   = "Frontend (:3000)"
        WorkDir = $FrontendDir
        Banner  = "Starting TechInfoSpace Next.js Frontend on http://localhost:3000 ..."
        Color   = "Green"
        Cmd     = "npm run dev"
    }
)

$WtCmd = Get-Command wt.exe -ErrorAction SilentlyContinue
if ($WtCmd) {
    Write-Host "Launching all 3 TechInfoSpace services in one Windows Terminal window (3 tabs)..."
    $WtArgs = [System.Collections.Generic.List[string]]::new()
    $WtArgs.Add("-w")
    $WtArgs.Add("new")

    for ($i = 0; $i -lt $Services.Count; $i++) {
        $Svc = $Services[$i]
        $Encoded = New-EncodedServiceScript -Title $Svc.Title -Banner $Svc.Banner -Color $Svc.Color -CommandLine $Svc.Cmd
        if ($i -gt 0) {
            $WtArgs.Add(";")
        }
        $WtArgs.Add("new-tab")
        $WtArgs.Add("--title")
        $WtArgs.Add(('"{0}"' -f $Svc.Title))
        $WtArgs.Add("--suppressApplicationTitle")
        $WtArgs.Add("-d")
        $WtArgs.Add(('"{0}"' -f $Svc.WorkDir))
        $WtArgs.Add("powershell.exe")
        $WtArgs.Add("-NoExit")
        $WtArgs.Add("-ExecutionPolicy")
        $WtArgs.Add("Bypass")
        $WtArgs.Add("-EncodedCommand")
        $WtArgs.Add($Encoded)
    }

    Start-Process -FilePath $WtCmd.Source -ArgumentList ($WtArgs -join " ") | Out-Null
} else {
    Write-Warning "Windows Terminal (wt.exe) not found; falling back to 3 separate PowerShell windows."
    foreach ($Svc in $Services) {
        $Encoded = New-EncodedServiceScript -Title $Svc.Title -Banner $Svc.Banner -Color $Svc.Color -CommandLine $Svc.Cmd
        Start-Process -FilePath "powershell.exe" -WorkingDirectory $Svc.WorkDir -ArgumentList @(
            "-NoExit",
            "-ExecutionPolicy", "Bypass",
            "-EncodedCommand", $Encoded
        ) | Out-Null
    }
}

Write-Host ""
Write-Host "TechInfoSpace services started:" -ForegroundColor Green
Write-Host "  - Tab 1 (Backend)  : http://localhost:8000/docs  |  http://localhost:8000/metrics"
Write-Host "  - Tab 2 (AI Worker): PostgreSQL outbox consumer (working dir: $RootDir)"
Write-Host "  - Tab 3 (Frontend) : http://localhost:3000"
