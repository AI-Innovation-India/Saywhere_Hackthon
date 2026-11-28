"""Ambulance routing on real OpenStreetMap roads.

Two routes are computed with A* (the same idea map apps use: search toward the goal instead of in
every direction):
  * fastest        - shortest drive time, any drivable road
  * ambulance-safe - same, but narrow roads (lanes, service roads, living streets, tracks) cost 4x
                     and roads drivers reported as blocked are removed
The safe route is chosen only if it is at most MAX_DETOUR (25%) longer in time and distance;
otherwise the fastest route is used and the narrow stretch is flagged to the driver.

Traffic: there is no free live-traffic feed, so a time-of-day model slows main roads at peak hours.
It is labelled SIMULATED everywhere it is shown.
"""
from __future__ import annotations

import array
import gc
import gzip
import heapq
import json
import math
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import lexicon

ROOT = Path(__file__).resolve().parent.parent
ROADS_FILE = ROOT / "data" / "roads.json"
CITY_FILES = {
    "chennai": ROOT / "data" / "roads_chennai.json.gz",
    "bengaluru": ROOT / "data" / "roads_bengaluru.json.gz",
}
FEEDBACK_FILE = ROOT / "data" / "road_feedback.json"
BBOX = (12.935, 80.125, 12.990, 80.170)          # south, west, north, east (Pallavaram-Chromepet)

SPEED_KMH = {"motorway": 60, "trunk": 45, "primary": 40, "secondary": 35, "tertiary": 30,
             "unclassified": 25, "road": 20, "residential": 20, "living_street": 10,
             "service": 12, "track": 8}
_CLS_LIST = tuple(SPEED_KMH.keys())
_CLS_ID = {c: i for i, c in enumerate(_CLS_LIST)}
_SPEED_OFF = tuple(SPEED_KMH[c] / 3.6 for c in _CLS_LIST)
_PEAK_FACTOR_BY_ID = None
NOT_FOR_VEHICLES = {"footway", "path", "steps", "cycleway", "pedestrian", "bridleway", "corridor"}
NARROW_CLASSES = {"living_street", "service", "track"}
NARROW_NAME_WORDS = ("lane", "sandhu", "gully", "galli", "sandu", "சந்து")
NARROW_PENALTY = 4.0
MAX_DETOUR = 1.25
PEAK_HOURS = set(range(8, 11)) | set(range(17, 21))
PEAK_FACTOR = {"trunk": 0.45, "primary": 0.45, "secondary": 0.5, "tertiary": 0.65}   # speed multiplier
_SPEED_PEAK = tuple((SPEED_KMH[c] * PEAK_FACTOR.get(c, 0.85)) / 3.6 for c in _CLS_LIST)
OVERPASS_QUERY = ('[out:json][timeout:90];way["highway"](%s,%s,%s,%s);out body;>;out skel qt;')


def haversine(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def fetch_roads(bbox=BBOX, dest: Path = ROADS_FILE) -> Path:
    """Download the road network once (needs internet) and keep a compact local copy."""
    q = OVERPASS_QUERY % bbox
    for url in ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"):
        try:
            req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": q}).encode(),
                                         headers={"User-Agent": "SayWhere-hackathon/1.0"})
            raw = json.loads(urllib.request.urlopen(req, timeout=120).read())
            break
        except Exception:
            raw = None
    if raw is None:
        raise RuntimeError("could not download roads from Overpass")
    nodes, ways = {}, []
    for e in raw["elements"]:
        if e["type"] == "node":
            nodes[str(e["id"])] = [round(e["lat"], 6), round(e["lon"], 6)]
        elif e["type"] == "way":
            t = e.get("tags", {})
            ways.append({"h": t.get("highway", ""), "w": t.get("width", ""), "mw": t.get("maxwidth", ""),
                         "l": t.get("lanes", ""), "o": t.get("oneway", ""), "s": t.get("surface", ""),
                         "n": t.get("name", ""), "a": t.get("access", t.get("motor_vehicle", "")),
                         "nd": e["nodes"]})
    dest.write_text(json.dumps({"bbox": list(bbox), "source": "OpenStreetMap via Overpass",
                                "fetched": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                "nodes": nodes, "ways": ways}), encoding="utf-8")
    return dest


def _num(v: str) -> float | None:
    try:
        return float(str(v).lower().replace("m", "").strip().split(";")[0])
    except ValueError:
        return None


def is_narrow(w: dict) -> bool:
    width = _num(w.get("w", "")) or _num(w.get("mw", ""))
    if width is not None:
        return width < 3.5
    if w.get("h") in NARROW_CLASSES:
        return True
    name = (w.get("n") or "").lower()
    return any(word in name for word in NARROW_NAME_WORDS)


def _grid_key(ci: int, cj: int) -> int:
    return ((ci + 50000) << 17) | (cj + 50000)


