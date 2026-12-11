# AidBridge - start backend and frontend (PowerShell version of start-aidbridge.bat)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$Venv = Join-Path $Backend "venv"
$VenvPy = Join-Path $Venv "Scripts\python.exe"
$Stamp = Join-Path $Venv ".requirements.sha"

Write-Host "=========================================="
Write-Host "  AidBridge - start backend and frontend"
Write-Host "=========================================="

function Stop-Script([string]$Message) {
  Write-Host "[ERROR] $Message" -ForegroundColor Red
  Read-Host "Press Enter to close"
  exit 1
}

# 1. Python
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
  Stop-Script "Python was not found on PATH. Install Python 3.10+ from https://www.python.org/downloads/ and tick 'Add python.exe to PATH'."
}

# 2. Virtual environment
if (Test-Path $VenvPy) {
  Write-Host "[1/6] Virtual environment found."
} else {
  Write-Host "[1/6] Creating virtual environment in backend\venv ..."
  python -m venv $Venv
  if ($LASTEXITCODE -ne 0) { Stop-Script "Could not create the virtual environment." }
}

# 3. Dependencies only when requirements.txt changed
$ReqHash = (Get-FileHash (Join-Path $Backend "requirements.txt") -Algorithm SHA256).Hash
$OldHash = if (Test-Path $Stamp) { (Get-Content $Stamp -Raw).Trim() } else { "" }
if ($OldHash -ne $ReqHash) {
  Write-Host "[2/6] Installing backend dependencies ..."
  & $VenvPy -m pip install --disable-pip-version-check --quiet -r (Join-Path $Backend "requirements.txt")
  if ($LASTEXITCODE -ne 0) { Stop-Script "Dependency install failed. Check your internet connection and run this script again." }
  Set-Content -Path $Stamp -Value $ReqHash -NoNewline
} else {
  Write-Host "[2/6] Backend dependencies already installed."
}

# 4. backend/.env from the example, never overwrite
$EnvFile = Join-Path $Backend ".env"
if (Test-Path $EnvFile) {
  Write-Host "[3/6] backend\.env found - keeping your saved keys."
} else {
  Write-Host "[3/6] Creating backend\.env from backend\.env.example ..."
  Copy-Item (Join-Path $Backend ".env.example") $EnvFile
  Write-Host "      Add your API keys to backend\.env when you have them."
}

# 5. Configuration status
Write-Host "[4/6] Checking API configuration ..."
& $VenvPy (Join-Path $Backend "check_config.py")

function Test-PortBusy([int]$Port) {
  return [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

# 6. Backend
if (Test-PortBusy 8000) {
  Write-Host "[5/6] Port 8000 is already in use - backend is probably running."
} else {
  Write-Host "[5/6] Starting FastAPI backend on http://localhost:8000 ..."
  Start-Process -FilePath $VenvPy `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--reload", "--port", "8000" `
    -WorkingDirectory $Backend | Out-Null
}

# 7. Frontend
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
  Write-Host "[6/6] [WARN] npm was not found. Install Node.js 18+ to run the frontend." -ForegroundColor Yellow
} else {
  if (-not (Test-Path (Join-Path $Frontend "node_modules"))) {
    Write-Host "[6/6] Installing frontend packages - this runs only once ..."
    Push-Location $Frontend
    npm install
    $npmExit = $LASTEXITCODE
    Pop-Location
    if ($npmExit -ne 0) { Write-Host "[ERROR] npm install failed in the frontend folder." -ForegroundColor Red }
  }
  if (Test-PortBusy 5173) {
    Write-Host "[6/6] Port 5173 is already in use - frontend is probably running."
  } else {
    Write-Host "[6/6] Starting frontend on http://localhost:5173 ..."
    Start-Process -FilePath "cmd" -ArgumentList "/k", "npm run dev" -WorkingDirectory $Frontend | Out-Null
  }
}

Write-Host ""
Write-Host "Backend:  http://localhost:8000/api/health"
Write-Host "API docs: http://localhost:8000/docs"
Write-Host "Frontend: http://localhost:5173"
Write-Host ""
Write-Host "Add or change API keys in backend\.env, then restart this script."
Read-Host "Press Enter to close"
