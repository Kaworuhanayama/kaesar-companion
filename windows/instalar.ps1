# Instalador de Kaesar para Windows 10/11. Lo abre Instalar.bat (doble clic).
#   -SinVoz      no instala el reconocimiento de voz ni la voz (se puede hacer luego desde Ajustes -> Voz)
#   -SinClaude   no instala ni conecta Claude Code
#   -SinEscritorio  no crea el acceso directo en el escritorio
param([switch]$SinVoz, [switch]$SinClaude, [switch]$SinEscritorio)

# 'Continue': en PowerShell 5.1, con 'Stop' cualquier aviso de pip (stderr) cortaría la instalación.
# Los pasos importantes comprueban su resultado uno a uno.
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

$Src = Split-Path -Parent $PSScriptRoot
$Dest = Join-Path $env:LOCALAPPDATA 'nyra'
$Venv = Join-Path $Dest 'venv'
$VPy = Join-Path $Venv 'Scripts\python.exe'
$VPyw = Join-Path $Venv 'Scripts\pythonw.exe'
$Log = Join-Path $Dest 'cache\instalacion.log'

function Say($t)  { Write-Host "==> $t" -ForegroundColor Magenta }
function Info($t) { Write-Host "    $t" }
function Warn($t) { Write-Host "  ! $t" -ForegroundColor Yellow }
function Fail($t) { Write-Host "`n  X $t`n" -ForegroundColor Red; exit 1 }

Write-Host ''
Write-Host '  K A E S A R   ·   compañero de escritorio para Windows' -ForegroundColor White
Write-Host '  -------------------------------------------------------'
Write-Host ''

if (-not (Test-Path (Join-Path $Src 'nyra\win_main.py'))) {
    Fail 'No encuentro los archivos del programa. Extrae primero todo el zip (clic derecho -> Extraer todo) y abre Instalar.bat desde la carpeta extraída.'
}
if (-not [Environment]::Is64BitOperatingSystem) { Fail 'Kaesar necesita Windows de 64 bits.' }
New-Item -ItemType Directory -Force -Path (Join-Path $Dest 'cache') | Out-Null
# Archivos descargados de internet: Windows los marca y a veces no deja usarlos.
Get-ChildItem -Path $Src -Recurse -File | Unblock-File -ErrorAction SilentlyContinue

# ------------------------------------------------------------------ Python
function Test-Python($exe) {
    if (-not $exe -or -not (Test-Path $exe) -or ($exe -like '*\WindowsApps\*')) { return $false }
    try {
        $v = & $exe -c "import sys, struct; print('%d.%d %d' % (sys.version_info[0], sys.version_info[1], struct.calcsize('P') * 8))" 2>$null
        return ($LASTEXITCODE -eq 0 -and "$v" -match '^3\.(12|13) 64$')
    } catch { return $false }
}

function Find-Python {
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in '3.12', '3.13') {
            try {
                $p = & py "-$v" -c "import sys; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $p) { $candidates += "$p".Trim() }
            } catch {}
        }
    }
    foreach ($v in '312', '313') {
        $candidates += (Join-Path $env:LOCALAPPDATA "Programs\Python\Python$v\python.exe")
        $candidates += (Join-Path $env:ProgramFiles "Python$v\python.exe")
    }
    foreach ($c in $candidates) { if (Test-Python $c) { return $c } }
    return $null
}

Say 'Buscando Python 3.12…'
$Py = Find-Python
if (-not $Py) {
    Info 'No está instalado. Lo instalo solo para tu usuario (no pide permisos de administrador).'
    $installed = $false
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        & winget install --id Python.Python.3.12 -e --scope user --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
        $installed = ($LASTEXITCODE -eq 0)
    }
    $Py = Find-Python
    if (-not $Py) {
        Info 'Descargando el instalador oficial de python.org…'
        $setup = Join-Path $env:TEMP 'python-3.12.10-amd64.exe'
        try {
            Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $setup -ErrorAction Stop
        } catch { Fail 'No pude descargar Python. Revisa tu conexión a internet.' }
        Start-Process -FilePath $setup -ArgumentList '/quiet', 'InstallAllUsers=0', 'Include_launcher=1', 'Include_test=0', 'PrependPath=0', 'Shortcuts=0' -Wait
        $Py = Find-Python
    }
    if (-not $Py) { Fail 'No pude instalar Python 3.12. Instálalo desde python.org (versión 3.12, 64 bits) y vuelve a abrir Instalar.bat.' }
}
Info "Python: $Py"

