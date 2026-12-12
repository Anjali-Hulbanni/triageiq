@echo off
REM TriageIQ one-click start: builds the frontend and serves everything at http://localhost:8000 (or the port you pass)
cd /d "%~dp0"
title TriageIQ server

REM Optional port argument:  start.bat 8001   (default 8000)
set "PORT=%~1"
if "%PORT%"=="" set "PORT=8000"

REM Keep temp files and caches next to the project (drive C: may be full)
if not exist ".tmp" mkdir ".tmp"
set "TMP=%~dp0.tmp"
set "TEMP=%~dp0.tmp"
set "npm_config_cache=%~dp0.tmp\npm-cache"
set "PIP_NO_CACHE_DIR=1"

REM Port already in use? Usually an old TriageIQ window is still open.
netstat -ano | findstr /R /C:":%PORT% .*LISTENING" >nul
if %errorlevel%==0 (
  echo.
  echo  Port %PORT% is already in use - an older TriageIQ server is probably still running.
  echo  Close that window ^(or press Ctrl+C in it^), then run start.bat again,
  echo  or start on another port:  start.bat 8002
  echo.
  pause
  exit /b 1
)

if not exist "backend\.venv\Scripts\python.exe" (
  echo [1/3] Creating Python environment...
  python -m venv backend\.venv || goto :fail
  backend\.venv\Scripts\python -m pip install fastapi "uvicorn[standard]" sqlmodel scikit-learn vaderSentiment python-multipart pytest httpx || goto :fail
)

if not exist "frontend\node_modules" (
  echo [2/3] Installing frontend libraries...
  pushd frontend
  call npm install --no-fund --no-audit || (popd & goto :fail)
  popd
)

echo [3/3] Building the frontend...
pushd frontend
call npx vite build --logLevel warn || (popd & goto :fail)
popd

echo.
echo  TriageIQ is starting at http://localhost:%PORT%  (keep this window open; Ctrl+C to stop)
echo.
if not defined NO_BROWSER start "" /b cmd /c "timeout /t 4 >nul & start http://localhost:%PORT%"
backend\.venv\Scripts\python -m uvicorn --app-dir backend app.main:app --port %PORT%
goto :eof

:fail
echo.
echo  Setup failed - see the messages above.
pause
exit /b 1
