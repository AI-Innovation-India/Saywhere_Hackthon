"""Rural / outside-the-town locator.

Callers on a highway don't know an address, but they can usually say some of:
  * the road          "NH 32", "GST road", "bypass", "ECR"
  * a kilometre stone "Chengalpattu 23 km" (Indian stones show the NEXT town + distance)
  * a village / town  "Kalavai village", "near Padalam"
  * a toll plaza      "Paranur toll"
Each clue alone is weak; together they pin a spot. We turn every clue into candidate
points, score each point by how well ALL clues agree, and read the best one back.

Data (OpenStreetMap, fetched once into data/rural.json):
  highways  : ways with a ref (NH/SH) or trunk/primary class, with node ids so we can walk along them
  places    : city / town / village / hamlet / suburb / locality nodes (with Tamil names when tagged)
  tolls     : barrier=toll_booth
  milestones: highway=milestone (rare, but exact when present)
"""
from __future__ import annotations

import heapq
import os
import json
import math
import re
import threading
from pathlib import Path

from rapidfuzz import fuzz, process

from .translit import ta_to_latin

ROOT = Path(__file__).resolve().parent.parent
RURAL_FILE = ROOT / "data" / "rural.json"
BBOX = (12.20, 79.30, 13.60, 80.40)        # Chennai + Chengalpattu, Kanchipuram, Tiruvallur, north Villupuram

MIRRORS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
           "https://overpass.kumi.systems/api/interpreter"]
QUERY = ('[out:json][timeout:180];('
         'way["highway"~"^(motorway|trunk|primary)(_link)?$"](%(b)s);'
         'way["highway"="secondary"]["ref"](%(b)s);'
         ');out body geom qt;'
         '(node["place"~"^(city|town|village|hamlet|suburb|neighbourhood|locality|quarter)$"](%(b)s);'
         'node["barrier"="toll_booth"](%(b)s);way["barrier"="toll_booth"](%(b)s);'
         'node["highway"="milestone"](%(b)s);node["amenity"="fuel"](%(b)s);'
         'node["railway"="level_crossing"](%(b)s););out center tags qt;')

# what callers say -> what OSM calls the road (refs change; callers use old names for years)
ROAD_ALIASES = {
    "gst": ["grand southern trunk", "gst road", "g.s.t"],
    "ecr": ["east coast road", "ecr"],
    "omr": ["old mahabalipuram road", "rajiv gandhi salai", "omr", "it expressway"],
    "bypass": ["bypass", "by-pass", "by pass"],
    "outer ring": ["outer ring road", "orr"],
    "gnt": ["grand northern trunk", "gnt road"],
    "poonamallee": ["poonamallee high road", "bangalore highway", "bengaluru highway"],
}
PLACE_RADIUS = {"city": 3000, "town": 2000, "suburb": 1500, "village": 1200, "neighbourhood": 800,
                "quarter": 800, "locality": 700, "hamlet": 600}


def haversine(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(min(1.0, h)))


