"""Find where the caller is, from landmark mentions.

Idea: every mention ("opposite Indian Oil bunk") is a soft constraint on the caller's position X.
For each combination of candidate landmarks (one per mention) we place X at their weighted centre
and score how well every landmark sits within its relation's expected distance of X.
Many temples / many bunks is fine: only the right combination has them all close together.
"""
from __future__ import annotations

import itertools
import json
import math
from dataclasses import dataclass
from pathlib import Path

from rapidfuzz import fuzz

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


class Gazetteer:
    def __init__(self, path: str | Path | None = None, pois: list | None = None, city: str | None = None):
        self.pois = pois if pois is not None else json.loads(Path(path).read_text(encoding="utf-8"))
        self.city = city
        self._cities: dict = {}
        for p in self.pois:
            if "core" not in p:
                p["core"] = core_name(p["name"])
                p["match_text"] = " ".join(x for x in [p["core"], p.get("alias", ""), p.get("brand", "").lower()] if x)
                p["pkey"] = phonetic(p["name"])
                p["city"] = L.city_of(p["lat"], p["lon"])

    def name_count(self, name: str) -> int:
        """How many places in this map carry this name ("HDFC Bank" -> 40 in central Bengaluru)."""
        if not hasattr(self, "_name_counts"):
            from collections import Counter
            self._name_counts = Counter(p["name"].lower() for p in self.pois)
        return self._name_counts.get((name or "").lower(), 0)

    def for_city(self, city: str) -> "Gazetteer":
        """The landmarks of one city only (cached). Unknown city -> everything."""
        if self.city or city not in L.CITY_CENTRES:
            return self
        if city not in self._cities:
            self._cities[city] = Gazetteer(pois=[p for p in self.pois if p["city"] == city], city=city)
        return self._cities[city]

    def names_for_extract(self):
        return [(p["core"], p["category"]) for p in self.pois if p["core"]]

    def centre(self, city: str | None = None):
        """Where the map opens: the active city's centre (not the average of every city's landmarks)."""
        return L.CITY_CENTRES.get(city or self.city or "chennai", L.CITY_CENTRES["chennai"])

    def places_near(self, centre, radius_m=2500) -> int:
        """How many of our landmarks lie near a point: 0 means we have no map data for that area."""
        key = (round(centre[0], 4), round(centre[1], 4), radius_m)
        cache = self.__dict__.setdefault("_near_cache", {})
        if key not in cache:
            cache[key] = sum(1 for p in self.pois if haversine((p["lat"], p["lon"]), centre) < radius_m)
        return cache[key]

    def candidates_for(self, m: Mention, area_centre=None, area_radius=3000, k=12):
        out = []
        for p in self.pois:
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
            if m.name:
                sim = name_similarity(m.name, p)
            else:
                sim = 0.6                # caller only said "petrol bunk": every bunk equally likely
            out.append((c * sim, p))
        out.sort(key=lambda x: -x[0])
        return out[:k]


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
        cl = gz.candidates_for(m, area_centre)
        if not cl and area_centre:              # area guess may be wrong; retry without it
            cl = gz.candidates_for(m, None)
            # ...but a NAMED place we only have in another area ("Chennai Silks" said in Velachery, ours is in
            # Chromepet, 9 km away) is not this one: our map just lacks it. Never pin the far one.
            if m.name and cl and all(haversine(area_centre, (p["lat"], p["lon"])) > 4000 for _, p in cl[:3]):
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
    # merge results whose positions are within 80 m (same place, different duplicate POIs)
    merged = []
    for r in results:
        if len(merged) >= 6:
            break
        if all(haversine((r[1], r[2]), (m[1], m[2])) > 80 for m in merged):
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
