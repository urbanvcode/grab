@echo off
rem Grab setup: installs everything into this folder (run again to repair or update).
title Grab setup
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer\install.ps1"
pause
