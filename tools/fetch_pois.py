"""Download landmarks for any area of India from OpenStreetMap (run on your own laptop).

Usage:
    python tools/fetch_pois.py --bbox 12.940,80.130,12.985,80.165 --out data/raw_myarea.txt
    python tools/build_gazetteer.py data/raw_myarea.txt data/gazetteer.json

bbox = south,west,north,east (get it from https://bboxfinder.com).
"""
import argparse
import urllib.parse
import urllib.request
import json

QUERY = """[out:json][timeout:90];(
nwr[amenity~"^(fuel|place_of_worship|school|hospital|clinic|bank|pharmacy|police|post_office|bus_station|college|cinema|marketplace)$"]({b});
nwr[shop~"^(supermarket|bakery|mall)$"]({b});
nwr[highway=bus_stop]({b});
nwr[railway=station]({b});
);out center tags;"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    data = urllib.parse.urlencode({"data": QUERY.format(b=a.bbox)}).encode()
    req = urllib.request.Request("https://overpass-api.de/api/interpreter", data=data,
                                 headers={"User-Agent": "SayWhere-hackathon/1.0"})
    js = json.load(urllib.request.urlopen(req, timeout=120))
    rows = []
    for e in js["elements"]:
        t = e.get("tags", {})
        lat = e.get("lat") or (e.get("center") or {}).get("lat")
        lon = e.get("lon") or (e.get("center") or {}).get("lon")
        if lat is None:
            continue
        cat = t.get("amenity") or t.get("shop") or ("bus_stop" if t.get("highway") else "") \
            or ("railway_station" if t.get("railway") else "")
        name = (t.get("name") or t.get("name:en") or "").replace("|", " ").replace("~", " ")
        brand = (t.get("brand") or "").replace("|", " ").replace("~", " ")
        rows.append("|".join([name, cat, t.get("religion", ""), brand, f"{lat:.5f}", f"{lon:.5f}"]))
    open(a.out, "w", encoding="utf-8").write("~".join(rows))
    print(f"saved {len(rows)} landmarks to {a.out}")


if __name__ == "__main__":
    main()
