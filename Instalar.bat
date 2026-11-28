@echo off
chcp 65001 >nul
title Instalar Kaesar
if not exist "%~dp0nyra\win_main.py" (
  echo.
  echo   Primero extrae todo el zip: clic derecho sobre el zip, "Extraer todo".
  echo   Luego abre Instalar.bat desde la carpeta extraida.
  echo.
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\instalar.ps1" %*
echo.
pause
