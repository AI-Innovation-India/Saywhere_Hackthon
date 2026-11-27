"""Convert raw Overpass rows (name|category|religion|brand|lat|lon joined by ~)
into data/gazetteer.json used by the SayWhere engine.

Usage:
    python tools/build_gazetteer.py data/raw_pallavaram_chromepet.txt data/gazetteer.json
"""
import json
import sys
from pathlib import Path

# OSM tag -> SayWhere category
CAT_MAP = {
    "fuel": "fuel", "school": "school", "college": "college", "hospital": "hospital",
    "clinic": "clinic", "bank": "bank", "pharmacy": "pharmacy", "police": "police",
    "post_office": "post_office", "bus_station": "bus_station", "bus_stop": "bus_stop",
    "railway_station": "railway_station", "cinema": "cinema", "supermarket": "supermarket",
    "bakery": "bakery", "marketplace": "market", "mall": "mall",
}

# Tamil-script words -> romanised aliases, so spoken Tanglish can match Tamil OSM names
TA_ALIASES = {
    "விநாயகர்": "vinayagar pillaiyar ganesh", "பிள்ளையார்": "pillaiyar vinayagar",
    "கணபதி": "ganapathi vinayagar pillaiyar", "அம்மன்": "amman", "முருகன்": "murugan",
    "பெருமாள்": "perumal", "ஆலயம்": "temple kovil", "கோவில்": "kovil temple",
    "மெடிக்கல்ஸ்": "medicals medical", "மருத்துவமனை": "hospital", "காவல்": "police",
    "நிலையம்": "station", "பல்லாவரம்": "pallavaram", "ரேணுகா": "renuka",
    "மங்கள": "mangala", "சித்தி": "siddhi", "சுந்தர": "sundara", "பாவா": "bava",
    "பாப்புலர்": "popular", "சுபிக்ஷா": "subiksha",
}


def category_of(tag: str, religion: str) -> str:
    if tag == "place_of_worship":
        return {"christian": "church", "muslim": "mosque"}.get(religion, "temple")
    return CAT_MAP.get(tag, tag)


def roman_aliases(name: str) -> str:
    out = []
    for ta, rom in TA_ALIASES.items():
        if ta in name:
            out.append(rom)
    return " ".join(out)


def main(src: str, dst: str) -> None:
    raw = Path(src).read_text(encoding="utf-8").strip()
    pois, seen = [], set()
    for row in raw.split("~"):
        parts = row.split("|")
        if len(parts) < 6:
            continue
        name, tag, religion, brand, lat, lon = parts[:6]
        if not lat or not lon:
            continue
        cat = category_of(tag, religion)
        key = (name.lower(), cat, round(float(lat), 4), round(float(lon), 4))
        if key in seen:
            continue
        seen.add(key)
        pois.append({
            "id": len(pois),
            "name": name.strip(),
            "category": cat,
            "brand": brand.strip(),
            "alias": roman_aliases(name),
            "lat": float(lat),
            "lon": float(lon),
        })
    Path(dst).write_text(json.dumps(pois, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {len(pois)} POIs to {dst}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
