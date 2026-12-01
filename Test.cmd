@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup.ps1" -NoInstall
if errorlevel 1 (
  pause
  exit /b 1
)
"runtime\venv\Scripts\python.exe" -m unittest discover -s tests -v
pause
