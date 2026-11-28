"""Street addresses: "we are in Chromepet, Nehru Nagar 3rd Street" -> a pin on that street.

Home emergencies (a pregnant woman in labour, someone collapsed at home) are called in by family who CAN say
the street. Landmarks alone ignored it (28 Nov: an address was read back as "Chromepet railway station").
Street names come from the same OpenStreetMap road data the ambulance route uses (app/route.py), so no new
data file is needed. Not every small street is in OpenStreetMap: then we say so and ask for a landmark.
"""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from . import lexicon as L

ORDINALS = {"first": "1st", "second": "2nd", "third": "3rd", "fourth": "4th", "fifth": "5th", "sixth": "6th",
            "seventh": "7th", "eighth": "8th", "ninth": "9th", "tenth": "10th", "eleventh": "11th",
            "twelfth": "12th", "1": "1st", "2": "2nd", "3": "3rd", "4": "4th", "5": "5th", "6": "6th", "7": "7th",
            "8": "8th", "9": "9th", "10": "10th"}
SUFFIX = {"st": "street", "st.": "street", "str": "street", "rd": "road", "rd.": "road", "salai": "road",
          "theru": "street", "street": "street", "road": "road", "lane": "lane", "cross": "cross", "avenue": "avenue",
          "ave": "avenue", "main": "main", "nagar": "nagar", "colony": "colony", "layout": "layout"}
KINDS = ("street", "road", "lane", "cross", "avenue")
# a locality name: a numbered street ("2nd Street") is only ever pinned near one of these
LOCALITY_RE = re.compile(r"(nagar|nagara|colony|layout|puram|pakkam|block|garden|gardens|enclave|extension|"
                         r"park|town|kuppam|palayam|pettai)$")
# words that are never part of a street name when said before it
NOT_NAME = set("we are am is in on at the a near opposite behind next to our my house home flat door number no "
               "veedu irukom irukken iruken irukkom located staying living so and from".split())
STREET_RE = re.compile(r"((?:[a-z0-9]+ ){0,4}?)(main road|cross street|cross road|street|road|lane|cross|avenue)\b")
DOOR_RE = re.compile(r"\b(?:house|door|flat|plot|veedu|veettu|apartment)\s*(?:no\.?|number|num|nambar|nampar)?"
                     r"\s*[:#-]?\s*([0-9]{1,5}[a-z]?(?:/[0-9]{1,4})?)\b|\bno\.?\s*([0-9]{1,5}[a-z]?(?:/[0-9]{1,4})?)\b"
                     # "number 7B, 2nd street": a bare "number N" only when a street / nagar follows (not a bus number)
                     r"|\b(?:number|nambar|nampar|nomber)\s*([0-9]{1,5}[a-z]?(?:/[0-9]{1,4})?)\b"
                     r"(?=[ ,.]*(?:[a-z0-9]+ ){0,4}?(?:street|road|cross|lane|nagar|salai|avenue|colony|main)\b)")


ALIASES = {"gst": "grand southern trunk", "omr": "old mahabalipuram", "ecr": "east coast",
           "mg": "mahatma gandhi", "ord": "outer ring road"}


def norm(name: str) -> str:
    t = re.sub(r"[^a-z0-9 ]+", " ", (name or "").lower())
    t = " ".join(ALIASES.get(w, w) for w in t.split())
    out = []
    for w in t.split():
        w = ORDINALS.get(w, w)
        w = SUFFIX.get(w, w)
        out.append(w)
    return " ".join(out)


def _numbers(t: str) -> set[str]:
    return {w for w in t.split() if any(c.isdigit() for c in w)}


def door_number(text: str) -> str | None:
    m = DOOR_RE.search((text or "").lower())
    if not m:
        return None
    return (m.group(1) or m.group(2) or m.group(3)).upper()


