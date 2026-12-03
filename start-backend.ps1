$ErrorActionPreference = "Stop"
if (-not (Test-Path "backend\.venv\Scripts\python.exe")) {
    py -3.12 -m venv backend\.venv
}
$Python = "backend\.venv\Scripts\python.exe"
& $Python -m pip install -r backend\requirements.txt
if (-not (Test-Path "backend\data\land_union.geojson")) {
    & $Python backend\scripts\download_geodata.py
}
& $Python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
