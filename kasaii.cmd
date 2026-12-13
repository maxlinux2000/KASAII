@echo off
rem KASAII - lanzador para Windows.
rem   Doble clic         -> arranca la WebUI y la abre en el navegador (alli se gestiona todo)
rem   kasaii.cmd install  -> instalacion por consola   (kasaii.cmd --help para ver todo)
setlocal EnableExtensions
chcp 65001 >nul
set "HERE=%~dp0"
if "%HERE:~-1%"=="\" set "HERE=%HERE:~0,-1%"
set "PYTHONPATH=%HERE%;%PYTHONPATH%"

rem --- buscar Python 3.10+ (evitando el acceso directo falso de Microsoft Store)
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1 && set "PY=python"
if not defined PY goto nopython

if "%~1"=="" goto openui
%PY% -m maple_ai %*
exit /b %ERRORLEVEL%

:openui
rem Arranca la WebUI en segundo plano y abre el navegador; si algo falla, la ventana espera
%PY% -m maple_ai open
if errorlevel 1 pause
exit /b 0

:nopython
echo No se encuentra Python 3.10 o superior.
where winget >nul 2>&1
if errorlevel 1 goto manual
choice /C SN /M "Instalar Python 3.12 ahora con winget"
if errorlevel 2 goto manual
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
echo.
echo Python instalado. Cierra esta ventana y vuelve a abrir KASAII.
pause
exit /b 0

:manual
echo Descargalo de https://www.python.org/downloads/windows/ (marca "Add python.exe to PATH")
echo y vuelve a abrir KASAII.
pause
exit /b 1
