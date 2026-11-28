"""Developer call log, OFF by default (nothing is written unless SAYWHERE_DEBUG_LOG=1).

Used while fixing voice bugs: one file per call, logs/<date>/<HHMMSS>_<session>.log
Each line: clock  +seconds-into-call  EVENT  details. Never enable it with real callers.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
_FILES: dict[str, tuple[Path, float]] = {}
IST = 19800  # Docker runs in UTC; log in India time


def _t(now: float):
    return time.gmtime(now + IST)


def enabled() -> bool:
    return os.getenv("SAYWHERE_DEBUG_LOG", "0").strip().lower() in ("1", "true", "on", "yes")


def _file(sid: str) -> tuple[Path, float]:
    if sid not in _FILES:
        now = time.time()
        d = LOG_DIR / time.strftime("%Y-%m-%d", _t(now))
        d.mkdir(parents=True, exist_ok=True)
        _FILES[sid] = (d / f"{time.strftime('%H%M%S', _t(now))}_{(sid or 'nosession')[:8]}.log", now)
    return _FILES[sid]


def log(sid: str | None, event: str, **data) -> None:
    if not enabled():
        return
    try:
        path, t0 = _file(sid or "nosession")
        now = time.time()
        clock = time.strftime("%H:%M:%S", _t(now)) + f".{int(now * 1000) % 1000:03d}"
        parts = []
        for k, v in data.items():
            if v is None or v == "" or v == [] or v == {}:
                continue
            parts.append(f"{k}={v if isinstance(v, (int, float)) else json.dumps(v, ensure_ascii=False, default=str)}")
        with path.open("a", encoding="utf-8") as f:
            f.write(f"{clock} +{now - t0:6.1f}s  {event:<14} {' '.join(parts)}\n")
    except Exception:
        pass  # logging must never break a call


def summarize_turn(out: dict) -> dict:
    """Pick the parts of a /api/turn reply that explain what the AI understood."""
    ex = out.get("extraction") or {}
    res = out.get("result") or {}
    cands = []
    for c in (res.get("candidates") or [])[:3]:
        cands.append({"conf": c.get("confidence"),
                      "landmarks": [lm.get("name") for lm in (c.get("landmarks") or [])],
                      "at": [round(c.get("lat", 0), 4), round(c.get("lon", 0), 4)]})
    mentions = ex.get("mentions") if isinstance(ex, dict) else None
    return {"state": out.get("state"), "lang": out.get("lang"), "emergency": out.get("emergency"),
            "mentions": [m.get("text") if isinstance(m, dict) else str(m) for m in (mentions or [])],
            "status": res.get("status"), "top3": cands,
            "chosen": (out.get("chosen") or {}).get("landmarks") if isinstance(out.get("chosen"), dict) else out.get("chosen"),
            "city": (out.get("snapshot") or {}).get("city")}
