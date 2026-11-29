"""Find where the caller is, from landmark mentions.

Idea: every mention ("opposite Indian Oil bunk") is a soft constraint on the caller's position X.
For each combination of candidate landmarks (one per mention) we place X at their weighted centre
and score how well every landmark sits within its relation's expected distance of X.
Many temples / many bunks is fine: only the right combination has them all close together.
"""
from __future__ import annotations

import gzip
import itertools
import json
import math
import os
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from rapidfuzz import fuzz, process as fuzz_process

from . import lexicon as L
from .extract import Extraction, Mention

R_EARTH = 6371000.0

# how well a spoken category matches a map category
CAT_COMPAT = {
    ("hospital", "clinic"): 0.7, ("clinic", "hospital"): 0.7,
    ("bus_stop", "bus_station"): 0.7, ("bus_station", "bus_stop"): 0.7,
    ("school", "college"): 0.4, ("college", "school"): 0.4,
    ("pharmacy", "hospital"): 0.3,
    ("restaurant", "hotel"): 0.8, ("hotel", "restaurant"): 0.8, ("jewellery", "textile"): 0.6, ("textile", "jewellery"): 0.6,
}
SHOP_KINDS = {"shop", "supermarket", "bakery", "pharmacy", "jewellery", "textile", "mall"}


def phonetic(s: str) -> str:
    """Spelling-proof key: Pothys / Pothi / Puthi, Mahal / Magal, Swarna / Svarna all match."""
    s = "".join(ch for ch in s.lower() if ch.isalpha())
    for a, b in (("th", "t"), ("dh", "t"), ("sh", "s"), ("ch", "s"), ("ph", "p"), ("kh", "k"), ("gh", "k"), ("bh", "p")):
        s = s.replace(a, b)
    s = s.translate(str.maketrans("hywdgbzfqcoe", "kivtkpspkkui"))
    out = []
    for ch in s:
        if not out or out[-1] != ch:
            out.append(ch)
    return "".join(out)


def haversine(a, b) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(h))


ABBREV = {"hp": "hindustan petroleum", "ioc": "indian oil", "iocl": "indian oil",
          "bpcl": "bharat petroleum", "bp": "bharat petroleum", "sbi": "state bank of india",
          "iob": "indian overseas bank", "kvb": "karur vysya bank", "cub": "city union bank",
          "gh": "government hospital", "mit": "madras institute of technology"}

NAME_WEIGHT = 3.0   # how much a name match matters relative to distance
CONF_MIN = 0.6      # relative confidence needed to read a pin back straight away
FIT_MAX = 1.5       # each landmark within 1.5x its relation distance of the pin
OUTLIER_COST = -6.0  # log-cost of ignoring one spoken landmark that does not fit the others
TIER2_MATCH = 0.81  # tier-2 place: name must match >= 0.9 before squaring (see name_similarity)
WEAK_MATCH = 0.2    # a named landmark scoring below this did not really match anything


def name_similarity(said: str, p: dict) -> float:
    said = " ".join(ABBREV.get(w, w) for w in said.lower().split())
    said_core = core_name(said) or said
    target = p["match_text"]
    if not target:
        return 0.08                     # unnamed POI: the caller named something specific
    if all(w in L.ALONE_NEVER for w in said_core.split()):   # "city" alone: only a place called exactly that
        return 1.0 if said_core == p["core"] else 0.05
    cov = _word_coverage(said_core, target)
    # "Indian Bank" fully inside "Indian Overseas Bank": a good match, but the exact name must win
    extra = [w for w in p["core"].split() if w not in said_core.split() and len(w) > 2]
    if extra and cov > 0:
        cov *= 0.9
    sim = max(cov,
              fuzz.ratio(said_core.replace(" ", ""), p["core"].replace(" ", "").replace(".", "")) / 100,
              fuzz.ratio(said_core, p["core"]) / 100)
    # speech-to-text runs words together and swaps letters: "pothisvarna" / "puthisvarnamagal" = Pothys Swarna Mahal
    ks, kt = phonetic(said_core), p.get("pkey") or phonetic(p["name"])
    if len(ks) >= 4 and p.get("core") and ks == phonetic(p["core"]):   # "sennai" = "Chennai" (same sound)
        sim = max(sim, 0.9)
    if len(ks) >= 6 and len(kt) >= 6:
        if fuzz.ratio(ks, kt) >= 85 or (fuzz.partial_ratio(ks, kt) >= 90 and len(ks) >= 0.5 * len(kt)):
            sim = max(sim, 0.9)
    return 0.05 if sim < 0.7 else sim ** 2


