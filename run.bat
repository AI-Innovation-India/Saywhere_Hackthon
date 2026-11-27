@echo off
REM Double-click to start SayWhere on Windows. Then open http://localhost:8000
cd /d %~dp0
if not exist .venv (
  python -m venv .venv
  .venv\Scripts\pip install -r requirements.txt
)
start "" http://localhost:8000
REM Auto-restart when code or map data changes: after an update just refresh the browser.
.venv\Scripts\pip install -q watchfiles >nul 2>&1
.venv\Scripts\uvicorn app.main:app --port 8000 --reload --reload-dir app --reload-dir data --reload-include "*.json" --reload-exclude "incidents.json" --reload-exclude "road_feedback.json"
