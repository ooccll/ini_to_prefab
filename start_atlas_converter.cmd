@echo off
setlocal
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
python -m ini_to_prefab.atlas_batch_ui %*
set "atlas_exit_code=%errorlevel%"
if not "%atlas_exit_code%"=="0" if "%~1"=="" pause
exit /b %atlas_exit_code%