def _word_coverage(said: str, target: str) -> float:
    """Every word the caller said should appear (fuzzily) in the landmark's name.
    Unlike token_set_ratio, sharing one common word ('maternity') is not a full match."""
    sw = [w for w in said.replace(".", " ").split() if len(w) > 1]
    tw = [w for w in target.replace(".", " ").split() if w]
    if not sw or not tw:
        return 0.0
    tot = wsum = 0.0
    for w in sw:
        best = max(fuzz.ratio(w, t) for t in tw) / 100
        tot += (best if best >= 0.75 else 0.0) * len(w)
        wsum += len(w)
    return tot / wsum


def core_name(name: str) -> str:
    words = [w for w in name.lower().replace("-", " ").split() if w not in L.GENERIC_NAME_WORDS]
    return " ".join(words)


@dataclass
class Candidate:
    lat: float
    lon: float
    confidence: float
    radius_m: float
    landmarks: list[dict]
    score: float


_ROOT = Path(__file__).resolve().parent.parent
CITY_GAZETTEER_FILES = {
    "chennai": _ROOT / "data" / "gazetteer_chennai.json.gz",
    "bengaluru": _ROOT / "data" / "gazetteer_bengaluru.json.gz",
}
_EXTRACT_PRIORITY = {
    "hospital": 0, "bus_station": 1, "railway_station": 2, "mall": 3, "college": 4,
    "temple": 5, "fuel": 6, "police": 7, "bank": 8, "market": 9, "cinema": 10,
    "school": 11, "supermarket": 12, "bus_stop": 13, "clinic": 14, "pharmacy": 15,
}


def _load_gazetteer_file(path: Path) -> list[dict]:
    if path.suffix == ".gz":
        with gzip.open(path, "rb") as f:
            return json.loads(f.read())
    return json.loads(path.read_text(encoding="utf-8"))


class NameList(list):
    """Names for extract(); in tiered mode also carries the full-city first-word index (tier2_index)."""
    tier2_index: dict = {}