def said_streets(text: str) -> list[str]:
    """Street phrases the caller said, normalised: "nehru nagar 3rd street"."""
    out = []
    # a street name never runs across a comma: "my father fell, T Nagar, Usman Road" -> "t nagar usman road"
    for clause in re.split(r"[,.;!?]", (text or "").lower()):
      t = norm(clause)
      for m in STREET_RE.finditer(t):
        words = []
        for w in reversed(m.group(1).split()):     # "fell down on the road": no street name before "road"
            # "anna" is a filler word, but "anna nagar" is a place
            if words and f"{w} {words[0]}" in L.AREAS:
                words.insert(0, w)
                continue
            if w in NOT_NAME or w in L.STOPWORDS or any(w in ws for ws in L.RELATION_WORDS.values()):
                break
            words.insert(0, w)
        if not words:
            continue
        kind = m.group(2)
        phrase = " ".join(words + [kind]).strip()
        if len(phrase) >= 6:
            out.append(phrase)
    return out


def _index(gr) -> dict:
    """normalised street name -> {"name": as written, "pts": [(lat, lon), ...]}, built once per road graph."""
    idx = getattr(gr, "_street_index", None)
    if idx is not None:
        return idx
    idx = {}
    names, head, edge_to, edge_name, lats, lons = gr.names, gr.head, gr.edge_to, gr.edge_name, gr.lats, gr.lons
    by_id: dict[int, list] = {}
    for u in range(len(lats)):
        for e in range(head[u], head[u + 1]):
            nid = edge_name[e]
            if nid:
                v = edge_to[e]
                lst = by_id.setdefault(nid, [])
                lst.append((lats[u], lons[u]))
                # long straight edges: add points along them so one street never splits into two clusters
                steps = int(max(abs(lats[v] - lats[u]), abs(lons[v] - lons[u])) / 0.0015)
                for k in range(1, steps + 1):
                    f = k / (steps + 1)
                    lst.append((lats[u] + (lats[v] - lats[u]) * f, lons[u] + (lons[v] - lons[u]) * f))
    for nid, pts in by_id.items():
        raw = names[nid]
        key = norm(raw)
        if not key or not any(k in key.split() for k in KINDS + ("main",)):
            continue
        slot = idx.setdefault(key, {"name": raw, "pts": []})
        slot["pts"].extend(dict.fromkeys(pts))
    gr._street_index = idx
    return idx


