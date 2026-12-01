@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup.ps1" -Launch
if errorlevel 1 (
  echo.
  echo Setup failed. See logs\setup.log and docs.
  pause
  exit /b 1
)
