@echo off
rem Formosa campaign engine: every brief in briefs_in becomes a campaign pack in campaign_packs. Double-click to run.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run the install steps in README.md first ^(section Install and run^).
    pause
    exit /b 2
)
".venv\Scripts\python.exe" run.py make-campaigns
set "code=%errorlevel%"
for /f "usebackq delims=" %%i in (`.venv\Scripts\python.exe -c "from formosa.paths import Paths; print(Paths.resolve().campaign_packs_dir)"`) do if exist "%%i\" start "" "%%i"
pause
exit /b %code%