class Gazetteer:
    def __init__(self, path: str | Path | None = None, pois: list | None = None,
                 city: str | None = None, lazy_cities: bool = True, tier2_path: Path | None = None):
        self._path = Path(path) if path is not None else None
        self.pois = pois if pois is not None else _load_gazetteer_file(self._path)
        self.city = city
        self._lazy_cities = lazy_cities
        self._tier2_path = tier2_path
        self._tier2_obj: Gazetteer | None = None
        self._cities: dict = {}
        self._by_cat: dict[str, list[dict]] = defaultdict(list)
        self._grid: dict[tuple[int, int], list[dict]] = defaultdict(list)
        self._tok_idx: dict[str, list[int]] = defaultdict(list)
        self._pkey_idx: dict[str, list[int]] = defaultdict(list)
        for idx, p in enumerate(self.pois):
            if "core" not in p:
                p["core"] = core_name(p["name"])
                p["match_text"] = " ".join(x for x in [p["core"], p.get("alias", ""), p.get("brand", "").lower()] if x)
                p["pkey"] = phonetic(p["name"])
                p["city"] = L.city_of(p["lat"], p["lon"])
            self._by_cat[p["category"]].append(p)
            self._grid[(int(p["lat"] * 100), int(p["lon"] * 100))].append(p)
            for tok in set(p["match_text"].split()):
                if len(tok) >= 3:
                    self._tok_idx[tok].append(idx)
            if len(p["pkey"]) >= 3:
                self._pkey_idx[p["pkey"][:3]].append(idx)

    @property
    def _tier2(self) -> "Gazetteer | None":
        if self._tier2_obj is None and self._tier2_path and self._tier2_path.exists():
            self._tier2_obj = Gazetteer(path=self._tier2_path, city=self.city, lazy_cities=False)
        return self._tier2_obj

    def name_count(self, name: str) -> int:
        """How many places in this map carry this name ("HDFC Bank" -> 40 in central Bengaluru)."""
        if not hasattr(self, "_name_counts"):
            self._name_counts = Counter(p["name"].lower() for p in self.pois)
        return self._name_counts.get((name or "").lower(), 0)

    def for_city(self, city: str) -> "Gazetteer":
        """Lazily load one city's gazetteer (tiered | curated | full). Unknown city -> everything."""
        if self.city or city not in L.CITY_CENTRES:
            return self
        if city not in self._cities:
            mode = os.getenv("PLACES", "tiered").strip().lower() if self._lazy_cities else "curated"
            city_file = CITY_GAZETTEER_FILES.get(city)
            if mode == "full" and city_file and city_file.exists():
                self._cities[city] = Gazetteer(path=city_file, city=city, lazy_cities=False)
            else:
                t2 = city_file if (mode == "tiered" and city_file and city_file.exists()) else None
                self._cities[city] = Gazetteer(
                    pois=[p for p in self.pois if p["city"] == city],
                    city=city, lazy_cities=False, tier2_path=t2,
                )
        return self._cities[city]

    def names_for_extract(self):
        if not hasattr(self, "_extract_names"):
            if len(self.pois) <= 3000:
                self._extract_names = [(p["core"], p["category"]) for p in self.pois if p["core"]]
            else:
                seen, ranked = set(), []
                for p in self.pois:
                    c = p["core"]
                    if not c or len(c) < 4 or (c, p["category"]) in seen:
                        continue
                    seen.add((c, p["category"]))
                    ranked.append((_EXTRACT_PRIORITY.get(p["category"], 20), len(c), (c, p["category"])))
                ranked.sort()
                self._extract_names = [k for _, _, k in ranked[:900]]
            t2 = self._tier2
            if t2 is not None:                  # full-city names, looked up by first word (fast), see extract.py
                idx: dict = {}
                for q in t2.pois:
                    c = q.get("core") or ""
                    if len(c) >= 4 and c.split()[0] not in L.ALONE_NEVER:
                        idx.setdefault(c.split()[0], set()).add((c, q["category"]))
                self._extract_names = NameList(self._extract_names)
                self._extract_names.tier2_index = {k: sorted(v, key=lambda x: -len(x[0])) for k, v in idx.items()}
        return self._extract_names

    def centre(self, city: str | None = None):
        """Where the map opens: the active city's centre (not the average of every city's landmarks)."""
        return L.CITY_CENTRES.get(city or self.city or "chennai", L.CITY_CENTRES["chennai"])

    def places_near(self, centre, radius_m=2500) -> int:
        """How many of our landmarks lie near a point: 0 means we have no map data for that area."""
        key = (round(centre[0], 4), round(centre[1], 4), radius_m)
        cache = self.__dict__.setdefault("_near_cache", {})
        if key not in cache:
            ci, cj = int(centre[0] * 100), int(centre[1] * 100)
            step = max(1, int(radius_m / 1000) + 1)
            cnt = 0
            for i in range(ci - step, ci + step + 1):
                for j in range(cj - step, cj + step + 1):
                    for p in self._grid.get((i, j), ()):
                        if haversine((p["lat"], p["lon"]), centre) < radius_m:
                            cnt += 1
            if cnt == 0 and self._tier2 is not None:
                cnt = self._tier2.places_near(centre, radius_m)
            cache[key] = cnt
        return cache[key]

    def _score_pool(self, m: Mention, pool: list[dict], area_centre, area_radius: float, k: int):
        out = []
        for p in pool:
            c = 1.0 if p["category"] == m.category else CAT_COMPAT.get((m.category, p["category"]), 0)
            if c == 0 and m.category == "shop" and p["category"] in SHOP_KINDS:
                c = 0.8                                  # "kadai" = any kind of shop
            if (c == 0 and m.name and name_similarity(m.name, p) >= 0.8
                    and len(phonetic(m.name)) >= 0.5 * len(p["pkey"])):
                c = 0.5     # "Pothys Swarna Mahal" is a jeweller, not a hall: the name decides, but a place of the
                            # kind the caller said ("Vetri theatre", not "Vetri Food Court") still wins a tie
            if c == 0:
                continue
            if area_centre and haversine(area_centre, (p["lat"], p["lon"])) > area_radius:
                continue
            sim = name_similarity(m.name, p) if m.name else 0.6
            out.append((c * sim, p))
        out.sort(key=lambda x: -x[0])
        return out[:k]

    def candidates_for(self, m: Mention, area_centre=None, area_radius=3000, k=12):
        if len(self.pois) <= 3000:
            out = self._score_pool(m, self.pois, area_centre, area_radius, k)
            if m.name and self._tier2 is not None and area_centre is not None:
                has_match = any(name_similarity(m.name, p) >= WEAK_MATCH for _, p in out)
                if not has_match:
                    out2 = self._tier2.candidates_for(m, area_centre, area_radius, k)
                    # tier 2 (full-city, unchecked) only on a STRONG name match: a speech-to-text-garbled name
                    # must not find some other shop there (Chennai wrong-when-confident 0.5% -> 1.8% otherwise)
                    strong = [(sc, p) for sc, p in out2 if name_similarity(m.name, p) >= TIER2_MATCH]
                    if strong:
                        return strong
            return out

        pool: list[dict] = []
        seen_ids: set[int] = set()
        cats = {m.category} | {b for (a, b), sc in CAT_COMPAT.items() if a == m.category and sc > 0}
        if m.category == "shop":
            cats |= SHOP_KINDS

        def add_poi(p: dict):
            pid = id(p)
            if pid not in seen_ids:
                seen_ids.add(pid)
                pool.append(p)

        if m.name:
            expanded = " ".join(ABBREV.get(w, w) for w in m.name.lower().split())
            q = core_name(expanded) or expanded
            for tok in q.split():
                if len(tok) >= 3:
                    for idx in self._tok_idx.get(tok, ())[:200]:
                        add_poi(self.pois[idx])
            pk = phonetic(q)
            if len(pk) >= 3:
                for idx in self._pkey_idx.get(pk[:3], ())[:200]:
                    add_poi(self.pois[idx])

        if area_centre and (not m.name or len(pool) < 50):
            ci, cj = int(area_centre[0] * 100), int(area_centre[1] * 100)
            step = max(1, int(area_radius / 1000) + 1)
            for i in range(ci - step, ci + step + 1):
                for j in range(cj - step, cj + step + 1):
                    for p in self._grid.get((i, j), ()):
                        if p["category"] in cats:
                            add_poi(p)
        elif not m.name and not area_centre:
            for cat in cats:
                for p in self._by_cat.get(cat, ())[:150]:
                    add_poi(p)

        return self._score_pool(m, pool, area_centre, area_radius, k)


