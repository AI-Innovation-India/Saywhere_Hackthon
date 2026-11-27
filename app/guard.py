"""Basic protection for a public demo link.

Rahul's masterclass warning: anyone with your URL can burn your paid credits. So:
  * per-visitor request limits on the endpoints that cost money or CPU
  * a daily cap on paid Sarvam calls (speech-to-text + voice); past it, the app falls
    back to the free browser voice instead of spending more
  * the phone line only accepts audio streams that carry our secret token
Keys never leave the server: the browser only ever sees true/false for "is a key set".
All limits are env-configurable; defaults suit a hackathon demo.
"""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse

# path prefix -> (requests, per seconds) for one visitor
LIMITS = {
    "/api/turn": (60, 60),
    "/api/peek": (240, 60),     # live guess fires as words arrive
    "/api/stt": (30, 60),
    "/api/tts": (40, 60),
    "/api/route": (30, 60),
    "/api/road_report": (10, 60),
    "/api/session": (20, 60),
}
_hits: dict[tuple[str, str], deque] = defaultdict(deque)
_lock = threading.Lock()


def _client(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?"))


def allow(key: str, path: str, now: float | None = None) -> bool:
    rule = next((v for p, v in LIMITS.items() if path.startswith(p)), None)
    if not rule:
        return True
    n, per = rule
    now = now or time.time()
    with _lock:
        q = _hits[(key, path)]
        while q and now - q[0] > per:
            q.popleft()
        if len(q) >= n:
            return False
        q.append(now)
        return True


async def rate_limit_middleware(request: Request, call_next):
    if os.getenv("RATE_LIMIT", "on") != "off" and not allow(_client(request), request.url.path):
        return JSONResponse({"error": "Too many requests from you. Wait a minute."}, status_code=429)
    return await call_next(request)


# ---------------------------------------------------------------- paid-credit cap
_day = {"date": "", "count": 0}


def sarvam_budget_ok() -> bool:
    """True if one more paid Sarvam call is allowed today (resets at midnight server time)."""
    limit = int(os.getenv("SARVAM_DAILY_LIMIT", "600"))
    today = time.strftime("%Y-%m-%d")
    with _lock:
        if _day["date"] != today:
            _day.update(date=today, count=0)
        if _day["count"] >= limit:
            return False
        _day["count"] += 1
        return True


def sarvam_usage() -> dict:
    return {"date": _day["date"], "used": _day["count"], "limit": int(os.getenv("SARVAM_DAILY_LIMIT", "600"))}


# ---------------------------------------------------------------- phone line
def phone_token() -> str:
    return os.getenv("PHONE_WS_TOKEN", "")


def phone_token_ok(given: str | None) -> bool:
    want = phone_token()
    return not want or given == want


MAX_CALLS = int(os.getenv("PHONE_MAX_CALLS", "3"))
MAX_CALL_SECONDS = int(os.getenv("PHONE_MAX_CALL_SECONDS", "600"))
