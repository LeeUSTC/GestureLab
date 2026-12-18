@echo off
setlocal
cd /d "%~dp0.."
if not defined GESTURELAB_PYTHON set "GESTURELAB_PYTHON=python"
if exist ".venv\Scripts\python.exe" set "GESTURELAB_PYTHON=%CD%\.venv\Scripts\python.exe"
"%GESTURELAB_PYTHON%" -B -m gesturelab.observatory %*
if errorlevel 1 pause
