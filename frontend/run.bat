@echo off
REM Levanta el frontend Vue + Vite (instala node_modules la primera vez).
title Gift Exchange - Frontend
cd /d "%~dp0"

if not exist "node_modules" (
  echo [frontend] Instalando dependencias de Node...
  call npm install
)

echo [frontend] Servidor en http://localhost:5173
call npm run dev
