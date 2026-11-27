#!/usr/bin/env bash
# Start SayWhere on Mac/Linux. Then open http://localhost:8000
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -r requirements.txt; }
# Auto-restart when code or map data changes: after an update just refresh the browser.
.venv/bin/pip install -q watchfiles >/dev/null 2>&1
.venv/bin/uvicorn app.main:app --port 8000 --reload --reload-dir app --reload-dir data --reload-include "*.json" --reload-exclude "incidents.json" --reload-exclude "road_feedback.json"