class RoadGraph:
    """CSR (Compressed Sparse Row) road graph using flat C arrays (< 90 MB per full city)."""

    def __init__(self, data: dict):
        raw_nodes = data["nodes"]
        id_map: dict[int | str, int] = {}
        lats = array.array("f")
        lons = array.array("f")
        for idx, (k, v) in enumerate(raw_nodes.items()):
            id_map[int(k) if isinstance(k, str) and k.isdigit() else k] = idx
            lats.append(float(v[0]))
            lons.append(float(v[1]))
        raw_nodes.clear()

        n_nodes = len(lats)
        self.lats = lats
        self.lons = lons
        self.source, self.fetched = data.get("source", ""), data.get("fetched", "")

        # Pass 1: filter ways, count degrees, deduplicate street names
        deg = array.array("I", [0]) * n_nodes
        names: list[str] = [""]
        name_map: dict[str, int] = {"": 0}
        parsed_ways: list[tuple[list[int], int, int, int]] = []
        get_id = id_map.get

        for w in data["ways"]:
            cls = w.get("h", "")
            base = cls.replace("_link", "")
            cid = _CLS_ID.get(base)
            if cid is None or cls in NOT_FOR_VEHICLES:
                continue
            if w.get("a") == "no":
                continue
            nd = [idx for n in w["nd"] if (idx := get_id(n)) is not None]
            if len(nd) < 2:
                continue
            narrow = 1 if (is_narrow(w) or w.get("a") in ("private", "destination")) else 0
            meta = cid | (narrow << 4)
            wname = w.get("n") or ""
            nid = name_map.get(wname)
            if nid is None:
                if len(names) < 65535:
                    nid = len(names)
                    names.append(wname)
                    name_map[wname] = nid
                else:
                    nid = 0
            oneway = str(w.get("o", "")).lower()
            ow = -1 if oneway == "-1" else (1 if oneway in ("yes", "1", "true") else 0)
            m_len = len(nd) - 1
            if ow == -1:
                for i in range(m_len):
                    deg[nd[i + 1]] += 1
            elif ow == 1:
                for i in range(m_len):
                    deg[nd[i]] += 1
            else:
                for i in range(m_len):
                    deg[nd[i]] += 1
                    deg[nd[i + 1]] += 1
            parsed_ways.append((nd, meta, nid, ow))

        del id_map, name_map
        data.clear()

        # Build CSR offsets
        head = array.array("I", [0]) * (n_nodes + 1)
        acc = 0
        for i in range(n_nodes):
            acc += deg[i]
            head[i + 1] = acc
        cursor = array.array("I", head[:-1])
        del deg

        edge_to = array.array("I", [0]) * acc
        edge_dist = array.array("f", [0.0]) * acc
        edge_meta = array.array("B", [0]) * acc
        edge_name = array.array("H", [0]) * acc

        cos_lat = math.cos(math.radians(lats[0])) if n_nodes else 1.0
        kx = 111320.0 * cos_lat
        ky = 111320.0
        hypot = math.hypot

        for nd, meta, nid, ow in parsed_ways:
            for u, v in zip(nd, nd[1:]):
                d = hypot((lats[v] - lats[u]) * ky, (lons[v] - lons[u]) * kx)
                if ow == -1:
                    pos = cursor[v]; cursor[v] = pos + 1
                    edge_to[pos] = u; edge_dist[pos] = d; edge_meta[pos] = meta; edge_name[pos] = nid
                elif ow == 1:
                    pos = cursor[u]; cursor[u] = pos + 1
                    edge_to[pos] = v; edge_dist[pos] = d; edge_meta[pos] = meta; edge_name[pos] = nid
                else:
                    pos = cursor[u]; cursor[u] = pos + 1
                    edge_to[pos] = v; edge_dist[pos] = d; edge_meta[pos] = meta; edge_name[pos] = nid
                    pos2 = cursor[v]; cursor[v] = pos2 + 1
                    edge_to[pos2] = u; edge_dist[pos2] = d; edge_meta[pos2] = meta; edge_name[pos2] = nid

        del parsed_ways, cursor
        self.head = head
        self.edge_to = edge_to
        self.edge_dist = edge_dist
        self.edge_meta = edge_meta
        self.edge_name = edge_name
        self.names = names

        grid: dict[int, list[int]] = {}
        for i in range(n_nodes):
            if head[i + 1] > head[i]:
                gk = _grid_key(int(lats[i] * 500), int(lons[i] * 500))
                grid.setdefault(gk, []).append(i)
        self._grid = grid

    def _pt(self, i: int) -> tuple[float, float]:
        return (round(float(self.lats[i]), 6), round(float(self.lons[i]), 6))

    def nearest(self, lat: float, lon: float) -> int | None:
        """Nearest drivable node (searches grid cells of ~200 m outward)."""
        ci, cj = int(lat * 500), int(lon * 500)
        lats, lons = self.lats, self.lons
        for r in range(0, 15):
            best, bd = None, 1e18
            for i in range(ci - r, ci + r + 1):
                for j in range(cj - r, cj + r + 1):
                    for n in self._grid.get(_grid_key(i, j), ()):
                        d = haversine((lat, lon), (lats[n], lons[n]))
                        if d < bd:
                            best, bd = n, d
            if best is not None:
                return best
        return None

    def astar(self, src: int, dst: int, hour: int, safe: bool, blocked: set, extra_narrow: set):
        """A*: explores toward the goal. Cost = seconds of driving (+ penalties for the safe route)."""
        peak = hour in PEAK_HOURS
        speeds = _SPEED_PEAK if peak else _SPEED_OFF
        lats, lons = self.lats, self.lons
        head, edge_to, edge_dist, edge_meta, edge_name = (
            self.head, self.edge_to, self.edge_dist, self.edge_meta, self.edge_name
        )
        glat, glon = lats[dst], lons[dst]
        cos_lat = math.cos(math.radians(glat))
        kx = 111320.0 * cos_lat
        ky = 111320.0
        vmax = 60 / 3.6
        hypot = math.hypot

        openq = [(hypot((lats[src] - glat) * ky, (lons[src] - glon) * kx) / vmax, 0.0, src)]
        g = {src: 0.0}
        prev: dict[int, tuple[int, int]] = {}
        seen = set()
        explored_edges: list[list[tuple[float, float]]] = []
        while openq:
            _, cost, u = heapq.heappop(openq)
            if u in seen:
                continue
            seen.add(u)
            if u in prev and len(explored_edges) < 1500:
                p_node = prev[u][0]
                explored_edges.append([self._pt(p_node), self._pt(u)])
            if u == dst:
                break
            for e in range(head[u], head[u + 1]):
                v = edge_to[e]
                pair = (u, v) if u < v else (v, u)
                if pair in blocked:
                    continue
                meta = edge_meta[e]
                cid = meta & 0x0F
                d = edge_dist[e]
                t = d / speeds[cid]
                nar = bool(meta & 0x10) or pair in extra_narrow
                if safe and nar:
                    t *= NARROW_PENALTY
                c = cost + t
                if c < g.get(v, 1e18):
                    g[v] = c
                    prev[v] = (u, e)
                    heapq.heappush(openq, (c + hypot((lats[v] - glat) * ky, (lons[v] - glon) * kx) / vmax, c, v))
        if dst not in seen:
            return None

        path, edge_ids, n = [dst], [], dst
        while n != src:
            p, eid = prev[n]
            edge_ids.append(eid)
            path.append(p)
            n = p
        path.reverse()
        edge_ids.reverse()

        length = 0.0
        drive_s = 0.0
        narrow_m = 0.0
        names: list[str] = []
        for eid in edge_ids:
            d = edge_dist[eid]
            meta = edge_meta[eid]
            cid = meta & 0x0F
            length += d
            drive_s += d / speeds[cid]
            u_idx = prev[edge_to[eid]][0] if edge_to[eid] in prev else -1
            pair = (u_idx, edge_to[eid]) if u_idx < edge_to[eid] else (edge_to[eid], u_idx)
            if (meta & 0x10) or pair in extra_narrow:
                narrow_m += d
            nm = self.names[edge_name[eid]]
            if nm and (not names or names[-1] != nm):
                names.append(nm)
        return {"coords": [self._pt(x) for x in path], "length_m": round(length), "time_s": round(drive_s),
                "narrow_m": round(narrow_m), "explored": len(seen), "explored_edges": explored_edges, "via": names[:6]}