# ------------------------------------------------------------------ cerrar el que este abierto
Say 'Cerrando Kaesar si estaba abierto…'
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -and ($_.CommandLine -like '*\nyra\app\*' -or $_.CommandLine -like '*kaesar.pyw*') } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 600

# ------------------------------------------------------------------ entorno y librerias
if ((Test-Path $VPy) -and -not (Test-Python $VPy)) {
    Info 'El entorno anterior no sirve; lo creo de nuevo.'
    Remove-Item -Recurse -Force $Venv
}
if (-not (Test-Path $VPy)) {
    Say 'Creando el entorno de Kaesar…'
    & $Py -m venv $Venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VPy)) { Fail 'No pude crear el entorno de Python.' }
}
Say 'Instalando librerías (interfaz, dibujo, pantalla y sonido)…'
& $VPy -m pip install --upgrade --disable-pip-version-check --quiet pip 2>&1 | Out-File -Append -Encoding utf8 $Log
& $VPy -m pip install --upgrade --disable-pip-version-check --prefer-binary --quiet -r (Join-Path $PSScriptRoot 'requirements.txt') 2>&1 | Tee-Object -Append -FilePath $Log | Select-Object -Last 3
if ($LASTEXITCODE -ne 0) { Fail "Falló la instalación de librerías. Revisa tu conexión a internet. Detalles en $Log" }

if (-not $SinVoz) {
    Say 'Instalando la voz: Whisper para entenderte y Piper para hablar (unos 400 MB, paciencia)…'
    & $VPy -m pip install --upgrade --disable-pip-version-check --prefer-binary --quiet faster-whisper piper-tts 2>&1 | Tee-Object -Append -FilePath $Log | Select-Object -Last 3
    if ($LASTEXITCODE -eq 0) {
        # Whisper y Piper necesitan las librerías de Visual C++ (casi todos los PC las tienen por los juegos).
        & $VPy -c "import ctranslate2, onnxruntime" 2>$null
        if ($LASTEXITCODE -ne 0 -and (Get-Command winget -ErrorAction SilentlyContinue)) {
            Info 'Faltan las librerías de Visual C++ que usa la voz. Las instalo (Windows puede pedirte permiso).'
            & winget install --id Microsoft.VCRedist.2015+.x64 -e --silent --accept-package-agreements --accept-source-agreements
            & $VPy -c "import ctranslate2, onnxruntime" 2>$null
        }
        if ($LASTEXITCODE -eq 0) { Info 'Voz instalada. Los modelos se descargan solos la primera vez que la uses.' }
        else { Warn 'La voz se instaló pero no arranca: instala "Microsoft Visual C++ Redistributable x64" desde la web de Microsoft.' }
    }
    else { Warn 'No pude instalar la voz ahora. Puedes hacerlo luego en Ajustes -> Voz -> Instalar.' }
}

# ------------------------------------------------------------------ programa
Say "Copiando Kaesar a $Dest…"
foreach ($old in 'app', 'previous', 'candidate', 'app.failed') {
    $p = Join-Path $Dest $old
    if (Test-Path $p) { Remove-Item -Recurse -Force $p }
}
foreach ($old in 'update-pending', 'update-rolled-back') {
    $p = Join-Path $Dest $old
    if (Test-Path $p) { Remove-Item -Force $p }
}
try {
    Copy-Item -Recurse -Path (Join-Path $Src 'nyra') -Destination (Join-Path $Dest 'app') -ErrorAction Stop
} catch { Fail "No pude copiar el programa: $_" }
Get-ChildItem -Path (Join-Path $Dest 'app') -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
Copy-Item -Force -Path (Join-Path $PSScriptRoot 'kaesar.pyw') -Destination (Join-Path $Dest 'kaesar.pyw')
Copy-Item -Force -Path (Join-Path $PSScriptRoot 'desinstalar.ps1') -Destination (Join-Path $Dest 'desinstalar.ps1')
Copy-Item -Force -Path (Join-Path $PSScriptRoot 'requirements.txt') -Destination (Join-Path $Dest 'requirements.txt')

