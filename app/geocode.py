"""Optional street-address geocoding fallback via Ola Maps API.

Used ONLY when OLA_MAPS_KEY is set and our own landmark/street map is not confident enough.
With no key (or on error/timeout/cap), returns None so SayWhere behaves identically to offline mode.
"""
from __future__ import annotations

import math
import os
import re
import threading
import time

import httpx
from rapidfuzz import fuzz

from . import lexicon as L

OLA_GEOCODE_URL = "https://api.olamaps.io/places/v1/geocode"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
TIMEOUT_S = 1.5          # a caller is waiting: never hold the reply longer
CITY_RADIUS_M = 30000.0
LANDMARK_MAX_DIST_M = 1500.0

_ROOFTOP_TYPES = {"rooftop", "street_address", "premise", "subpremise", "house", "building"}
_STREET_TYPES = {"route", "street_number", "intersection", "establishment", "point_of_interest", "road", "highway", "residential"}
_LOCALITY_TYPES = {
    "locality", "sublocality", "sublocality_level_1", "sublocality_level_2",
    "neighborhood", "administrative_area_level_1", "administrative_area_level_2",
    "administrative_area_level_3", "country", "postal_code",
}
_LOCALITY_WORD_RE = re.compile(r"\b([a-z0-9]+(?:\s+[a-z0-9]+)?\s*(?:nagar|colony|layout|block|puram|pakkam))\b", re.I)

_CACHE: dict[str, dict | None] = {}
_LOCK = threading.Lock()
_DAILY = {"day": "", "count": 0}


def _haversine(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000.0 * math.asin(math.sqrt(h))


def _log_fail(sid: str | None, reason: str, query: str = "") -> None:
    try:
        from . import calllog
        calllog.log(sid, "GEOCODE_FAIL", reason=reason, query=query)
    except Exception:
        pass


def _precision_of(item: dict) -> str:
    types = {str(t).lower() for t in (item.get("types") or [])}
    pt = str(item.get("place_type") or "").lower()
    if pt:
        types.add(pt)
    if types & _ROOFTOP_TYPES:
        return "rooftop"
    if types & _STREET_TYPES:
        return "street"
    if types & _LOCALITY_TYPES:
        return "locality"
    return "other"


def _locality_hint(text: str, area: str | None) -> str | None:
    if area:
        return area.strip().lower()
    m = _LOCALITY_WORD_RE.search(text or "")
    return m.group(1).strip().lower() if m else None


def _budget_ok() -> bool:
    try:
        limit = int(os.getenv("OLA_DAILY_LIMIT", "300"))
    except ValueError:
        limit = 300
    today = time.strftime("%Y-%m-%d", time.gmtime())
    with _LOCK:
        if _DAILY["day"] != today:
            _DAILY["day"] = today
            _DAILY["count"] = 0
        if _DAILY["count"] >= limit:
            return False
        _DAILY["count"] += 1
        return True


def geocode_address(text: str, city: str, area: str | None = None,
                    door: str | None = None, sid: str | None = None) -> dict | None:
    """Geocode a street address via Ola Maps (if OLA_MAPS_KEY is set) or Nominatim (if NOMINATIM_GEOCODE=on)."""
    key = os.getenv("OLA_MAPS_KEY", "").strip()
    use_nom = os.getenv("NOMINATIM_GEOCODE", "").strip().lower() in ("1", "true", "on", "yes")
    if use_nom and not key and os.getenv("SAYWHERE_NO_FETCH"):
        use_nom = False
    if not key and not use_nom:
        return None
    parts = [p.strip() for p in (door, text, area, city.capitalize() if city else "", "India") if p and p.strip()]
    query = ", ".join(parts)
    cache_key = ("ola:" if key else "nom:") + query.lower()
    if cache_key in _CACHE:
        return _CACHE[cache_key]
    if key and not _budget_ok():
        _log_fail(sid, "daily_limit_exceeded", query)
        return None
    try:
        if key:
            resp = httpx.get(OLA_GEOCODE_URL, params={"address": query, "api_key": key}, timeout=TIMEOUT_S)
            if resp.status_code != 200:
                _log_fail(sid, f"http_{resp.status_code}", query)
                return None
            results = (resp.json().get("geocoding_results") or [])
            if not results:
                _CACHE[cache_key] = None
                return None
            best = results[0]
            loc = (best.get("geometry") or {}).get("location") or {}
            lat, lon = loc.get("lat"), loc.get("lng")
            formatted = str(best.get("formatted_address") or "")
            precision = _precision_of(best)
        else:
            resp = httpx.get(
                NOMINATIM_URL,
                params={"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "in"},
                headers={"User-Agent": "SayWhere-hackathon/1.0"},
                timeout=TIMEOUT_S,
            )
            if resp.status_code != 200:
                _log_fail(sid, f"nom_http_{resp.status_code}", query)
                return None
            results = resp.json() or []
            if not results:
                _CACHE[cache_key] = None
                return None
            best = results[0]
            lat, lon = best.get("lat"), best.get("lon")
            formatted = str(best.get("display_name") or "")
            precision = _precision_of({"place_type": best.get("addresstype") or best.get("type") or "", "types": [best.get("category") or ""]})

        if lat is None or lon is None:
            _CACHE[cache_key] = None
            return None
        hint = _locality_hint(text, area)
        locality_ok = True if not hint else fuzz.partial_ratio(hint, formatted.lower()) >= 85
        out = {
            "lat": float(lat),
            "lon": float(lon),
            "formatted": formatted,
            "locality_ok": locality_ok,
            "precision": precision,
        }
        _CACHE[cache_key] = out
        return out
    except Exception as e:
        _log_fail(sid, type(e).__name__, query)
        return None


def safe_to_use(res: dict | None, city: str, area: str | None = None, text: str = "",
                landmark_pos: tuple[float, float] | None = None) -> bool:
    """Safety gate: reject locality centroids, wrong-city/wrong-locality hits, or pins >1.5 km from a confident landmark."""
    if not res or not res.get("locality_ok"):
        return False
    # the caller must have named WHERE (an area or nagar): "Gandhi Street" alone fits hundreds of streets
    hint = _locality_hint(text, area)
    if not hint:
        return False
    # "2nd Street", "3rd Cross": a bare numbered street is only safe inside a named nagar / block / layout,
    # never just "Velachery" (28 Nov: a 2nd Street 2.6 km away nearly went to the crew)
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    kinds = {"street", "st", "road", "rd", "cross", "main", "lane", "avenue"}
    bare = bool(words) and all(w in kinds or any(c.isdigit() for c in w) for w in words)
    if bare and not _LOCALITY_WORD_RE.search(text or "") and not _LOCALITY_WORD_RE.search(hint):
        return False
    if res.get("precision") not in ("rooftop", "street"):
        return False
    centre = L.CITY_CENTRES.get(city)
    pt = (res["lat"], res["lon"])
    if centre and _haversine(pt, centre) > CITY_RADIUS_M:
        return False
    if landmark_pos and _haversine(pt, landmark_pos) > LANDMARK_MAX_DIST_M:
        return False
    return True