_GRAPH: RoadGraph | None = None
_CITY_GRAPHS: dict[str, RoadGraph] = {}
_CITY_LOCK = threading.Lock()


def _load_json_or_gz(path: Path) -> dict:
    if path.suffix == ".gz":
        with gzip.open(path, "rb") as f:
            return json.loads(f.read())
    return json.loads(path.read_text(encoding="utf-8"))


def graph() -> RoadGraph | None:
    global _GRAPH
    if _GRAPH is None:
        if not ROADS_FILE.exists():
            try:
                fetch_roads()
            except Exception:
                return None
        _GRAPH = RoadGraph(_load_json_or_gz(ROADS_FILE))
    return _GRAPH


def enabled_cities() -> set[str]:
    """ROAD_CITIES=chennai keeps memory under 0.5 GB (Railway free): Chennai peaks ~360 MB while
    loading, Bengaluru ~470 MB. Default: both."""
    import os
    return {c.strip() for c in os.getenv("ROAD_CITIES", "chennai,bengaluru").lower().split(",") if c.strip()}


def warm_up(city: str) -> None:
    """Load the default city's roads at start-up, so the first ambulance route isn't 5 s late."""
    if city in enabled_cities() and CITY_FILES.get(city) and CITY_FILES[city].exists():
        lat, lon = lexicon.CITY_CENTRES[city]
        graph_for(lat, lon)