def _same_place(r, m) -> bool:
    """Two results within 80 m are one place. Up to 120 m only when they are duplicate map entries: the same
    kinds of place, matched from the same words the caller said."""
    d = haversine((r[1], r[2]), (m[1], m[2]))
    if d <= 80:
        return True
    if d > 120:
        return False
    a = sorted((mm.text, p["category"]) for mm, _, p in r[3])
    b = sorted((mm.text, p["category"]) for mm, _, p in m[3])
    return a == b


def locate(ex: Extraction, gz: Gazetteer, max_combos: int = 20000) -> dict:
    area_centre = L.AREAS.get(ex.area) if ex.area else None
    mentions = [m for m in ex.mentions if m.category]
    rough = {"lat": (area_centre or gz.centre())[0], "lon": (area_centre or gz.centre())[1],
             "radius_m": 2500 if area_centre else 4000}
    # The caller named an area we have NO landmarks for (e.g. Electronic City; our Bengaluru data is central
    # only). Searching the rest of the city would put a confident pin kilometres away, so say so instead.
    if area_centre and gz.places_near(area_centre) == 0:
        return {"rough": rough, "candidates": [], "confidence": 0.0, "status": "area_no_data", "area": ex.area}
    if not mentions:
        return {"rough": rough, "candidates": [], "confidence": 0.0, "status": "need_landmark"}

    cand_lists, far_named = [], []
    for m in mentions:
        area_r = L.AREA_RADIUS_M.get(ex.area or "", 3000)
        cl = gz.candidates_for(m, area_centre, area_radius=area_r)
        if not cl and area_centre:              # area guess may be wrong; retry without it
            cl = gz.candidates_for(m, None)
            # ...but a NAMED place we only have in another area ("Chennai Silks" said in Velachery, ours is in
            # Chromepet, 9 km away) is not this one: our map just lacks it. Never pin the far one.
            if m.name and cl and all(haversine(area_centre, (p["lat"], p["lon"])) > max(4000, area_r) for _, p in cl[:3]):
                far_named.append(m.text)
                cl = []
        if cl:
            cand_lists.append((m, cl))
    # A NAMED landmark that matches nothing on our map ("Kapaleeshwarar kovil" in Pallavaram) is
    # set aside, not treated as "any temple": guessing a random temple is how confident wrong pins happen.
    off_map = [m.text for m, cl in cand_lists if m.name and cl[0][0] < WEAK_MATCH]
    kept = [(m, cl) for m, cl in cand_lists if not (m.name and cl[0][0] < WEAK_MATCH)]
    if off_map and kept:
        cand_lists = kept
    elif off_map:
        return {"rough": rough, "candidates": [], "confidence": 0.0, "status": "no_match",
                "unmatched": off_map}
    if not cand_lists:
        return {"rough": rough, "candidates": [], "confidence": 0.0, "status": "no_match", "unmatched": far_named}

    # bound the search: shrink per-mention lists until the product is small enough
    while math.prod(len(cl) for _, cl in cand_lists) > max_combos:
        biggest = max(cand_lists, key=lambda x: len(x[1]))
        biggest[1].pop()

    # Each spoken landmark may also be IGNORED (misheard, off the map, or simply wrong) at a fixed
    # cost, so one bad clue cannot drag the pin away from the others that agree with each other.
    options = [cl + ([(None, None)] if len(cand_lists) > 1 else []) for _, cl in cand_lists]
    results = []
    for combo in itertools.product(*options):
        used = [(m, w, p) for (m, _), (w, p) in zip(cand_lists, combo) if p is not None]
        if not used:
            continue
        if len({id(p) for _, _, p in used}) < len(used):
            continue                      # two spoken landmarks can't be the same place
        ignored = [m.text for (m, _), (w, p) in zip(cand_lists, combo) if p is None]
        # best caller position: closer to landmarks with tighter relations ("opposite" > "near")
        ws = [max(w, 1e-3) / L.RELATION_SIGMA.get(m.relation, 150) ** 2 for m, w, _ in used]
        lat = sum(wt * p["lat"] for wt, (_, _, p) in zip(ws, used)) / sum(ws)
        lon = sum(wt * p["lon"] for wt, (_, _, p) in zip(ws, used)) / sum(ws)
        logl, dists = OUTLIER_COST * len(ignored), []
        for m, w, p in used:
            d = haversine((lat, lon), (p["lat"], p["lon"]))
            sigma = L.RELATION_SIGMA.get(m.relation, 150)
            logl += NAME_WEIGHT * math.log(max(w, 1e-3)) - 0.5 * (d / sigma) ** 2
            dists.append(d)
        if area_centre:
            da = haversine((lat, lon), area_centre)
            logl -= 0.5 * (max(0, da - 1500) / 1500) ** 2
        results.append((logl, lat, lon, used, dists, ignored))

    if not results:
        return {"rough": rough, "candidates": [], "confidence": 0.0, "status": "no_match"}
    results.sort(key=lambda r: -r[0])
    # merge results whose positions are within 120 m (same place, different duplicate POIs: "Velachery
    # Vijayanagar Bus Terminus" and "Velachery Vijaya Nagar" bus stop, 90 m apart, split the confidence 41/41)
    merged = []
    for r in results:
        if len(merged) >= 6:
            break
        if all(not _same_place(r, m) for m in merged):
            merged.append(r)

    top = merged[0][0]
    probs = [math.exp(r[0] - top) for r in merged]
    total = sum(probs)
    cands = []
    for r, pr in zip(merged[:3], probs[:3]):
        _, lat, lon, used, dists, ignored = r
        lms = [{"name": p["name"] or p["category"], "category": p["category"], "lat": p["lat"],
                "lon": p["lon"], "relation": m.relation, "said": m.text, "dist_m": round(d),
                "match": round(w, 3), "named": bool(m.name)}
               for (m, w, p), d in zip(used, dists)]
        radius = max(40, min(600, max(dists) * 1.2 if dists else 300))
        if len(used) == 1:
            radius = max(radius, 150)
        cand = Candidate(lat=lat, lon=lon, confidence=round(pr / total, 3),
                         radius_m=round(radius), landmarks=lms, score=r[0]).__dict__
        cand["ignored"] = ignored
        cands.append(cand)
    conf = cands[0]["confidence"]
    # a single, unnamed landmark ("a petrol bunk") is never enough on its own
    if len(cands[0]["landmarks"]) == 1 and not cands[0]["landmarks"][0]["named"]:
        conf = min(conf, 0.35)
        cands[0]["confidence"] = conf
    # Confidence alone is overconfident (softmax always sums to 1, even when the caller's landmark
    # is not on our map). A pin is only "confident" when the evidence itself holds up:
    #   every landmark the caller NAMED really matched a place on the map, and
    #   every landmark sits where the caller said it is (within 1.5x its expected distance).
    # Tuned on 1,000 calls, checked on 500 different ones: confident-but-wrong 6.9% -> 1.5%.
    top = cands[0]
    unmatched = [lm for lm in top["landmarks"] if lm["named"] and lm["match"] < WEAK_MATCH]
    worst_fit = max(lm["dist_m"] / L.RELATION_SIGMA.get(lm["relation"], 150) for lm in top["landmarks"])
    top["evidence"] = {"unmatched": [lm["said"] for lm in unmatched], "worst_fit": round(worst_fit, 2)}
    # chains: "HDFC Bank opposite Kotak Bank" fits dozens of corners in a dense city. If EVERY landmark the
    # caller named is a chain (3+ branches in this city), never read it back as sure: ask one more question.
    # Unnamed landmarks ("a masjid", "a bakery") and chains narrow it down, but only a NAMED, distinctive
    # landmark makes a pin sure.
    distinctive = [lm for lm in top["landmarks"] if lm["named"] and gz.name_count(lm["name"]) < 3]
    chain_only = not distinctive
    top["evidence"]["chain_only"] = chain_only
    ok = conf >= CONF_MIN and not unmatched and not top["ignored"] and worst_fit <= FIT_MAX and not chain_only
    status = "confident" if ok else "ambiguous"
    return {"rough": rough, "candidates": cands, "confidence": conf, "status": status,
            "unmatched": off_map + top["ignored"] + [lm["said"] for lm in unmatched]}


