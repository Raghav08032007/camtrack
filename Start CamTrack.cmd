@echo off
title CamTrack
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo CamTrack is not set up on this computer yet. See README.md, "Start on one computer".
  pause
  exit /b 1
)
".venv\Scripts\python.exe" scripts\start_local.py
if errorlevel 1 pause
