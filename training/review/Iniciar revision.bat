@echo off
chcp 65001 >nul
title Revision de aves - Label Studio - cerrar esta ventana para terminar
cd /d "%~dp0"
call :uv || exit /b 1
uvx --python 3.12 --exclude-newer 2026-11-15 --from label-studio==1.23.2 python "%~dp0labelstudio\revisar.py"
pause
exit /b 0

:uv
where uvx >nul 2>nul && exit /b 0
if exist "%USERPROFILE%\.local\bin\uvx.exe" goto uvpath
echo Instalando uv, solo la primera vez...
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
:uvpath
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uvx >nul 2>nul && exit /b 0
echo No se pudo instalar uv. Revisar la conexion a internet y avisar a Manuel.
pause
exit /b 1
