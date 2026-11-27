@echo off
cd /d "%~dp0"
if exist "runtime\venv\Scripts\pythonw.exe" (
  start "" "runtime\venv\Scripts\pythonw.exe" "server\grab.py"
) else (
  echo Grab is not installed yet - run "Install Grab.bat" first.
  pause
)
