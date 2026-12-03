@echo off
setlocal
if not exist backend\.venv\Scripts\python.exe (
  py -3.12 -m venv backend\.venv
  if errorlevel 1 exit /b 1
)
set "PYTHON=backend\.venv\Scripts\python.exe"
"%PYTHON%" -m pip install -r backend\requirements.txt
if errorlevel 1 exit /b 1
if not exist backend\data\land_union.geojson (
  "%PYTHON%" backend\scripts\download_geodata.py
  if errorlevel 1 exit /b 1
)
"%PYTHON%" -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