def graph_for(lat: float, lon: float) -> RoadGraph | None:
    """Lazily load one city graph on first route request; keep test monkeypatching working."""
    if ROADS_FILE != ROOT / "data" / "roads.json":
        return graph()
    city = lexicon.city_of(lat, lon)
    if city not in enabled_cities():          # e.g. Railway free (0.5 GB): Bengaluru falls back to OSRM
        return graph()
    if city in _CITY_GRAPHS:
        return _CITY_GRAPHS[city]
    city_file = CITY_FILES.get(city)
    if city_file and city_file.exists():
        with _CITY_LOCK:
            if city not in _CITY_GRAPHS:
                _CITY_GRAPHS[city] = RoadGraph(_load_json_or_gz(city_file))
            return _CITY_GRAPHS[city]
    return graph()


def load_feedback() -> list[dict]:
    try:
        return json.loads(FEEDBACK_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def add_feedback(lat: float, lon: float, kind: str) -> dict:
    fb = load_feedback()
    item = {"lat": lat, "lon": lon, "kind": kind, "at": time.strftime("%Y-%m-%d %H:%M")}
    fb.append(item)
    FEEDBACK_FILE.write_text(json.dumps(fb, indent=1), encoding="utf-8")
    return item


def _feedback_edges(gr: RoadGraph, fb: list[dict], radius=30.0):
    blocked, narrow = set(), set()
    if not fb:
        return blocked, narrow
    lats, lons, head, edge_to = gr.lats, gr.lons, gr.head, gr.edge_to
    for f in fb:
        p = (f["lat"], f["lon"])
        ci, cj = int(p[0] * 500), int(p[1] * 500)
        for i in range(ci - 2, ci + 3):
            for j in range(cj - 2, cj + 3):
                for u in gr._grid.get(_grid_key(i, j), ()):
                    if haversine(p, (lats[u], lons[u])) > 400:
                        continue
                    for e in range(head[u], head[u + 1]):
                        v = edge_to[e]
                        mid = ((lats[u] + lats[v]) / 2, (lons[u] + lons[v]) / 2)
                        if min(haversine(p, (lats[u], lons[u])), haversine(p, (lats[v], lons[v])), haversine(p, mid)) <= radius:
                            (blocked if f["kind"] == "blocked" else narrow).add((u, v) if u < v else (v, u))
    return blocked, narrow


def plan(frm, to, hour: int | None = None) -> dict:
    gr = graph_for(*to)
    if gr is None:
        return {"ok": False, "reason": "road data not available (no internet on first run?)"}
    hour = time.localtime().tm_hour if hour is None else hour
    s, d = gr.nearest(*frm), gr.nearest(*to)
    if s is None or d is None:
        return {"ok": False, "reason": "point is outside the mapped road area"}
    blocked, extra_narrow = _feedback_edges(gr, load_feedback())
    fast = gr.astar(s, d, hour, safe=False, blocked=blocked, extra_narrow=extra_narrow)
    safe = gr.astar(s, d, hour, safe=True, blocked=blocked, extra_narrow=extra_narrow)
    if fast is None:
        return {"ok": False, "reason": "no drivable route (roads blocked?)"}
    within = safe and safe["time_s"] <= MAX_DETOUR * fast["time_s"] and safe["length_m"] <= MAX_DETOUR * fast["length_m"]
    if safe and within and safe["narrow_m"] < fast["narrow_m"]:
        extra = round(100 * (safe["time_s"] / max(fast["time_s"], 1) - 1))
        chosen, why = "safe", (f"avoids {fast['narrow_m'] - safe['narrow_m']} m of narrow road "
                               + (f"for +{extra}% time" if extra > 0 else "at no extra time"))
    elif safe and not within and safe["narrow_m"] < fast["narrow_m"]:
        chosen, why = "fastest", (f"safe route would be over {round((MAX_DETOUR - 1) * 100)}% longer; "
                                  f"warn driver: {fast['narrow_m']} m narrow")
    else:
        chosen, why = "fastest", "fastest route has no extra narrow road"
    return {"ok": True, "hour": hour, "peak": hour in PEAK_HOURS, "fastest": fast, "safe": safe,
            "chosen": chosen, "reason": why, "blocked_reports": len(blocked),
            "traffic_note": ("SIMULATED traffic: peak-hour slowdown on main roads" if hour in PEAK_HOURS
                             else "SIMULATED traffic: off-peak speeds"),
            "data": f"{gr.source}, {gr.fetched[:10]}"}