def discriminating_question(result: dict, gz: Gazetteer) -> dict | None:
    """Pick one landmark type that exists near the best guess but not near the runner-up."""
    c = result.get("candidates", [])
    if len(c) < 2:
        return None
    a, b = (c[0]["lat"], c[0]["lon"]), (c[1]["lat"], c[1]["lon"])
    said = {lm["category"] for lm in c[0]["landmarks"]}
    for group in ({"bus_stop", "bus_station"}, {"hospital", "clinic"}, {"temple", "church", "mosque"},
                  {"supermarket", "shop"}, {"railway_station", "bus_station"}):
        if said & group:
            said |= group                     # "near Pallavaram bus stand" -> never "is there a bus stop near you?"
    prefer = ["bus_stop", "school", "temple", "pharmacy", "bank", "hospital", "fuel", "church",
              "supermarket", "railway_station", "cinema", "mosque"]
    for cat in prefer:
        if cat in said:
            continue
        near_a = [p for p in gz.pois if p["category"] == cat and haversine(a, (p["lat"], p["lon"])) < 150]
        near_b = [p for p in gz.pois if p["category"] == cat and haversine(b, (p["lat"], p["lon"])) < 150]
        if near_a and not near_b:
            return {"category": cat, "expect_yes_for": 0, "example": near_a[0]["name"]}
        if near_b and not near_a:
            return {"category": cat, "expect_yes_for": 1, "example": near_b[0]["name"]}
    return None
