# Construye KASAII-Setup-x64.exe: instalador de Windows con su propio Python (el usuario no necesita instalar nada).
# Lo usa .github/workflows/release.yml y también se puede ejecutar en un Windows con Inno Setup 6:
#   powershell -ExecutionPolicy Bypass -File tools\windows\build.ps1 [-Out dist]
#
# Python incluido: python-build-standalone (el mismo que la AppImage). Trae venv y pip, que hacen falta para que
# los servidores MCP creen su propio .venv (el «embeddable» de python.org no los trae).
param(
    [string]$Out = "dist",
    [string]$PySeries = "3.12"
)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location $Root
$Stage = Join-Path $Root "build\windows"
if (Test-Path $Stage) { Remove-Item $Stage -Recurse -Force }
New-Item -ItemType Directory -Force -Path $Stage, $Out | Out-Null

$v = (Select-String -Path kasaii\__init__.py -Pattern '__version__\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
Write-Host "KASAII $v"

# --- Python (python-build-standalone, x86_64-pc-windows-msvc, install_only)
Write-Host "Buscando Python $PySeries (python-build-standalone)..."
$headers = @{ "User-Agent" = "kasaii-build" }
if ($env:GH_TOKEN) { $headers["Authorization"] = "Bearer $env:GH_TOKEN" }
$rel = Invoke-RestMethod -Headers $headers "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
$pat = "^cpython-" + [regex]::Escape($PySeries) + "\.\d+\+\d+-x86_64-pc-windows-msvc-install_only\.tar\.gz$"
$asset = $rel.assets | Where-Object { $_.name -match $pat } | Select-Object -First 1
if (-not $asset) { throw "No encuentro la descarga de Python $PySeries para Windows." }
Write-Host $asset.name
$tgz = Join-Path $Stage "python.tar.gz"
Invoke-WebRequest -Headers $headers $asset.browser_download_url -OutFile $tgz
$tar = "$env:SystemRoot\System32\tar.exe"                 # bsdtar de Windows (el tar de Git no entiende C:\)
& $tar -xzf $tgz -C $Stage                                 # → $Stage\python
if ($LASTEXITCODE -ne 0) { throw "No se pudo descomprimir Python." }
Remove-Item $tgz
foreach ($d in "Lib\test", "Lib\idlelib", "Lib\tkinter", "Lib\turtledemo", "tcl") {
    $p = Join-Path $Stage "python\$d"; if (Test-Path $p) { Remove-Item $p -Recurse -Force }
}

# --- Programa: app\kasaii + app\webui, lanzador KASAII.pyw, kasaii.cmd (terminal) e icono
New-Item -ItemType Directory -Force -Path "$Stage\app" | Out-Null
git archive --format=zip -o "$Stage\app.zip" HEAD kasaii webui     # zip: sin tuberías binarias en PowerShell 5
Expand-Archive "$Stage\app.zip" -DestinationPath "$Stage\app"
Remove-Item "$Stage\app.zip"
Copy-Item tools\windows\KASAII.pyw $Stage
Copy-Item brand\favicon.ico "$Stage\kasaii.ico"
Set-Content -Path "$Stage\kasaii.cmd" -Encoding Ascii -Value "@echo off`r`n`"%~dp0python\python.exe`" `"%~dp0KASAII.pyw`" %*"

# --- El paquete arranca
& "$Stage\python\python.exe" "$Stage\KASAII.pyw" --version
if ($LASTEXITCODE -ne 0) { throw "KASAII no arranca con el Python incluido." }
& "$Stage\python\python.exe" -c "import venv, ensurepip, ssl, sqlite3; print('venv/ensurepip/ssl/sqlite3 OK')"
if ($LASTEXITCODE -ne 0) { throw "Al Python incluido le faltan módulos." }

# --- Instalador (Inno Setup 6; en los runners de GitHub se instala con choco si no está)
$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) {
    Write-Host "Instalando Inno Setup..."
    choco install innosetup -y --no-progress | Out-Host
}
if (-not (Test-Path $iscc)) { throw "No encuentro Inno Setup 6 ($iscc)." }
$OutAbs = (Resolve-Path $Out).Path
& $iscc "/DAppVersion=$v" "/DSrc=$Stage" "/DOut=$OutAbs" tools\windows\kasaii.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup falló." }

$exe = Join-Path $OutAbs "KASAII-Setup-x64.exe"
$h = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower()
Set-Content -Path "$exe.sha256" -Encoding Ascii -Value "$h  KASAII-Setup-x64.exe"
Write-Host ("OK: {0} ({1:N0} MB)" -f $exe, ((Get-Item $exe).Length / 1MB))
