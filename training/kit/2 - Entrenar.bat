@echo off
chcp 65001 >nul
title Entrenamiento de aves - NO cerrar esta ventana
cd /d "%~dp0"
set PYTHONUTF8=1
call :uv || exit /b 1
uv run --python 3.12 python entrenar.py %*
pause
exit /b 0

:uv
where uv >nul 2>nul && exit /b 0
if exist "%USERPROFILE%\.local\bin\uv.exe" goto uvpath
echo Instalando uv, solo la primera vez...
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
:uvpath
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>nul && exit /b 0
echo No se pudo instalar uv. Revisa la conexion a internet.
pause
exit /b 1
