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

import heapq
import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROADS_FILE = ROOT / "data" / "roads.json"
EXTRA_ROADS_FILE = ROOT / "data" / "roads_extra.json"
FEEDBACK_FILE = ROOT / "data" / "road_feedback.json"
BBOX = (12.935, 80.125, 12.990, 80.170)          # south, west, north, east (Pallavaram-Chromepet)

SPEED_KMH = {"motorway": 60, "trunk": 45, "primary": 40, "secondary": 35, "tertiary": 30,
             "unclassified": 25, "road": 20, "residential": 20, "living_street": 10,
             "service": 12, "track": 8}
NOT_FOR_VEHICLES = {"footway", "path", "steps", "cycleway", "pedestrian", "bridleway", "corridor"}
NARROW_CLASSES = {"living_street", "service", "track"}
NARROW_NAME_WORDS = ("lane", "sandhu", "gully", "galli", "sandu", "சந்து")
NARROW_PENALTY = 4.0
MAX_DETOUR = 1.25
PEAK_HOURS = set(range(8, 11)) | set(range(17, 21))
PEAK_FACTOR = {"trunk": 0.45, "primary": 0.45, "secondary": 0.5, "tertiary": 0.65}   # speed multiplier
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


class RoadGraph:
    def __init__(self, data: dict):
        self.coords: dict[str, tuple[float, float]] = {k: tuple(v) for k, v in data["nodes"].items()}
        self.adj: dict[str, list[tuple[str, float, str, bool, str]]] = {}   # to, length m, class, narrow, name
        self.source, self.fetched = data.get("source", ""), data.get("fetched", "")
        for w in data["ways"]:
            cls = w.get("h", "")
            base = cls.replace("_link", "")
            if cls in NOT_FOR_VEHICLES or base not in SPEED_KMH:
                continue
            if w.get("a") in ("no",):
                continue
            narrow = is_narrow(w) or w.get("a") in ("private", "destination")
            oneway = str(w.get("o", "")).lower()
            nd = [str(n) for n in w["nd"] if str(n) in self.coords]
            for u, v in zip(nd, nd[1:]):
                d = haversine(self.coords[u], self.coords[v])
                fwd = (v, d, base, narrow, w.get("n", ""))
                back = (u, d, base, narrow, w.get("n", ""))
                if oneway == "-1":                                  # one-way against drawing direction
                    self.adj.setdefault(v, []).append(back)
                elif oneway in ("yes", "1", "true"):
                    self.adj.setdefault(u, []).append(fwd)
                else:
                    self.adj.setdefault(u, []).append(fwd)
                    self.adj.setdefault(v, []).append(back)
        self.drivable = [n for n in self.adj]
        self._grid: dict[tuple[int, int], list[str]] = {}
        for n in self.drivable:
            lat, lon = self.coords[n]
            self._grid.setdefault((int(lat * 500), int(lon * 500)), []).append(n)

    def nearest(self, lat: float, lon: float) -> str | None:
        """Nearest drivable node (searches grid cells of ~200 m outward)."""
        ci, cj = int(lat * 500), int(lon * 500)
        for r in range(0, 15):
            best, bd = None, 1e18
            for i in range(ci - r, ci + r + 1):
                for j in range(cj - r, cj + r + 1):
                    for n in self._grid.get((i, j), ()):
                        d = haversine((lat, lon), self.coords[n])
                        if d < bd:
                            best, bd = n, d
            if best is not None:
                return best
        return None

    def astar(self, src: str, dst: str, hour: int, safe: bool, blocked: set, extra_narrow: set):
        """A*: explores toward the goal. Cost = seconds of driving (+ penalties for the safe route)."""
        peak = hour in PEAK_HOURS
        goal = self.coords[dst]
        vmax = 60 / 3.6
        openq = [(haversine(self.coords[src], goal) / vmax, 0.0, src)]
        g = {src: 0.0}
        prev: dict[str, tuple[str, tuple]] = {}
        seen = set()
        explored_edges: list[list[tuple[float, float]]] = []
        while openq:
            _, cost, u = heapq.heappop(openq)
            if u in seen:
                continue
            seen.add(u)
            if u in prev and len(explored_edges) < 1500:
                p_node = prev[u][0]
                explored_edges.append([self.coords[p_node], self.coords[u]])
            if u == dst:
                break
            for v, d, cls, narrow, name in self.adj.get(u, ()):
                edge = (u, v) if u < v else (v, u)
                if edge in blocked:
                    continue
                kmh = SPEED_KMH[cls] * (PEAK_FACTOR.get(cls, 0.85) if peak else 1.0)
                t = d / (kmh / 3.6)
                nar = narrow or edge in extra_narrow
                if safe and nar:
                    t *= NARROW_PENALTY
                c = cost + t
                if c < g.get(v, 1e18):
                    g[v] = c
                    prev[v] = (u, (d, cls, nar, name, kmh))
                    heapq.heappush(openq, (c + haversine(self.coords[v], goal) / vmax, c, v))
        if dst not in seen:
            return None
        path, edges, n = [dst], [], dst
        while n != src:
            p, info = prev[n]
            edges.append(info)
            path.append(p)
            n = p
        path.reverse()
        edges.reverse()
        length = sum(e[0] for e in edges)
        drive_s = sum(e[0] / (e[4] / 3.6) for e in edges)          # real time, without the safety penalty
        narrow_m = sum(e[0] for e in edges if e[2])
        names = []
        for e in edges:
            if e[3] and (not names or names[-1] != e[3]):
                names.append(e[3])
        return {"coords": [self.coords[x] for x in path], "length_m": round(length), "time_s": round(drive_s),
                "narrow_m": round(narrow_m), "explored": len(seen), "explored_edges": explored_edges, "via": names[:6]}


_GRAPH: RoadGraph | None = None


def graph() -> RoadGraph | None:
    global _GRAPH
    if _GRAPH is None:
        if not ROADS_FILE.exists():
            try:
                fetch_roads()
            except Exception:
                return None
        data = json.loads(ROADS_FILE.read_text(encoding="utf-8"))
        if ROADS_FILE.parent == ROOT / "data" and EXTRA_ROADS_FILE.exists():
            extra = json.loads(EXTRA_ROADS_FILE.read_text(encoding="utf-8"))
            data["nodes"].update(extra.get("nodes", {}))
            data["ways"].extend(extra.get("ways", []))
        _GRAPH = RoadGraph(data)
    return _GRAPH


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
    for f in fb:
        p = (f["lat"], f["lon"])
        for u, nbrs in gr.adj.items():
            if haversine(p, gr.coords[u]) > 400:
                continue
            for v, *_ in nbrs:
                mid = ((gr.coords[u][0] + gr.coords[v][0]) / 2, (gr.coords[u][1] + gr.coords[v][1]) / 2)
                if min(haversine(p, gr.coords[u]), haversine(p, gr.coords[v]), haversine(p, mid)) <= radius:
                    (blocked if f["kind"] == "blocked" else narrow).add((u, v) if u < v else (v, u))
    return blocked, narrow


def plan(frm, to, hour: int | None = None) -> dict:
    gr = graph()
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
