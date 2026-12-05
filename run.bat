@echo off
echo Starting VitalScan (FastAPI backend + web frontend)...
echo The website will be available at http://localhost:8000
start cmd /k "python backend\app.py"
ping 127.0.0.1 -n 3 > nul
start http://localhost:8000
