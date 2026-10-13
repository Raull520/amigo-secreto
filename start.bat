@echo off
setlocal
title Gift Exchange Launcher

echo ==========================================
echo   Gift Exchange - levantando todo
echo ==========================================
echo.

REM Lanza cada servicio en su propia ventana.
REM Se usa PowerShell (Start-Process) porque desacopla los procesos de forma confiable.
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~dp0backend\run.bat'; Start-Process -FilePath '%~dp0frontend\run.bat'"

echo Esperando a que Vite levante...
ping -n 7 127.0.0.1 >nul

echo Abriendo el navegador en http://localhost:5173
start "" "http://localhost:5173"

echo.
echo Listo. Para apagar todo, cerra las ventanas del Backend y del Frontend.
endlocal
