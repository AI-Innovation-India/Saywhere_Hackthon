"""Shared server state for a 108 centre: open incidents (so a second caller doesn't send a
second ambulance) and the hospital list (so the ambulance goes to a hospital that can treat it).

Both are SIMULATED for the hackathon: incidents live in memory, hospitals come from
OpenStreetMap tags plus name-based guesses that are clearly marked as unverified.
"""
from __future__ import annotations

import json
import os
import math
import re
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOSPITALS_FILE = ROOT / "data" / "hospitals.json"

DUP_RADIUS_M = 300        # two confirmed pins closer than this ...
DUP_WINDOW_S = 15 * 60    # ... within 15 minutes (while ambulance is en route) are the same incident


def haversine(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(h))


# ---------------------------------------------------------------- incidents
_LOCK = threading.Lock()
INCIDENTS_FILE = ROOT / "data" / "incidents.json"


def _load() -> list[dict]:
    try:
        return json.loads(INCIDENTS_FILE.read_text(encoding="utf-8")) if INCIDENTS_FILE.exists() else []
    except Exception:
        return []


def _save():
    if os.getenv("SAYWHERE_NO_FETCH"):          # tests: never touch the real file
        return
    try:
        INCIDENTS_FILE.write_text(json.dumps(INCIDENTS[-200:]), encoding="utf-8")
    except Exception:
        pass


INCIDENTS: list[dict] = [] if os.getenv("SAYWHERE_NO_FETCH") else _load()   # survive a server restart


# Only an event many people SEE (a crash, a fire) is merged into one incident. Two families on one street calling
# about a labour pain and a chest pain are two patients: merging them would leave one without an ambulance.
SCENE_TYPES = {"road accident", "fire"}


def match_or_create(lat: float, lon: float, emergency: str | None, session_id: str,
                    witness: bool = False, casualties: str | None = None, now: float | None = None,
                    door: str = "") -> dict:
    """Return {"incident": {...}, "duplicate": bool, "minutes_ago": int}.
    A caller confirming a spot near an open incident is linked to it instead of opening a new one."""
    now = now or time.time()
    with _LOCK:
        best = None
        for inc in INCIDENTS:
            if now - inc["opened"] > DUP_WINDOW_S or inc.get("closed"):
                continue
            d = haversine((lat, lon), (inc["lat"], inc["lon"]))
            same_kind = emergency in SCENE_TYPES and emergency == inc["emergency"]
            other_door = door and inc.get("door") and door != inc.get("door")
            if d <= DUP_RADIUS_M and same_kind and not other_door and (best is None or d < best[0]):
                best = (d, inc)
        if best:
            inc = best[1]
            if session_id not in inc["callers"]:
                inc["callers"].append(session_id)
            if casualties:                       # a later caller may know more than the first one
                inc["casualties"] = casualties
            _save()
            return {"incident": dict(inc), "duplicate": True,
                    "minutes_ago": max(1, round((now - inc["opened"]) / 60)), "distance_m": round(best[0])}
        inc = {"id": max((i["id"] for i in INCIDENTS), default=0) + 1, "lat": lat, "lon": lon, "emergency": emergency, "opened": now,
               "callers": [session_id], "witness": witness, "casualties": casualties, "door": door}
        INCIDENTS.append(inc)
        _save()
        return {"incident": dict(inc), "duplicate": False, "minutes_ago": 0, "distance_m": 0}


def open_incidents(now: float | None = None) -> list[dict]:
    now = now or time.time()
    return [dict(i, minutes_ago=round((now - i["opened"]) / 60)) for i in INCIDENTS
            if now - i["opened"] <= DUP_WINDOW_S and not i.get("closed")]


def reset_incidents():
    with _LOCK:
        INCIDENTS.clear()
        _save()


