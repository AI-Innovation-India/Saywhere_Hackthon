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
    "clinic": "clinic", "bank": "bank", "atm": "bank", "pharmacy": "pharmacy", "chemist": "pharmacy",
    "police": "police", "post_office": "post_office", "bus_station": "bus_station", "bus_stop": "bus_stop",
    "railway_station": "railway_station", "station": "bus_station",
    "cinema": "cinema", "supermarket": "supermarket", "convenience": "supermarket",
    "grocery": "supermarket", "general": "supermarket", "department_store": "textile",
    "bakery": "bakery", "pastry": "bakery", "confectionery": "bakery",
    "marketplace": "market", "market": "market", "mall": "mall", "shopping_centre": "mall",
    "clothes": "textile", "fabric": "textile", "saree": "textile", "boutique": "textile",
    "fashion": "textile", "apparel": "textile", "tailor": "textile", "textile": "textile",
    "jewelry": "jewellery", "jewellery": "jewellery",
    "temple": "temple", "church": "church", "mosque": "mosque",
    "restaurant": "restaurant", "fast_food": "restaurant", "cafe": "cafe",
    "hotel": "hotel", "attraction": "attraction", "park": "park", "company": "office", "office": "office",
    "shop": "shop",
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


def category_of(tag: str, religion: str, name: str = "", brand: str = "") -> str:
    if tag == "place_of_worship":
        return {"christian": "church", "muslim": "mosque"}.get(religion, "temple")
    text = f"{name} {brand}".lower()
    if any(w in text for w in ("silks", "textiles", "textile", "sarees", "saree", "fabrics", "garments", "fashion", "boutique", "tailor")):
        return "textile"
    if any(w in text for w in ("jewellers", "jewellery", "jewels", "jewel", "swarna", "gold", "diamond", "alukkas", "thangamayil")):
        return "jewellery"
    if "mahal" in text and any(w in text for w in ("pothys", "jewel", "swarna", "gold")):
        return "jewellery"
    cat = CAT_MAP.get(tag, "shop")
    if cat == "shop":
        if any(w in text for w in ("temple", "kovil", "koil", "amman", "vinayagar", "pillaiyar", "murugan", "perumal", "shiva", "hanuman", "ganesha", "ayyappan", "கோவில்")):
            return "temple"
        if any(w in text for w in ("church", "chapel", "cathedral", "parish")):
            return "church"
        if any(w in text for w in ("mosque", "masjid", "dargah", "jumma")):
            return "mosque"
        if any(w in text for w in ("supermarket", "super market", "hypermarket", "mart")):
            return "supermarket"
        if any(w in text for w in ("bakery", "bakes", "sweets", "cakes")):
            return "bakery"
        if any(w in text for w in ("pharmacy", "medicals", "medical", "chemist")):
            return "pharmacy"
    return cat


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
