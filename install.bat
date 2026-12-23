@echo off
chcp 65001 >nul
title Lust ^& Love Master - Setup
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1" %*
echo.
pause