# ---------------------------------------------------------------- hospitals
# what each emergency needs, in order of preference
NEEDS = {
    "pregnancy / labour": ["maternity", "emergency"],
    "chest pain / heart": ["cardiac", "emergency"],
    "road accident": ["trauma", "emergency"],
    "bleeding / injury": ["trauma", "emergency"],
    "fall": ["trauma", "emergency"],
    "breathing problem": ["emergency"],
    "unconscious / fainted": ["emergency"],
    "fire": ["burns", "emergency"],
}
SPECIALITY_TAGS = {
    "maternity": ("gynaecology", "obstetrics", "maternity", "midwifery", "neonatology"),
    "cardiac": ("cardiology", "cardiac", "cardiothoracic"),
    "trauma": ("trauma", "orthopaedics", "emergency", "neurosurgery"),
    "burns": ("burns", "plastic_surgery"),
    "children": ("paediatrics", "pediatrics", "neonatology"),
}
NAME_HINTS = {          # guesses from the name only: always reported as unverified
    "maternity": r"maternity|women|fertility|mother|\bivf\b|obstetric|gyna",
    "cardiac": r"heart|cardi",
    "trauma": r"ortho|trauma|accident|bone|neuro",
    "children": r"child|kids|paediatric|pediatric",
    "emergency": r"multi ?-?speciality|multispecialty|super ?speciality|medical college|government hospital|\bgh\b|general hospital",
}


def classify(h: dict) -> dict:
    """Turn raw OSM tags into capabilities, keeping verified (tagged) and guessed (name) apart."""
    tags_spec = (h.get("healthcare:speciality") or "").lower()
    verified, guessed = set(), set()
    if (h.get("emergency") or "").lower() == "yes":
        verified.add("emergency")
    if "24/7" in (h.get("opening_hours") or ""):
        verified.add("24x7")
    for cap, words in SPECIALITY_TAGS.items():
        if any(w in tags_spec for w in words):
            verified.add(cap)
    name = (h.get("name") or "").lower()
    for cap, pat in NAME_HINTS.items():
        if cap not in verified and re.search(pat, name):
            guessed.add(cap)
    kind = "hospital" if (h.get("amenity") == "hospital" or h.get("healthcare") == "hospital"
                          or re.search(r"hospital|medical college|nursing home", name)) else "clinic"
    govt = (h.get("operator:type") or "") in ("government", "public") or bool(
        re.search(r"government|\bgovt\b|\bgh\b|\bphc\b|\buphc\b|primary health|general hospital|cantonment|contonment|corporation", name))
    not_emerg = bool(re.search(r"\beye\b|netralaya|dental|dentist|skin|derma|ayur|siddha|homeo|accupunct|acupunct|accupress|"
                               r"accupoint|diabet|rehab|cancer|kidney|allergy|\bent\b|physio", name)) or \
        any(w in tags_spec for w in ("dentist", "dermatology", "ophthalmology", "homeopathy", "ayurveda", "siddha"))
    if "emergency" in verified:
        not_emerg = False
    # specialty hospitals: only for their own kind of patient, never the default for an unknown emergency
    specialty = ("chest" if re.search(r"thoracic|chest|\btb\b|tubercul|sanatorium", name) else
                 "mental" if re.search(r"psychiat|mental|de-?addiction", name) else
                 "leprosy" if re.search(r"leprosy", name) else None)
    return {"name": h.get("name"), "lat": h["lat"], "lon": h["lon"], "kind": kind, "govt": govt, "not_emergency": not_emerg,
            "specialty": specialty,
            "verified": sorted(verified), "guessed": sorted(guessed - verified), "osm": h.get("id")}


HOSP_BBOX = (12.90, 80.09, 13.02, 80.21)   # a bit wider than the call area: patients can go beyond it
HOSP_QUERY = ('[out:json][timeout:90];('
              'nwr["amenity"~"^(hospital|clinic|doctors)$"](%s,%s,%s,%s);'
              'nwr["healthcare"~"^(hospital|clinic|centre|birthing_centre|midwife)$"](%s,%s,%s,%s););out center tags;')
MIRRORS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
           "https://overpass.kumi.systems/api/interpreter"]
KEEP = ("name", "amenity", "healthcare", "emergency", "opening_hours", "healthcare:speciality", "beds",
        "operator:type", "operator")


