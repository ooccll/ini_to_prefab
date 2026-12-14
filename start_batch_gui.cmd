@echo off
pushd "%~dp0"
python -m ini_to_prefab.batch_gui
if errorlevel 1 pause
popd
