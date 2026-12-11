@echo off
setlocal EnableExtensions
title AidBridge
cd /d "%~dp0"

set "ROOT=%CD%"
set "BACKEND=%ROOT%\backend"
set "FRONTEND=%ROOT%\frontend"
set "VENV=%BACKEND%\venv"
set "VENV_PY=%VENV%\Scripts\python.exe"
set "STAMP=%VENV%\.requirements.sha"

echo ==========================================
echo   AidBridge - start backend and frontend
echo ==========================================
echo.

rem --- 1. Find Python -------------------------------------------------------
where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python was not found on PATH.
  echo         Install Python 3.10+ from https://www.python.org/downloads/
  echo         and tick "Add python.exe to PATH".
  pause
  exit /b 1
)

rem --- 2. Create the virtual environment if missing -------------------------
if exist "%VENV_PY%" (
  echo [1/6] Virtual environment found.
) else (
  echo [1/6] Creating virtual environment in backend\venv ...
  python -m venv "%VENV%"
  if errorlevel 1 (
    echo [ERROR] Could not create the virtual environment.
    pause
    exit /b 1
  )
)

rem --- 3. Install requirements only when requirements.txt changed -----------
set "REQ_HASH="
for /f "skip=1 delims=" %%H in ('certutil -hashfile "%BACKEND%\requirements.txt" SHA256') do if not defined REQ_HASH set "REQ_HASH=%%H"
set "REQ_HASH=%REQ_HASH: =%"

set "OLD_HASH="
if exist "%STAMP%" set /p OLD_HASH=<"%STAMP%"

if /i not "%OLD_HASH%"=="%REQ_HASH%" (
  echo [2/6] Installing backend dependencies ...
  "%VENV_PY%" -m pip install --disable-pip-version-check --quiet -r "%BACKEND%\requirements.txt"
  if errorlevel 1 (
    echo [ERROR] Dependency install failed. Check your internet connection and run this script again.
    pause
    exit /b 1
  )
  >"%STAMP%" echo %REQ_HASH%
) else (
  echo [2/6] Backend dependencies already installed.
)

rem --- 4. Create backend\.env from the example, never overwrite it ----------
if exist "%BACKEND%\.env" (
  echo [3/6] backend\.env found - keeping your saved keys.
) else (
  echo [3/6] Creating backend\.env from backend\.env.example ...
  copy /y "%BACKEND%\.env.example" "%BACKEND%\.env" >nul
  echo       Add your API keys to backend\.env when you have them.
)

rem --- 5. Show which integrations are configured ---------------------------
echo [4/6] Checking API configuration ...
"%VENV_PY%" "%BACKEND%\check_config.py"

rem --- 6. Start the backend unless port 8000 is busy -----------------------
netstat -ano | findstr /C:":8000 " | findstr /I "LISTENING" >nul
if not errorlevel 1 (
  echo [5/6] Port 8000 is already in use - backend is probably running.
) else (
  echo [5/6] Starting FastAPI backend on http://localhost:8000 ...
  start "AidBridge Backend" /D "%BACKEND%" "%VENV_PY%" -m uvicorn app.main:app --reload --port 8000
)

rem --- 7. Start the frontend unless port 5173 is busy ----------------------
where npm >nul 2>nul
if errorlevel 1 (
  echo [6/6] [WARN] npm was not found. Install Node.js 18+ to run the frontend.
  goto done
)

if not exist "%FRONTEND%\node_modules" (
  echo [6/6] Installing frontend packages - this runs only once ...
  pushd "%FRONTEND%"
  call npm install
  if errorlevel 1 (
    popd
    echo [ERROR] npm install failed in the frontend folder.
    goto done
  )
  popd
)

netstat -ano | findstr /C:":5173 " | findstr /I "LISTENING" >nul
if not errorlevel 1 (
  echo [6/6] Port 5173 is already in use - frontend is probably running.
) else (
  echo [6/6] Starting frontend on http://localhost:5173 ...
  start "AidBridge Frontend" /D "%FRONTEND%" cmd /k "npm run dev"
)

:done
echo.
echo Backend:  http://localhost:8000/api/health
echo API docs: http://localhost:8000/docs
echo Frontend: http://localhost:5173
echo.
echo Add or change API keys in backend\.env, then restart this script.
pause
endlocal
