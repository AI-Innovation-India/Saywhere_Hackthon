"""Download drivable OpenStreetMap roads for Chennai and Bengaluru in tiles,
saving compact gzipped graphs (< 25 MB each) for SayWhere A* routing.

Usage:
    python tools/fetch_city_roads.py
"""
from __future__ import annotations

import gzip
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

CITIES = {
    "chennai": (12.80, 80.05, 13.20, 80.32),
    "bengaluru": (12.80, 77.45, 13.15, 77.78),
}

KEEP_HIGHWAYS = {
    "motorway", "trunk", "primary", "secondary", "tertiary",
    "unclassified", "residential", "living_street", "service",
}

MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

QUERY_TMPL = (
    '[out:json][timeout:120];'
    'way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|service)(_link)?$"]'
    '(%s,%s,%s,%s);out body;>;out skel qt;'
)


def _fetch_tile(bbox: tuple[float, float, float, float]) -> dict:
    q = QUERY_TMPL % bbox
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

    all_nodes: dict[str, list[float]] = {}
    ways_by_id: dict[int, dict] = {}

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
                et = e.get("type")
                if et == "node":
                    all_nodes[str(e["id"])] = [round(e["lat"], 6), round(e["lon"], 6)]
                elif et == "way":
                    wid = e["id"]
                    if wid in ways_by_id:
                        continue
                    t = e.get("tags", {})
                    h = t.get("highway", "")
                    if h.replace("_link", "") not in KEEP_HIGHWAYS:
                        continue
                    w = {"h": h, "nd": e["nodes"]}
                    if t.get("width"):
                        w["w"] = t["width"]
                    if t.get("maxwidth"):
                        w["mw"] = t["maxwidth"]
                    if t.get("lanes"):
                        w["l"] = t["lanes"]
                    if t.get("oneway"):
                        w["o"] = t["oneway"]
                    if t.get("surface"):
                        w["s"] = t["surface"]
                    if t.get("name"):
                        w["n"] = t["name"]
                    acc = t.get("access") or t.get("motor_vehicle")
                    if acc:
                        w["a"] = acc
                    ways_by_id[wid] = w
            time.sleep(0.5)

    used_nodes: dict[str, list[float]] = {}
    ways = list(ways_by_id.values())
    for w in ways:
        for nid in w["nd"]:
            sn = str(nid)
            if sn in all_nodes and sn not in used_nodes:
                used_nodes[sn] = all_nodes[sn]

    payload = {
        "bbox": list(bbox),
        "source": "OpenStreetMap via Overpass",
        "fetched": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "nodes": used_nodes,
        "ways": ways,
    }
    dest = DATA_DIR / f"roads_{name}.json.gz"
    raw_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with gzip.open(dest, "wb", compresslevel=6) as f:
        f.write(raw_bytes)
    mb = dest.stat().st_size / (1024 * 1024)
    print(f"[{name}] saved {len(used_nodes)} nodes, {len(ways)} ways -> {dest.name} ({mb:.2f} MB)")
    return dest


def main() -> None:
    for city, bbox in CITIES.items():
        fetch_city(city, bbox)


if __name__ == "__main__":
    main()
