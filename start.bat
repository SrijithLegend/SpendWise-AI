@echo off
rem Double-click to run SpendWise AI on this computer. Close this window to stop it.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Set up the project first: see "Try it in 5 minutes" in README.md
  pause & exit /b 1
)
echo Starting. Your browser will open in a few seconds. If the page is not ready, refresh it.
start "" /min cmd /c "ping -n 9 127.0.0.1 >nul & start http://localhost:8000"
if exist artifacts\intel.joblib if exist artifacts\calibration.json if exist data\processed\snapshot.parquet if exist data\processed\snapshot_meta.json goto real
echo The real creator files are not here, so this is the demo with invented creators.
.venv\Scripts\python -m src.demo
pause & exit /b
:real
.venv\Scripts\python -m uvicorn src.api.app:create_app --factory --port 8000
pause