# ------------------------------------------------------------------ data
def fetch(dest: Path = RURAL_FILE, bbox=BBOX) -> Path:
    import urllib.parse
    import urllib.request
    q = QUERY % {"b": ",".join(map(str, bbox))}
    last = None
    for url in MIRRORS:
        try:
            req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": q}).encode(),
                                         headers={"User-Agent": "SayWhere-hackathon/1.0"})
            raw = json.loads(urllib.request.urlopen(req, timeout=240).read())
            break
        except Exception as e:
            last = e
    else:
        raise RuntimeError(f"all Overpass mirrors failed: {last}")
    dest.write_text(json.dumps(compact(raw), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return dest


def compact(raw: dict) -> dict:
    """Overpass JSON -> small file: roads keep node ids (to walk along) + rounded coordinates."""
    nodes, roads, places, tolls, stones, fuel, rail = {}, [], [], [], [], [], []
    for e in raw["elements"]:
        t = e.get("tags") or {}
        if e["type"] == "way" and "geometry" in e and t.get("highway"):
            for nid, g in zip(e["nodes"], e["geometry"]):
                nodes[str(nid)] = [round(g["lat"], 5), round(g["lon"], 5)]
            roads.append({"ref": t.get("ref", ""), "old": t.get("old_ref", ""), "name": t.get("name", ""),
                          "h": t["highway"], "nd": [str(n) for n in e["nodes"]],
                          **({"br": t.get("bridge:name") or t.get("name") or "bridge"} if t.get("bridge") == "yes" else {})})
        elif t.get("place"):
            places.append({"n": t.get("name", ""), "en": t.get("name:en", ""), "ta": t.get("name:ta", ""),
                           "alt": t.get("alt_name", ""), "k": t["place"], "lat": e["lat"], "lon": e["lon"]})
        elif t.get("barrier") == "toll_booth":
            lat, lon = e.get("lat") or e["center"]["lat"], e.get("lon") or e["center"]["lon"]
            tolls.append({"n": t.get("name", "") or "toll plaza", "lat": lat, "lon": lon})
        elif t.get("amenity") == "fuel":
            fuel.append({"n": t.get("name") or t.get("brand") or "petrol bunk", "lat": e["lat"], "lon": e["lon"]})
        elif t.get("railway") == "level_crossing":
            rail.append({"n": "railway gate", "lat": e["lat"], "lon": e["lon"]})
        elif t.get("highway") == "milestone":
            stones.append({"d": t.get("distance", ""), "dest": t.get("destination", "") or t.get("name", ""),
                           "lat": e["lat"], "lon": e["lon"]})
    return {"nodes": nodes, "roads": roads, "places": [p for p in places if p["n"]], "tolls": tolls,
            "stones": stones, "fuel": fuel, "rail": rail, "bbox": BBOX}


class Rural:
    def __init__(self, data: dict):
        self.nodes = {k: tuple(v) for k, v in data["nodes"].items()}
        self.roads = data["roads"]
        self.places = data["places"]
        self.tolls = data["tolls"]
        self.stones = data.get("stones", [])
        # things a stranger passes on an empty highway: they are ON the road, so they pin well
        self.features = {"fuel": data.get("fuel", []), "rail": data.get("rail", []), "bridge": []}
        for w in self.roads:
            if w.get("br") and w["nd"]:
                mid = self.nodes.get(w["nd"][len(w["nd"]) // 2])
                if mid:
                    self.features["bridge"].append({"n": w["br"] if w["br"] != w.get("name") else "bridge",
                                                    "lat": mid[0], "lon": mid[1]})
        self._ref_nodes = {}       # road ref -> its node chains (to find "the Chennai-Trichy highway")
        for w in self.roads:
            for r in (w["ref"] or "").split(";"):
                r = r.strip().upper()
                if r:
                    self._ref_nodes.setdefault(r, []).append(w["nd"])
        # names for fuzzy matching (English, Tamil, alt), each pointing back to its place
        self.place_keys, self.place_idx = [], []
        for i, p in enumerate(self.places):
            ta = p.get("ta", "")
            # the Tamil name also as Tanglish, spelt exactly as app/translit.py spells a caller's Tamil speech
            for nm in {p["n"], p.get("en", ""), ta, ta_to_latin(ta) if ta else "", *p.get("alt", "").split(";")}:
                nm = _clean(nm)
                if len(nm) >= 3:
                    self.place_keys.append(nm)
                    self.place_idx.append(i)
        self.toll_keys = [_clean(t["n"]) for t in self.tolls]

    # ---------- the road the caller named
    def road_nodes(self, road: str) -> list[list[str]]:
        """Ways matching 'NH 32' / 'SH 49' / an alias; returns their node-id chains."""
        road = road.lower()
        refs = set()
        m = re.match(r"(nh|sh)\s*-?\s*(\d+[a-z]?)", road)
        if m:
            refs = {f"{m.group(1)} {m.group(2)}", f"{m.group(1)}{m.group(2)}", f"{m.group(1)}-{m.group(2)}"}
        aliases = ROAD_ALIASES.get(road, [road] if not m else [])
        out, alias_refs = [], set()
        for w in self.roads:
            ref = {r.strip().lower() for r in (w["ref"] + ";" + w["old"]).split(";") if r.strip()}
            name = w["name"].lower()
            if (refs and ref & refs) or (aliases and any(a in name for a in aliases)):
                out.append(w["nd"])
                if not refs and aliases and any(a in name for a in aliases):
                    alias_refs |= ref
        if alias_refs:                     # "GST road" is only NAMED near Chennai: take its whole numbered highway
            main = {r for r in alias_refs if r.startswith(("nh", "sh"))}
            for w in self.roads:
                ref = {r.strip().lower() for r in (w["ref"] + ";" + w["old"]).split(";") if r.strip()}
                if ref & main and w["nd"] not in out:
                    out.append(w["nd"])
        return out

    def road_between(self, a, b, max_gap=3000) -> tuple[str | None, list]:
        """The numbered road that passes close to both towns."""
        best = None
        for ref, ways in self._ref_nodes.items():
            _, ga = self.project(ways, a)
            if ga > max_gap:
                continue
            _, gb = self.project(ways, b)         # destination may be far away (Trichy): the road that heads there
            if best is None or ga + gb < best[0]:
                best = (ga + gb, ref, ways)
        return (best[1], best[2]) if best else (None, [])

    def features_near(self, kinds, pt, radius) -> list[dict]:
        out = []
        for k in kinds:
            for f in self.features.get(k, []):
                d = haversine(pt, (f["lat"], f["lon"]))
                if d <= radius:
                    out.append({**f, "kind": k, "d": d})
        return sorted(out, key=lambda f: f["d"])

    STITCH_M = 1200     # join road pieces whose ends are this close (Palar bridge on NH32 is a 912 m gap)

    def _graph(self, ways):
        adj = {}
        for nd in ways:
            for a, b in zip(nd, nd[1:]):
                if a in self.nodes and b in self.nodes:
                    d = haversine(self.nodes[a], self.nodes[b])
                    adj.setdefault(a, []).append((b, d))
                    adj.setdefault(b, []).append((a, d))
        self._stitch(adj)
        return adj

    def _stitch(self, adj):
        """Real OSM highways come in broken pieces: a bridge, toll or bypass stretch often lacks
        the 'NH32' label, so the named road has gaps. Join each loose end to the nearest node of a
        different piece within STITCH_M, so we can walk the whole highway."""
        parent = {n: n for n in adj}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        for n, nb in adj.items():
            for m, _ in nb:
                ra, rb = find(n), find(m)
                if ra != rb:
                    parent[ra] = rb
        cell = 0.007
        grid: dict = {}
        for n in adj:
            la, lo = self.nodes[n]
            grid.setdefault((int(la / cell), int(lo / cell)), []).append(n)
        for n in [x for x, nb in adj.items() if len(nb) <= 1]:          # loose ends only
            la, lo = self.nodes[n]
            gi, gj = int(la / cell), int(lo / cell)
            best = None
            for di in (-2, -1, 0, 1, 2):          # 5x5 cells of ~0.77 km covers STITCH_M
                for dj in (-2, -1, 0, 1, 2):
                    for m in grid.get((gi + di, gj + dj), ()):
                        if m == n:
                            continue
                        d = haversine(self.nodes[n], self.nodes[m])
                        if d > self.STITCH_M or (best is not None and d >= best[0]):
                            continue
                        # join if it's a different piece, OR the same piece reached only by a long
                        # detour (a broken carriageway of a divided highway that joins kilometres away)
                        if find(m) != find(n) or not self._near_by_road(adj, n, m, 3 * d + 500):
                            best = (d, m)
            if best:
                d, m = best
                adj[n].append((m, d))
                adj[m].append((n, d))
                parent[find(n)] = find(m)

    @staticmethod
    def _near_by_road(adj, a, b, limit) -> bool:
        """Is b reachable from a within `limit` metres along the graph?"""
        seen, pq = {a: 0.0}, [(0.0, a)]
        while pq:
            d, n = heapq.heappop(pq)
            if n == b:
                return True
            if d > seen.get(n, 1e18):
                continue
            for m, w in adj.get(n, ()):
                nd = d + w
                if nd <= limit and nd < seen.get(m, 1e18):
                    seen[m] = nd
                    heapq.heappush(pq, (nd, m))
        return False

    def project(self, ways, pt) -> tuple[str | None, float]:
        """Nearest node of the road to a point, and how far it is."""
        best, bd = None, 1e18
        for nd in ways:
            for n in nd:
                c = self.nodes.get(n)
                if c:
                    d = haversine(c, pt)
                    if d < bd:
                        best, bd = n, d
        return best, bd

    def along(self, ways, start: str, dist_m: float) -> list[tuple[float, float]]:
        """All points exactly dist_m along the road from start (both directions, every branch)."""
        adj = self._graph(ways)
        seen, pq, hits = {start: 0.0}, [(0.0, start)], []
        while pq:
            d, n = heapq.heappop(pq)
            if d > seen.get(n, 1e18):
                continue
            for m, w in adj.get(n, ()):
                nd = d + w
                if d < dist_m <= nd:                      # the target distance falls on this segment
                    f = (dist_m - d) / w if w else 0
                    a, b = self.nodes[n], self.nodes[m]
                    hits.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
                elif nd < seen.get(m, 1e18) and nd <= dist_m:
                    seen[m] = nd
                    heapq.heappush(pq, (nd, m))
        # merge points within 1.5 km (dual carriageways give two hits for one spot)
        merged = []
        for h in hits:
            if all(haversine(h, x) > 1500 for x in merged):
                merged.append(h)
        return merged

    # ---------- names
    def match_places(self, phrase: str, limit: int = 6, cutoff: int = 86) -> list[dict]:
        phrase = _clean(phrase)
        if len(phrase) < 3 or not self.place_keys:
            return []
        res = process.extract(phrase, self.place_keys, scorer=fuzz.ratio, limit=limit * 3, score_cutoff=cutoff)
        seen, out = set(), []
        for key, score, j in res:
            i = self.place_idx[j]
            if i not in seen:
                seen.add(i)
                p = self.places[i]
                out.append({**p, "score": score})
        return out[:limit]

    def match_name(self, phrase: str, limit: int = 1, cutoff: int = 84) -> list[dict]:
        """Try the whole phrase, then each word ("chengalpattu half" -> "chengalpattu")."""
        if not phrase:
            return []
        for cand in [phrase] + phrase.split():
            r = self.match_places(cand, limit=limit, cutoff=cutoff)
            if r:
                return r
        return []

    def match_toll(self, phrase: str) -> list[dict]:
        phrase = _clean(phrase)
        if not phrase or not self.tolls:
            return []
        res = process.extract(phrase, self.toll_keys, scorer=fuzz.partial_ratio, limit=4, score_cutoff=85)
        return [self.tolls[j] for _, _, j in res]


def _clean(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"\b(village|gramam|grama|oor|ooru|gaon|town|nagar|toll plaza|toll gate|toll|plaza|junction|kootu ?road|"
               r"bus stop|stop)\b", " ", s)
    return re.sub(r"[^\w\s]", " ", s).strip() and re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s)).strip()


# ------------------------------------------------------------------ clue parsing
_ROAD = re.compile(r"\b(nh|sh)\s?-?\s?(\d{1,3}[a-z]?)\b", re.I)
_KM_TOWN_FIRST = re.compile(r"([a-z஀-௿][\w஀-௿]+(?:\s[a-z][\w]+)?)\s*(?:ku|kku|க்கு|ki|ko)?\s*(\d{1,3})\s?(?:km|kms|kilometre|kilometer|கி\.?மீ)", re.I)
_KM_NUM_FIRST = re.compile(r"(\d{1,3})\s?(?:km|kms|kilometre|kilometer|கி\.?மீ)\s*(?:to|for|from|before|till|until|ku|kku)?\s*([a-z஀-௿][\w஀-௿]+)?", re.I)
_PLACE = re.compile(r"\b([a-z][a-z]+(?:\s[a-z]+)?)\s+(?:village|gramam|grama|oor|ooru|gaon|town|toll|toll plaza|toll gate|junction|kootu road|bus stop|stop)\b", re.I)
_NEAR = re.compile(r"\b(?:near|at|in|pakkathula|pakkam|kitta|ke paas|paas|close to|next to)\s+([a-z][a-z]+(?:\s[a-z]+)?)", re.I)
_TOLL = re.compile(r"\b([a-z][a-z]+)\s+(?:toll|toll plaza|toll gate)\b", re.I)
STOP = {"the", "a", "near", "road", "highway", "km", "stone", "kal", "kallu", "village", "toll", "on", "in", "at", "and",
        "i", "am", "we", "are", "there", "is", "accident", "bus", "stop", "my", "car", "bike", "after", "before",
        "crossed", "passed", "just", "nh", "sh", "national", "state", "side", "towards", "going", "to", "from",
        "pakkathula", "irukom", "irukken", "kitta", "la", "le", "help", "please", "ambulance", "fell", "down",
        "crossing", "after", "some", "need", "one", "oru", "man", "lady", "person", "sms", "fastag", "upi", "paid",
        "says", "message", "deducted", "rs", "rupees"}
# far-away destinations: only used for "which way was the caller going" (approximate centres)
FAR_TOWNS = {"trichy": (10.80, 78.69), "tiruchirappalli": (10.80, 78.69), "madurai": (9.93, 78.12),
             "bangalore": (12.97, 77.59), "bengaluru": (12.97, 77.59), "pondicherry": (11.93, 79.83),
             "puducherry": (11.93, 79.83), "pondy": (11.93, 79.83), "villupuram": (11.94, 79.49),
             "vellore": (12.92, 79.13), "tirupati": (13.63, 79.42), "nellore": (14.44, 79.99),
             "salem": (11.66, 78.15), "coimbatore": (11.02, 76.96), "tiruvannamalai": (12.23, 79.07),
             "hyderabad": (17.39, 78.49), "cuddalore": (11.75, 79.75), "chennai": (13.08, 80.27),
             "kumbakonam": (10.96, 79.38), "thanjavur": (10.79, 79.14), "krishnagiri": (12.52, 78.21)}


SPEED_KMH = {"walk": 4, "cycle": 12, "auto": 30, "bike": 45, "car": 60, "bus": 45, "lorry": 40}
_VEHICLE = {"walk": r"walk|nadandhu|nadanthu|paidal|by foot", "cycle": r"cycle|bicycle|saikil",
            "auto": r"\bauto\b", "bike": r"bike|scooty|scooter|two ?wheeler|vandi", "car": r"\bcar\b|taxi|cab",
            "bus": r"\bbus\b(?! ?stop| ?stand)", "lorry": r"lorry|truck"}
_MIN = re.compile(r"(\d{1,3})\s?(?:min|mins|minute|minutes|nimisham|nimidam|minat)", re.I)
_HOUR = re.compile(r"(\d|one|two|an|a)\s?(?:hour|hours|hr|hrs|mani neram|ghanta)", re.I)
_HALF = re.compile(r"half an hour|half hour|arai mani|aadha ghanta|30 ?min", re.I)
_ORIGIN = [re.compile(r"(?:from|left|leaving|started from|started at|start from|after crossing|crossed|passed|came from)\s+([a-z]+(?:\s[a-z]+)?)", re.I),
           re.compile(r"([a-z]+)\s?(?:la irundhu|lerndhu|lerunthu|la irunthu|la irunthu|lerundhu|se aa|se nikle|se chale)", re.I),
           # Tamil-script speech after app/translit.py: "sengalpattu vittu", "sengalpattu thandi"
           re.compile(r"([a-z]{4,})\s+(?:vittu|vitu|thandi|thaandi|thandi vanthu|cross panni)\b", re.I)]
_DEST = [re.compile(r"(?:towards|toward|going to|heading to|on the way to|way to)\s+([a-z]+)", re.I),
         re.compile(r"([a-z]+)\s?(?:ku poren|ku porom|ku poitu|ku pogudhu|side poren|ki taraf|ja raha|ja rahe|ja rahi)", re.I),
         re.compile(r"([a-z]{4,})\s+(?:poguthu|pogudhu|poren|porom|pogirom|pogirathu|pogum|ku pogum)\b", re.I)]
_FEATURE = {"fuel": r"petrol|bunk|fuel|diesel|pump", "bridge": r"bridge|palam|\bpul\b|river|aaru|\bnadi\b",
            "rail": r"railway|rail gate|level crossing|train track|\bgate\b"}
# "I don't know" is never a town name
DONT_KNOW = {"theriyala", "theriyadhu", "theriyathu", "teriyala", "theriyale", "therila", "pata", "malum",
             "nahi", "nothing", "none", "unknown", "dunno", "dont", "know", "illa", "illai", "sure"}
STOP |= DONT_KNOW
_TRIP_STOP = STOP | {"a", "an", "the", "here", "this", "that", "home", "hospital", "minutes", "min", "hour",
                     "bike", "car", "bus", "me", "us", "him", "her"}


_CLOCK = re.compile(r"\b(\d{1,2})[:.](\d{2})\s*(am|pm)?\b", re.I)
_HECTO = re.compile(r"\b(\d{1,3})\s?/\s?(\d)\b")
_STONE_WORD = re.compile(r"\b(?:kal|kallu|stone|milestone|mile stone|board|kal la|kallula)\b", re.I)
_TOWN_NUM = re.compile(r"\b([a-z]{4,})\s+(\d{1,3})(?!\s?(?:min|nimi|minute|hour|mani|/|\d))", re.I)


def _minutes_since(h: int, m: int, ampm: str | None, now=None) -> int | None:
    """'14:12' or '2.12 pm' on a FASTag / UPI SMS -> minutes ago (India time)."""
    import datetime as dt
    try:
        from zoneinfo import ZoneInfo
        now = now or dt.datetime.now(ZoneInfo("Asia/Kolkata"))
    except Exception:
        now = now or dt.datetime.now()
    if ampm:
        h = h % 12 + (12 if ampm.lower() == "pm" else 0)
    if h > 23 or m > 59:
        return None
    then = now.replace(hour=h, minute=m, second=0, microsecond=0)
    mins = (now - then).total_seconds() / 60
    if mins < 0:
        mins += 24 * 60
    return int(mins) if mins <= 240 else None


def parse_trip(t: str, now=None) -> dict:
    t = t.lower()
    out = {"origin": None, "dest": None, "minutes": None, "vehicle": None, "features": []}
    for rx in _ORIGIN:
        for m in rx.finditer(t):
            w = [x for x in m.group(1).split() if x not in _TRIP_STOP]
            if w:
                out["origin"] = " ".join(w)
                break
        if out["origin"]:
            break
    for rx in _DEST:
        for m in rx.finditer(t):
            w = [x for x in m.group(1).split() if x not in _TRIP_STOP]
            if w:
                out["dest"] = " ".join(w)
                break
        if out["dest"]:
            break
    if _HALF.search(t):
        out["minutes"] = 30
    elif m := _MIN.search(t):
        out["minutes"] = int(m.group(1))
    elif m := _HOUR.search(t):
        n = m.group(1)
        out["minutes"] = 60 * ({"one": 1, "two": 2, "an": 1, "a": 1}.get(n) or int(n))
    elif m := _CLOCK.search(t):                   # time on the last FASTag / UPI / toll SMS
        out["minutes"] = _minutes_since(int(m.group(1)), int(m.group(2)), m.group(3), now)
        out["from_sms_time"] = out["minutes"] is not None
    for v, rx in _VEHICLE.items():
        if re.search(rx, t):
            out["vehicle"] = v
            break
    out["features"] = [k for k, rx in _FEATURE.items() if re.search(rx, t)]
    return out


def parse(text: str) -> dict:
    """Pull road / km stone / place / toll clues out of free speech."""
    t = " " + text.lower() + " "
    out = {"roads": [], "km": None, "km_town": None, "places": [], "tolls": []}
    for m in _ROAD.finditer(t):
        out["roads"].append(f"{m.group(1).upper()} {m.group(2).upper()}")
    for alias, words in ROAD_ALIASES.items():
        if any(re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", t) for w in words):
            out["roads"].append(alias)
    # "Chengalpattu 23 km" / "23 km to Chengalpattu" (skip "NH 32" numbers)
    road_nums = {m.group(2) for m in _ROAD.finditer(t)}
    hecto = _HECTO.search(t)                       # NHAI hectometre stone "23/4" = 23.4 km
    if hecto:
        out["km"] = int(hecto.group(1)) + int(hecto.group(2)) / 10
        before = [w for w in re.findall(r"[a-z\u0B80-\u0BFF]+", t[:hecto.start()]) if w not in STOP]
        out["km_town"] = before[-1] if before else None
    for m in ([] if hecto else _KM_NUM_FIRST.finditer(t)):
        if m.group(1) in road_nums:
            continue
        out["km"] = int(m.group(1))
        if hecto and hecto.group(1) == m.group(1):
            out["km"] = int(m.group(1)) + int(hecto.group(2)) / 10
        if m.group(2) and m.group(2) not in STOP:
            out["km_town"] = m.group(2)
    if out["km"] is not None and not out["km_town"]:
        for m in _KM_TOWN_FIRST.finditer(t):
            words = [w for w in m.group(1).split() if w not in STOP]
            if words and int(m.group(2)) == int(out["km"]):
                out["km_town"] = " ".join(words)
    if out["km"] is None and not hecto and _STONE_WORD.search(t):      # "kal irukku, madurantakam 12"
        for m in _TOWN_NUM.finditer(t):
            if m.group(1) not in STOP and m.group(2) not in road_nums:
                out["km"], out["km_town"] = int(m.group(2)), m.group(1)
                break
    for m in _TOLL.finditer(t):
        if m.group(1) not in STOP:
            out["tolls"].append(m.group(1))
    for rx in (_PLACE, _NEAR):
        for m in rx.finditer(t):
            words = [w for w in m.group(1).split() if w not in STOP]
            if words:
                out["places"].append(" ".join(words))
    out["roads"] = list(dict.fromkeys(out["roads"]))
    out.update(parse_trip(text))
    trip_names = {out["origin"], out["dest"], out["km_town"]}
    out["places"] = list(dict.fromkeys(p for p in out["places"] if p not in out["tolls"] and p not in trip_names))
    return out


# ------------------------------------------------------------------ locating
def locate(text: str, R: "Rural") -> dict:
    """Return {"status": ok|ambiguous|need_more|none, "candidates": [...], "clues": {...}, "ask": key}."""
    c = parse(text)
    ways = []
    for r in c["roads"]:
        ways += R.road_nodes(r)
    road_label = c["roads"][0] if c["roads"] else None

    # caller just said a name ("velachery") with no cue word: scan words and word pairs, strictly
    if not (c["places"] or c["tolls"] or c["origin"] or c["km_town"] or c["roads"]):
        words = [w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP and len(w) >= 5]
        grams = words + [a + " " + b for a, b in zip(words, words[1:])]
        for g in grams:
            if R.match_places(g, limit=1, cutoff=92):
                c["places"].append(g)
                break

    place_sets = []          # each: list of (point, landmark dict, sigma)
    for ph in c["places"]:
        ms = R.match_places(ph)
        if ms:
            place_sets.append([((p["lat"], p["lon"]), _lm(p["n"], p["k"], p, "near"),
                                PLACE_RADIUS.get(p["k"], 1200)) for p in ms])
    toll_set = []
    for tl in c["tolls"]:
        toll_set += [((x["lat"], x["lon"]), _lm(x["n"], "toll", x, "near"), 400) for x in R.match_toll(tl)]

    km_set = []
    if c["km"] is not None and c["km_town"]:
        towns = R.match_name(c["km_town"], limit=3)
        for town in towns:
            tp = (town["lat"], town["lon"])
            if ways:
                start, gap = R.project(ways, tp)
                if start and gap < 6000:
                    hits = R.along(ways, start, c["km"] * 1000 - min(gap, 3000))
                    o_ = R.match_name(c["origin"]) if c["origin"] else []
                    if o_ and len(hits) > 1:
                        # the stone counts down to a town still ahead: the caller is on the side they came from
                        op = (o_[0]["lat"], o_[0]["lon"])
                        hits = [min(hits, key=lambda h: haversine(h, op))]
                    elif c["dest"] and len(hits) > 1:
                        far = next((v for k, v in FAR_TOWNS.items() if fuzz.ratio(k, c["dest"]) >= 85), None)
                        dp = None if far else R.match_name(c["dest"])
                        d_ = far or ((dp[0]["lat"], dp[0]["lon"]) if dp else None)
                        if d_:   # the stone's town is still ahead of the caller, on the way to the destination
                            hits = [max(hits, key=lambda h: haversine(h, d_))]
                    for pt in hits:
                        km_set.append((pt, _lm(town["n"], "km_stone", {"lat": pt[0], "lon": pt[1]},
                                                f"{c['km']} km before"), 700))
        # exact km stone in the data?
        for s in R.stones:
            if s["d"].split(".")[0] == str(c["km"]) and towns and _clean(s["dest"])[:5] == _clean(towns[0]["n"])[:5]:
                km_set.append(((s["lat"], s["lon"]), _lm(f"{s['dest']} {s['d']} km stone", "km_stone", s, "at"), 150))

    # ---- dead reckoning: "left Chengalpattu 20 min ago by bike towards Trichy" (works with zero landmarks)
    trip_set = []
    o_pt = d_pt = None
    if not c["origin"] and c.get("from_sms_time") and c["tolls"]:
        c["origin"] = c["tolls"][0]                 # "FASTag: paid at Paranur toll 14:12" = passed it then
    if c["origin"]:
        tl = R.match_toll(c["origin"])
        op = R.match_name(c["origin"])
        o_pt = (tl[0]["lat"], tl[0]["lon"]) if tl else ((op[0]["lat"], op[0]["lon"]) if op else None)
        o_name = (tl[0]["n"] if tl else op[0]["n"]) if (tl or op) else None
    if c["dest"]:
        far = next((v for k, v in FAR_TOWNS.items() if fuzz.ratio(k, c["dest"]) >= 85), None)
        dp = None if far else R.match_name(c["dest"])
        d_pt = far or ((dp[0]["lat"], dp[0]["lon"]) if dp else None)
    if not ways and o_pt and d_pt:                  # "Chengalpattu to Trichy highway" -> that numbered road
        ref, ways = R.road_between(o_pt, d_pt)
        road_label = road_label or ref
    if o_pt and c["minutes"] and ways:
        km = SPEED_KMH.get(c["vehicle"] or "bike", 45) * c["minutes"] / 60
        start, gap = R.project(ways, o_pt)
        if start and gap < 6000:
            hits = R.along(ways, start, km * 1000)
            if d_pt and hits:                       # direction of travel: the hit that got closer to the destination
                hits = [min(hits, key=lambda h: haversine(h, d_pt))]
            sig = max(1500, 0.35 * km * 1000)       # speeds and "minutes" both vary: +-35 %
            for h in hits:
                trip_set.append((h, _lm(o_name, "trip", {"lat": h[0], "lon": h[1]},
                                        f"~{round(km)} km after"), sig))

    if trip_set and c["origin"] in c["tolls"]:
        toll_set = []                                # they PASSED the toll; it is the start, not where they are

    # ---- a petrol bunk / bridge / railway gate right there: snap inside the window we already have
    feat_set = []
    if c["features"]:
        windows = [(pt, sig) for pt, _, sig in trip_set + km_set] or \
                  [(pt, sig) for ps in place_sets for pt, _, sig in ps]
        for pt, sig in windows:
            for f in R.features_near(c["features"], pt, max(sig * 2, 4000))[:4]:
                fp = (f["lat"], f["lon"])
                if ways and R.project(ways, fp)[1] > 300:
                    continue                        # must be on the road the caller is on
                feat_set.append((fp, _lm(f["n"], f["kind"], f, "at"), 250))

    # candidate points: anything concrete; a place alone is snapped onto the named road
    cands = []
    for pt, lm, sig in trip_set + feat_set:
        cands.append((pt, [lm], sig))
    for pt, lm, sig in km_set + toll_set:
        cands.append((pt, [lm], sig))
    for ps in place_sets:
        for pt, lm, sig in ps:
            if ways:
                n, gap = R.project(ways, pt)
                if n and gap < 5000:
                    snapped = R.nodes[n]
                    cands.append((snapped, [lm], max(500, min(sig, gap))))
                    continue
            cands.append((pt, [lm], sig))
    if not cands:
        anything = ways or c["roads"] or c["km"] is not None or c["origin"] or c["dest"] or c["minutes"]
        return {"status": "need_more" if anything else "none", "candidates": [], "clues": c,
                "road_found": bool(ways)}

    # score every candidate against every clue set (log-likelihood, gaussian per clue)
    clue_sets = [s for s in (km_set, toll_set, trip_set, feat_set) if s] + place_sets
    scored = []
    for pt, lms, sig in cands:
        logl, used = 0.0, list(lms)
        for cs in clue_sets:
            d, q = min(((haversine(pt, p), (p, lm, s)) for p, lm, s in cs), key=lambda x: x[0])
            s = q[2]
            logl += -0.5 * (d / (s + 300)) ** 2
            if d < 2.5 * (s + 300) and q[1] not in used:
                used.append(q[1])
        if ways:
            _, gap = R.project(ways, pt)
            logl += -0.5 * (gap / 800) ** 2
        scored.append((logl, pt, used, sig))
    scored.sort(key=lambda x: -x[0])
    # distinct spots only
    uniq = []
    for s in scored:
        if all(haversine(s[1], u[1]) > 2000 for u in uniq):
            uniq.append(s)
    tot = sum(math.exp(u[0] - uniq[0][0]) for u in uniq)
    out = []
    for logl, pt, used, sig in uniq[:3]:
        conf = math.exp(logl - uniq[0][0]) / tot
        n_clues = len(used) + (1 if c["roads"] else 0)   # an inferred road is not independent evidence
        out.append({"lat": round(pt[0], 6), "lon": round(pt[1], 6), "confidence": round(conf, 3),
                    "radius_m": int(max(150, min(sig, 3000) / (1 + 0.6 * (n_clues - 1)))),
                    "landmarks": used, "road": road_label, "km": c["km"], "km_town": c["km_town"],
                    "rural": True, "clues_used": n_clues,
                    "heading": (c["dest"] or "").title() or None})
    top = out[0]
    # enough when two independent clues agree (or one exact one), and no rival nearly as good
    # contradiction detector: independent clues pointing at different stretches of road
    named = {"km stone": km_set, "toll": toll_set, "travel time": trip_set}
    best_pts = {k: min(v, key=lambda x: haversine(x[0], (top["lat"], top["lon"]))) for k, v in named.items() if v}
    keys = list(best_pts)
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = best_pts[keys[i]], best_pts[keys[j]]
            if keys[j] == "travel time" and keys[i] == "toll" and c.get("origin") and c["origin"] in c["tolls"]:
                continue                            # the toll WAS the start of the trip: not two clues
            if haversine(a[0], b[0]) > 2.0 * (a[2] + b[2]) + 1000:
                alt = [{"lat": round(p[0][0], 6), "lon": round(p[0][1], 6), "confidence": 0.5, "radius_m": int(p[2]),
                        "landmarks": [p[1]], "road": road_label, "km": c["km"], "km_town": c["km_town"],
                        "rural": True, "clues_used": 1, "heading": (c["dest"] or "").title() or None} for p in (a, b)]
                return {"status": "conflict", "candidates": alt, "clues": c, "road_found": bool(ways),
                        "conflict": [keys[i], keys[j]],
                        "gap_km": round(haversine(a[0], b[0]) / 1000, 1)}
    status = ("ok" if (top["clues_used"] >= 2 and top["confidence"] >= 0.6 and top["radius_m"] <= 2000)
              else "ambiguous" if len(out) > 1 and top["confidence"] < 0.6 else "weak")
    return {"status": status, "candidates": out, "clues": c, "road_found": bool(ways)}


def _lm(name, cat, p, rel):
    return {"name": name, "category": cat, "lat": p["lat"], "lon": p["lon"], "relation": rel, "said": "", "dist_m": 0}


def describe(c: dict, lang: str = "en") -> str:
    """'on NH 32, 23 km before Chengalpattu, near Padalam' in the caller's language."""
    road = c.get("road")
    road = {"gst": "GST road", "ecr": "ECR", "omr": "OMR", "bypass": "the bypass"}.get(road, road)
    parts = []
    km_lm = next((l for l in c["landmarks"] if l["category"] == "km_stone"), None)
    trip = next((l for l in c["landmarks"] if l["category"] == "trip"), None)
    near = [l["name"] for l in c["landmarks"] if l["category"] not in ("km_stone", "trip")][:2]
    tkm = trip["relation"].strip("~").split()[0] if trip else None
    if lang == "ta":
        if road: parts.append(f"{road}ல")
        if km_lm: parts.append(f"{km_lm['name']}க்கு {c['km']} கிலோமீட்டர் முன்னாடி")
        if trip and not km_lm: parts.append(f"{trip['name']} தாண்டி சுமார் {tkm} கிலோமீட்டர்")
        if near: parts.append(", ".join(near) + " பக்கத்துல")
        return ", ".join(parts)
    if lang == "hi":
        if road: parts.append(f"{road} पर")
        if km_lm: parts.append(f"{km_lm['name']} से {c['km']} किलोमीटर पहले")
        if trip and not km_lm: parts.append(f"{trip['name']} से लगभग {tkm} किलोमीटर आगे")
        if near: parts.append(", ".join(near) + " के पास")
        return ", ".join(parts)
    if road: parts.append(f"on {road}")
    if km_lm: parts.append(f"about {c['km']} km before {km_lm['name']}")
    if trip and not km_lm: parts.append(f"about {tkm} km after {trip['name']}")
    if near: parts.append("near " + ", ".join(near))
    return ", ".join(parts)


# ------------------------------------------------------------------ singleton with background download
_R: Rural | None = None
_FETCHING = False
_ERR: str | None = None


def _bg():
    global _R, _FETCHING, _ERR
    try:
        fetch()
        _R = None
    except Exception as e:
        _ERR = str(e)
        print("rural data download failed:", e)
    finally:
        _FETCHING = False


def get() -> Rural | None:
    """The rural index, or None while it is still downloading (first run only)."""
    global _R, _FETCHING
    if _R is None and RURAL_FILE.exists():
        _R = Rural(json.loads(RURAL_FILE.read_text(encoding="utf-8")))
    if _R is None and not _FETCHING and not RURAL_FILE.exists() and not os.getenv("SAYWHERE_NO_FETCH"):
        _FETCHING = True
        threading.Thread(target=_bg, daemon=True).start()
    return _R


def status() -> dict:
    return {"ready": _R is not None or RURAL_FILE.exists(), "downloading": _FETCHING, "error": _ERR,
            "places": len(_R.places) if _R else None, "roads": len(_R.roads) if _R else None}