Say 'Pruebas internas…'
$env:PYTHONUTF8 = '1'
& $VPy (Join-Path $Dest 'app\selftest.py') 2>&1 | Tee-Object -Append -FilePath $Log | Select-Object -Last 2
if ($LASTEXITCODE -ne 0) { Fail "Las pruebas internas fallaron. Mándale a quien te pasó Kaesar el archivo $Log" }

# ------------------------------------------------------------------ accesos directos
Say 'Creando accesos directos…'
$shell = New-Object -ComObject WScript.Shell
$icon = Join-Path $Dest 'app\assets\kaesar.ico'
$launcher = '"' + (Join-Path $Dest 'kaesar.pyw') + '"'
function New-Link($path, $arguments, $description, $target = $VPyw) {
    $s = $shell.CreateShortcut($path)
    $s.TargetPath = $target
    $s.Arguments = $arguments
    $s.WorkingDirectory = $Dest
    $s.IconLocation = $icon
    $s.Description = $description
    $s.Save()
}
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Kaesar'
New-Item -ItemType Directory -Force -Path $menu | Out-Null
New-Link (Join-Path $menu 'Kaesar.lnk') $launcher 'Kaesar, tu compañero de escritorio'
New-Link (Join-Path $menu 'Kaesar - Ajustes.lnk') "$launcher --settings" 'Ajustes de Kaesar'
New-Link (Join-Path $menu 'Kaesar - Hablarle por voz.lnk') "$launcher --listen" 'Hablarle a Kaesar'
$uninstall = '-NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $Dest 'desinstalar.ps1') + '"'
New-Link (Join-Path $menu 'Desinstalar Kaesar.lnk') $uninstall 'Quitar Kaesar del PC' 'powershell.exe'
if (-not $SinEscritorio) {
    New-Link (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Kaesar.lnk') $launcher 'Kaesar, tu compañero de escritorio'
}
$startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'Kaesar.lnk'
if (Test-Path $startup) { New-Link $startup $launcher 'Kaesar' }      # actualizar si ya arrancaba con Windows

# ------------------------------------------------------------------ Claude Code
function Find-Claude {
    foreach ($c in @((Join-Path $env:USERPROFILE '.local\bin\claude.exe'),
                     (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\claude.exe'))) {
        if (Test-Path $c) { return $c }
    }
    $cmd = Get-Command claude -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

if (-not $SinClaude) {
    Say 'Conectando el cerebro (Claude Code con tu cuenta de Claude, sin API key)…'
    $claude = Find-Claude
    if (-not $claude) {
        Info 'Instalando Claude Code (instalador oficial de Anthropic)…'
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -Command 'irm https://claude.ai/install.ps1 | iex'
        $claude = Find-Claude
    }
    if (-not $claude) {
        Warn 'No pude instalar Claude Code. Hazlo luego desde Ajustes -> Cerebro -> Instalar Claude Code.'
    } else {
        Info "Claude Code: $claude"
        & $claude auth status *> $null
        if ($LASTEXITCODE -ne 0) {
            Write-Host ''
            Write-Host '    Ahora se abrirá tu navegador para entrar con tu cuenta de Claude (Pro o Max).' -ForegroundColor Cyan
            Write-Host '    Si te pide un código, cópialo aquí y pulsa Enter.' -ForegroundColor Cyan
            Write-Host ''
            & $claude auth login
            & $claude auth status *> $null
            if ($LASTEXITCODE -eq 0) { Info 'Sesión iniciada.' }
            else { Warn 'No se completó el inicio de sesión. Puedes hacerlo luego en Ajustes -> Cerebro -> Iniciar sesión.' }
        } else {
            Info 'Ya tenías la sesión iniciada.'
        }
    }
}

# ------------------------------------------------------------------ listo
Say 'Abriendo Kaesar…'
Start-Process -FilePath $VPyw -ArgumentList $launcher -WorkingDirectory $Dest
Write-Host ''
Write-Host '  ¡Listo! Kaesar aparece encima de la barra de tareas.' -ForegroundColor Green
Write-Host '  - Clic en él para escribirle; clic derecho para el menú.'
Write-Host '  - Alt + Z para hablarle por voz (se cambia en Ajustes -> Voz).'
Write-Host '  - Lo encuentras en el menú Inicio como «Kaesar» y en la bandeja del sistema.'
Write-Host ''