def _clusters(pts, gap_m=400):
    """Single-link clusters: one long street stays ONE cluster; two streets of the same name in different
    neighbourhoods stay apart."""
    from .locate import haversine
    cell = gap_m / 111000.0
    grid: dict = {}
    for i, p in enumerate(pts):
        grid.setdefault((int(p[0] / cell), int(p[1] / cell)), []).append(i)
    parent = list(range(len(pts)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for (gi, gj), ids in grid.items():
        near = [j for di in (-1, 0, 1) for dj in (-1, 0, 1) for j in grid.get((gi + di, gj + dj), ())]
        for i in ids:
            for j in near:
                if j > i and root(i) != root(j) and haversine(pts[i], pts[j]) <= gap_m:
                    parent[root(i)] = root(j)
    groups: dict = {}
    for i in range(len(pts)):
        groups.setdefault(root(i), []).append(pts[i])
    cl = []
    for g in groups.values():
        la = sum(p[0] for p in g) / len(g)
        lo = sum(p[1] for p in g) / len(g)
        centre = min(g, key=lambda p: (p[0] - la) ** 2 + (p[1] - lo) ** 2)      # a point ON the street
        cl.append({"pts": g, "centre": centre, "radius_m": max(120, int(max(haversine(centre, p) for p in g)))})
    return cl


def find(text: str, city: str, area_centre=None, area_radius: int = 3000, anchor=None) -> dict:
    """{"status": "unique"|"ambiguous"|"none"|"not_said", ...}. Never guesses between two places."""
    from . import route
    from .locate import haversine
    phrases = said_streets(text)
    if not phrases:
        return {"status": "not_said"}
    centre = area_centre or L.CITY_CENTRES.get(city, L.CITY_CENTRES["chennai"])
    gr = route.graph_for(*centre)
    if gr is None:
        return {"status": "none", "said": phrases[-1]}
    idx = _index(gr)
    explicit_anchor = anchor            # a nagar the caller named that is a place on our map ("Muthamizh Nagar")
    tn, last = norm(text), (-1, None)    # else: the area said LAST before the street is the most specific one
    for a in L.AREAS:
        for m in re.finditer(r"(?<![a-z])" + re.escape(a) + r"(?![a-z])", tn):
            if m.start() > last[0]:
                last = (m.start(), a)
    if anchor is None:
        anchor = L.AREAS.get(last[1]) if last[1] else None
    # an anchor good enough for a bare numbered street: a named nagar / colony, never a big area ("Velachery")
    small_anchor = explicit_anchor or (L.AREAS.get(last[1]) if last[1] and LOCALITY_RE.search(last[1]) else None)
    best = None
    for said in reversed(phrases):                       # the latest street said wins
        nums = _numbers(said)
        scored = []
        said_w = said.split()
        for key, v in idx.items():
            kn = _numbers(key)
            if not kn <= nums or (nums and not kn & nums):   # "3rd street" never matches "2nd street"
                continue
            kw = key.split()
            if len(kw) > 2 and kw[0] in ("north", "south", "east", "west") and kw[0] not in said_w:
                kw = kw[1:]                        # callers say "Usman Road" for North / South Usman Road
            # every word of the street's name must have been said (fuzzily): "3rd street" fits
            # "nehru nagar 3rd street"; "indira gandhi street" does not fit "gandhi street"
            same = lambda w, x: w == x or (len(w) >= 4 and fuzz.ratio(w, x) >= 85)
            n = len(kw)
            # said in one piece, in order ("gst road", "nehru nagar 3rd street"): words picked from across the
            # sentence ("pallavaram ... road") are not this street
            if not any(all(same(kw[j], said_w[i + j]) for j in range(n)) for i in range(len(said_w) - n + 1)):
                continue
            if not any(k in kw for k in KINDS + ("main",)):
                continue
            # said in one piece ("gst road") beats words picked from across the sentence ("pallavaram ... road")
            scored.append((len(kw), key, v))
        if not scored:
            continue
        scored.sort(key=lambda x: -x[0])
        top = scored[0][0]
        pts, names = [], set()
        for sc, key, v in scored:
            if sc < top:
                break
            ps = [p for p in v["pts"] if not area_centre or haversine(area_centre, p) <= area_radius]
            if ps:
                pts.extend(ps)
                names.add(v["name"])
        if not pts:
            best = {"status": "none", "said": said}
            continue
        # "2nd Street", "3rd Cross": hundreds in a city. Pinned ONLY near a nagar the caller named, else we ask.
        generic = all(w in KINDS or w == "main" or _numbers(w) for w in scored[0][1].split())
        if generic:
            if not small_anchor:
                return {"status": "ambiguous", "said": said, "street": sorted(names, key=len)[-1], "options": [],
                        "count": 99, "generic": True}
            pts = [p for p in pts if haversine(small_anchor, p) <= 700]
            if not pts:
                best = {"status": "none", "said": said}
                continue
        cl = _clusters(pts)
        name = sorted(names, key=len)[-1]
        if len(cl) > 1 and anchor:      # "Chromepet, Nehru Nagar 3rd Street": the one in Nehru Nagar
            near = [c for c in cl if min(haversine(anchor, p) for p in c["pts"]) <= 900]
            if len(near) == 1:
                cl = near
        if len(cl) == 1:
            c = cl[0]
            return {"status": "unique", "said": said, "street": name, "lat": c["centre"][0], "lon": c["centre"][1],
                    "radius_m": min(c["radius_m"], 600)}
        cl.sort(key=lambda c: -len(c["pts"]))
        return {"status": "ambiguous", "said": said, "street": name,
                "options": [{"lat": c["centre"][0], "lon": c["centre"][1]} for c in cl[:3]], "count": len(cl)}
    return best or {"status": "none", "said": phrases[-1]}