def fetch_hospitals(bbox=HOSP_BBOX, dest: Path = HOSPITALS_FILE) -> Path:
    """Download hospitals/clinics with their OSM tags (emergency, opening_hours, speciality)."""
    import urllib.parse
    import urllib.request
    q = HOSP_QUERY % (bbox * 2)
    last = None
    for url in MIRRORS:
        try:
            req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": q}).encode(),
                                         headers={"User-Agent": "SayWhere-hackathon/1.0"})
            raw = json.loads(urllib.request.urlopen(req, timeout=120).read())
            break
        except Exception as e:             # busy mirror: try the next one
            last = e
    else:
        raise RuntimeError(f"all Overpass mirrors failed: {last}")
    out = []
    for e in raw["elements"]:
        t = e.get("tags") or {}
        lat, lon = e.get("lat") or (e.get("center") or {}).get("lat"), e.get("lon") or (e.get("center") or {}).get("lon")
        if t.get("name") and lat:
            out.append({"id": e["type"][0] + str(e["id"]), "lat": round(lat, 5), "lon": round(lon, 5),
                        **{k: t[k] for k in KEEP if k in t}})
    dest.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return dest


_HOSP: list[dict] | None = None
_FETCHING = False


def _background_fetch():
    global _HOSP, _FETCHING
    try:
        fetch_hospitals()
        _HOSP = None                       # reload with the richer data on next use
    except Exception as e:
        print("hospital download failed (using landmark hospitals instead):", e)
    finally:
        _FETCHING = False


def hospitals() -> list[dict]:
    global _HOSP, _FETCHING
    if not HOSPITALS_FILE.exists() and not _FETCHING and not os.getenv("SAYWHERE_NO_FETCH"):
        _FETCHING = True
        threading.Thread(target=_background_fetch, daemon=True).start()
    if _HOSP is None:
        if HOSPITALS_FILE.exists():
            raw = json.loads(HOSPITALS_FILE.read_text(encoding="utf-8"))
        else:   # fall back to the hospitals already in the landmark map (names only, no capability tags)
            gz = json.loads((ROOT / "data" / "gazetteer.json").read_text(encoding="utf-8"))
            raw = [{"name": p["name"], "lat": p["lat"], "lon": p["lon"], "amenity": p["category"]}
                   for p in gz if p.get("category") in ("hospital", "clinic")]
        hs = [classify(h) for h in raw if h.get("name") and h.get("lat")]
        if not HOSPITALS_FILE.exists():
            return hs                      # don't cache the fallback: the download may land any second
        _HOSP = hs
    return _HOSP


def choose_hospital(lat: float, lon: float, emergency: str | None, pool: list[dict] | None = None) -> dict | None:
    """Pick where the ambulance should take the patient.
    Score = road-ish distance with a penalty for every capability we are not sure about."""
    pool = hospitals() if pool is None else pool
    if not pool:
        return None
    needs = NEEDS.get(emergency or "", ["emergency"])
    scored = []
    for h in pool:
        d = haversine((lat, lon), (h["lat"], h["lon"]))
        cost = d
        why = []
        for i, need in enumerate(needs):
            has = need in h["verified"] or (need == "emergency" and "24x7" in h["verified"])
            guess = need in h["guessed"]
            weight = 2500 if i == 0 else 1200             # metres we'd drive extra for this capability
            if has:
                why.append(f"{need} (OSM tag)")
            elif guess:
                cost += weight * 0.4
                why.append(f"{need} (guessed from name — call ahead)")
            elif h["govt"] and need in ("maternity", "emergency"):
                cost += weight * 0.5                       # Govt hospitals usually take emergencies and deliveries
                why.append(f"{need} (government hospital — call ahead)")
            else:
                cost += weight
        if h["kind"] == "clinic":
            cost += 3000                                   # clinics rarely take ambulance cases
        if h.get("not_emergency"):
            continue                                       # eye / dental / skin / ayush / diabetes centres
        if h.get("specialty") and not (h["specialty"] == "chest" and emergency == "breathing problem"):
            continue                                       # chest/TB, mental, leprosy hospitals: not for this patient
        scored.append((cost, h, d, why))
    if not scored:
        return None
    scored.sort(key=lambda x: x[0])
    cost, h, d, why = scored[0]
    alts = [{"name": a[1]["name"], "distance_m": round(a[2]), "why": a[3]} for a in scored[1:3]]
    verified = all("OSM tag" in w for w in why) and len(why) == len(needs)
    return dict(h, distance_m=round(d), needs=needs, why=why, verified_match=verified, alternatives=alts,
                note=None if verified else "Capability not confirmed in the data: dispatcher should phone the hospital before arrival.")
