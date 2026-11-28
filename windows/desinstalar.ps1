# Quita Kaesar de Windows. Lo abre Desinstalar.bat o «Desinstalar Kaesar» del menú Inicio.
# Claude Code no se toca (puede que lo uses para otras cosas).
$ErrorActionPreference = 'Continue'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
Set-Location $env:USERPROFILE

$Dest = Join-Path $env:LOCALAPPDATA 'nyra'
$Config = Join-Path $env:APPDATA 'nyra'

Write-Host ''
Write-Host '  Desinstalar Kaesar' -ForegroundColor White
Write-Host ''
$answer = Read-Host '  ¿Seguro que quieres quitar Kaesar de este PC? (s/N)'
if ($answer -notmatch '^[sSyY]') { Write-Host '  No he cambiado nada.'; Start-Sleep 2; exit 0 }

Write-Host '==> Cerrando Kaesar…' -ForegroundColor Magenta
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -and ($_.CommandLine -like '*\nyra\app\*' -or $_.CommandLine -like '*kaesar.pyw*') } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 800

Write-Host '==> Quitando accesos directos…' -ForegroundColor Magenta
$links = @((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Kaesar.lnk'),
           (Join-Path ([Environment]::GetFolderPath('Startup')) 'Kaesar.lnk'))
foreach ($l in $links) { if (Test-Path $l) { Remove-Item -Force $l } }
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Kaesar'
if (Test-Path $menu) { Remove-Item -Recurse -Force $menu }

Write-Host '==> Borrando el programa, sus librerías y voces descargadas…' -ForegroundColor Magenta
if (Test-Path $Dest) { Remove-Item -Recurse -Force $Dest -ErrorAction SilentlyContinue }

$keep = Read-Host '  ¿Borrar también tus ajustes (nombre, colores, permisos)? (s/N)'
if ($keep -match '^[sSyY]' -and (Test-Path $Config)) { Remove-Item -Recurse -Force $Config }

Write-Host ''
Write-Host '  Kaesar se ha ido. Claude Code sigue instalado (puede que lo uses para otras cosas).' -ForegroundColor Green
Write-Host '  Si también quieres quitarlo, en PowerShell:'
Write-Host '    Remove-Item "$env:USERPROFILE\.local\bin\claude.exe"; Remove-Item -Recurse "$env:USERPROFILE\.local\share\claude"'
Write-Host ''
Start-Sleep 3
