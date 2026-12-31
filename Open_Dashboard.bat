@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python.exe open_dashboard.py
) else (
  py -3 open_dashboard.py
)
pause
