@echo off
rem Compatibilidad: el lanzador se llama ahora kasaii.cmd
call "%~dp0kasaii.cmd" %*
exit /b %ERRORLEVEL%
