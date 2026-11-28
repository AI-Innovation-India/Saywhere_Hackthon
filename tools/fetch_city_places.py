"""Download NAMED OpenStreetMap landmarks for Chennai and Bengaluru in 3x3 tiles,
saving compact gzipped gazetteers (< 10 MB each).

Usage:
    python tools/fetch_city_places.py
"""
from __future__ import annotations

import gzip
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.build_gazetteer import category_of, roman_aliases  # noqa: E402

DATA_DIR = ROOT / "data"

CITIES = {
    "chennai": (12.80, 80.05, 13.20, 80.32),
    "bengaluru": (12.80, 77.45, 13.15, 77.78),
}

MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

QUERY_TMPL = (
    '[out:json][timeout:120];('
    'nwr["amenity"~"^(fuel|place_of_worship|school|college|hospital|clinic|bank|atm|pharmacy|police|post_office|bus_station|cinema|marketplace|restaurant|fast_food|cafe)$"](%s,%s,%s,%s);'
    'nwr["shop"](%s,%s,%s,%s);'
    'nwr["highway"="bus_stop"](%s,%s,%s,%s);'
    'nwr["railway"="station"](%s,%s,%s,%s);'
    'nwr["public_transport"="station"](%s,%s,%s,%s);'
    'nwr["tourism"~"^(hotel|attraction)$"](%s,%s,%s,%s);'
    'nwr["leisure"="park"](%s,%s,%s,%s);'
    'nwr["office"="company"](%s,%s,%s,%s);'
    'nwr["building"]["name"]["brand"](%s,%s,%s,%s);'
    'nwr["building"]["name"]["shop"](%s,%s,%s,%s);'
    'nwr["building"]["name"]["amenity"](%s,%s,%s,%s);'
    ');out center tags;'
)


def _fetch_tile(bbox: tuple[float, float, float, float]) -> dict:
    q = QUERY_TMPL % (bbox * 11)
    data = urllib.parse.urlencode({"data": q}).encode()
    for attempt in range(3):
        for url in MIRRORS:
            try:
                req = urllib.request.Request(url, data=data, headers={"User-Agent": "SayWhere-hackathon/1.0"})
                with urllib.request.urlopen(req, timeout=150) as resp:
                    return json.loads(resp.read())
            except Exception as e:
                print(f"    retry {attempt + 1} ({url}): {e}")
                time.sleep(2)
    raise RuntimeError(f"failed Overpass tile {bbox}")


def fetch_city(name: str, bbox: tuple[float, float, float, float], grid: int = 3) -> Path:
    south, west, north, east = bbox
    dlat = (north - south) / grid
    dlon = (east - west) / grid

    pois: list[dict] = []
    seen_osm: set[tuple[str, int]] = set()
    seen_key: set[tuple] = set()

    for i in range(grid):
        for j in range(grid):
            tb = (
                round(south + i * dlat, 5),
                round(west + j * dlon, 5),
                round(south + (i + 1) * dlat, 5),
                round(west + (j + 1) * dlon, 5),
            )
            print(f"[{name}] tile ({i+1},{j+1})/{grid}x{grid} {tb}...")
            raw = _fetch_tile(tb)
            for e in raw.get("elements", []):
                oid = (e.get("type", ""), e.get("id", 0))
                if oid in seen_osm:
                    continue
                seen_osm.add(oid)
                t = e.get("tags", {})
                nm = (t.get("name") or t.get("name:en") or "").strip()
                if not nm:
                    continue
                lat = e.get("lat") or (e.get("center") or {}).get("lat")
                lon = e.get("lon") or (e.get("center") or {}).get("lon")
                if lat is None or lon is None:
                    continue
                if t.get("building") and not (t.get("brand") or t.get("shop") or t.get("amenity")):
                    continue

                raw_cat = (
                    t.get("amenity")
                    or t.get("shop")
                    or ("bus_stop" if t.get("highway") == "bus_stop" else "")
                    or ("railway_station" if t.get("railway") == "station" else "")
                    or ("station" if t.get("public_transport") == "station" else "")
                    or t.get("tourism")
                    or t.get("leisure")
                    or t.get("office")
                    or ""
                )
                cat = category_of(raw_cat, t.get("religion", ""), nm, t.get("brand", ""))
                lat_r, lon_r = round(float(lat), 5), round(float(lon), 5)
                key = (nm.lower(), cat, round(lat_r, 4), round(lon_r, 4))
                if key in seen_key:
                    continue
                seen_key.add(key)

                aliases = []
                for field in (t.get("name:en", ""), t.get("name:ta", ""), t.get("alt_name", "")):
                    f_clean = field.strip()
                    if f_clean and f_clean.lower() != nm.lower():
                        aliases.append(f_clean)
                rom = roman_aliases(nm + " " + t.get("name:ta", ""))
                if rom:
                    aliases.append(rom)

                pois.append({
                    "id": len(pois),
                    "name": nm,
                    "category": cat,
                    "brand": (t.get("brand") or "").strip(),
                    "alias": " ".join(aliases),
                    "lat": lat_r,
                    "lon": lon_r,
                })
            time.sleep(0.5)

    dest = DATA_DIR / f"gazetteer_{name}.json.gz"
    raw_bytes = json.dumps(pois, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with gzip.open(dest, "wb", compresslevel=6) as f:
        f.write(raw_bytes)
    mb = dest.stat().st_size / (1024 * 1024)
    print(f"[{name}] saved {len(pois)} named places -> {dest.name} ({mb:.2f} MB)")
    return dest


def main() -> None:
    for city, bbox in CITIES.items():
        fetch_city(city, bbox)


if __name__ == "__main__":
    main()
