"""Score SayWhere on REAL calls you recorded.

1. Stand at (or pick on Google Maps) 20 real spots in the demo zone. Note lat,lon.
2. Ask friends/family to describe each spot out loud as if calling 108, in their own words.
3. Put what the speech engine heard (or what they said) in bench/real_calls.csv:
       text,true_lat,true_lon,speaker
4. python bench/run_real.py
"""
import csv
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.extract import extract  # noqa: E402
from app.locate import Gazetteer, haversine, locate  # noqa: E402

gz = Gazetteer(ROOT / "data" / "gazetteer.json")
path = ROOT / "bench" / "real_calls.csv"
rows = list(csv.DictReader(open(path, encoding="utf-8")))
errs, top3 = [], []
for r in rows:
    res = locate(extract(r["text"], gz.names_for_extract()), gz)
    truth = (float(r["true_lat"]), float(r["true_lon"]))
    e = [haversine(truth, (c["lat"], c["lon"])) for c in res["candidates"]] or [99999]
    errs.append(e[0]); top3.append(min(e))
    print(f'{round(e[0]):>6} m  conf {res["confidence"]:.2f}  | {r["text"]}')
n = len(rows)
print(json.dumps({
    "calls": n,
    "top1_within_100m_pct": round(100 * sum(x <= 100 for x in errs) / n, 1),
    "top3_within_100m_pct": round(100 * sum(x <= 100 for x in top3) / n, 1),
    "median_error_m": round(statistics.median(errs)),
}, indent=2))
