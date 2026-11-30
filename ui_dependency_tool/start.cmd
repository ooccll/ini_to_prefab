@echo off
setlocal
cd /d "%~dp0"
if exist "dist\UIDependencyTool.exe" (
    start "" "dist\UIDependencyTool.exe"
    exit /b 0
)
python run.py %*
if errorlevel 1 pause
