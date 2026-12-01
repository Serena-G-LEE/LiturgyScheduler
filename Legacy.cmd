@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\venv\Scripts\pythonw.exe" (
  echo Python environment is missing. Run Setup.cmd first.
  pause
  exit /b 1
)
start "" "runtime\venv\Scripts\pythonw.exe" "%~dp0src\legacy_app.py"
