@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Install dependencies first. See README.md.
  pause
  exit /b 2
)
"%~dp0.venv\Scripts\python.exe" -B -X utf8 "%~dp0repair.py" --log-dir "%~dp0echo-logs" --repair %*
set "rc=%errorlevel%"
pause
exit /b %rc%
