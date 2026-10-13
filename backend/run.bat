@echo off
REM Levanta el backend FastAPI (crea el venv la primera vez).
title Gift Exchange - Backend
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [backend] Creando entorno virtual de Python...
  python -m venv .venv
  echo [backend] Instalando dependencias...
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

echo [backend] Servidor en http://127.0.0.1:8000
".venv\Scripts\python.exe" main.py
