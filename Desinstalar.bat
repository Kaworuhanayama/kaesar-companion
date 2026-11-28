@echo off
chcp 65001 >nul
title Desinstalar Kaesar
if exist "%LOCALAPPDATA%\nyra\desinstalar.ps1" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%LOCALAPPDATA%\nyra\desinstalar.ps1"
) else (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\desinstalar.ps1"
)
