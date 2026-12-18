@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0..\..\work\env\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -B practice.py %*
if errorlevel 1 pause
