"""Add named places (data/osm_named_places.txt) to data/gazetteer.json, skipping ones it already has.

Why: the first gazetteer kept only ~18 kinds of place (temples, banks, bus stops...). Callers name
the big shops, jewellers, marriage halls and restaurants just as often ("Pothys Swarna Mahal").

Usage:  python tools/merge_places.py
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.translit import ta_to_latin  # noqa: E402


def dist(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def key(name):
    return "".join(ch for ch in name.lower() if ch.isalnum())


def main():
    gz_path = ROOT / "data" / "gazetteer.json"
    gz = json.loads(gz_path.read_text(encoding="utf-8"))
    next_id = max(p["id"] for p in gz) + 1
    added = 0
    for line in (ROOT / "data" / "osm_named_places.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, cat, lat, lon, ta, brand = (line.split("|") + [""] * 6)[:6]
        lat, lon = float(lat), float(lon)
        k = key(name)
        if any(key(p["name"]) == k and dist((p["lat"], p["lon"]), (lat, lon)) < 120 for p in gz):
            continue                                   # already there
        alias = ta_to_latin(ta) if ta else ""
        gz.append({"id": next_id, "name": name, "category": cat, "brand": brand, "alias": alias,
                   "lat": lat, "lon": lon, "source": "osm-named"})
        next_id += 1
        added += 1
    gz_path.write_text(json.dumps(gz, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"added {added} places, gazetteer now has {len(gz)}")


if __name__ == "__main__":
    main()
