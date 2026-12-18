@echo off
setlocal
title GestureLab - YOLO26m
powershell.exe -NoProfile -File "%~dp0monitor.ps1" %*
if errorlevel 1 pause
