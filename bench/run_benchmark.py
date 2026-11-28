"""SayWhere accuracy benchmark (synthetic, reproducible).

For N random true caller positions in the demo zone we:
  1. pick 1-3 real named landmarks within 150 m (what a caller would actually see),
  2. write a Tanglish / Hinglish / English description like a panicked caller would say it,
  3. corrupt it like a speech recogniser would (misspelt names, dropped names),
  4. run SayWhere and measure the error in metres.
We also simulate the one clarifying question the system asks when unsure, answered truthfully.

Honest caveat: descriptions are generated from the same map the engine searches, so this measures
the reasoning engine, not real-world map coverage. Run tests/real_calls.csv for recorded calls.

Usage:  python bench/run_benchmark.py --n 300 --seed 7
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import lexicon as L  # noqa: E402
from app.extract import extract  # noqa: E402
from app.locate import Gazetteer, discriminating_question, haversine, locate  # noqa: E402

SPOKEN_CAT = {
    "temple": ["kovil", "temple", "koil"], "church": ["church"], "mosque": ["masjid", "mosque"],
    "fuel": ["petrol bunk", "bunk", "petrol pump"], "school": ["school"], "college": ["college"],
    "hospital": ["hospital", "aspatri"], "clinic": ["clinic"], "bank": ["bank"],
    "pharmacy": ["medical", "medical shop", "pharmacy"], "bus_stop": ["bus stop", "stop"],
    "bus_station": ["bus stand"], "railway_station": ["railway station", "station"],
    "police": ["police station"], "cinema": ["theatre"], "supermarket": ["supermarket", "stores"],
    "bakery": ["bakery"], "post_office": ["post office"],
}
REL_SPOKEN = {
    "tanglish": {"opposite": ["ethirla", "opposite"], "near": ["pakkathula", "kitta"], "next_to": ["aduthu", "pakkathula"]},
    "hinglish": {"opposite": ["ke samne", "samne"], "near": ["ke paas", "paas"], "next_to": ["ke bagal mein", "bagal"]},
    "english": {"opposite": ["opposite"], "near": ["near"], "next_to": ["next to", "beside"]},
}
OPENERS = {
    "tanglish": ["Accident aayiduchu, ", "Amma mayangi vizhundhutanga, ", "Seekiram vaanga, ", ""],
    "hinglish": ["Accident ho gaya, ", "Jaldi aaiye, ", "Meri wife ko delivery pain hai, ", ""],
    "english": ["There is an accident, ", "Please come fast, ", "My father collapsed, ", ""],
}


def asr_noise(word: str, rng: random.Random) -> str:
    """Simulate a recogniser mangling a name: drop/duplicate/swap one letter."""
    if len(word) < 5:
        return word
    i = rng.randrange(1, len(word) - 1)
    op = rng.choice(["drop", "dup", "swap"])
    if op == "drop":
        return word[:i] + word[i + 1:]
    if op == "dup":
        return word[:i] + word[i] + word[i:]
    return word[:i - 1] + word[i] + word[i - 1] + word[i + 1:]


def spoken_name(p: dict, rng: random.Random, noise: float, drop: float) -> str:
    cat = rng.choice(SPOKEN_CAT.get(p["category"], [p["category"]]))
    core = p["core"] or (p.get("brand") or "").lower()
    if not core or rng.random() < drop or p["category"] == "bus_stop" and rng.random() < 0.0:
        return cat if p["category"] != "bus_stop" else (core + " bus stop" if core else "bus stop")
    words = core.split()[:3]
    words = [asr_noise(w, rng) if rng.random() < noise else w for w in words]
    name = " ".join(words)
    return name if p["category"] == "bus_stop" and "stop" in cat else f"{name} {cat}"


def make_case(gz: Gazetteer, rng: random.Random, noise: float, drop: float):
    named = [p for p in gz.pois if p["core"]]
    for _ in range(200):
        a = rng.choice(named)
        # caller stands 10-40 m from landmark A in a random direction
        dlat = rng.uniform(-35, 35) / 111_000
        dlon = rng.uniform(-35, 35) / 108_000
        truth = (a["lat"] + dlat, a["lon"] + dlon)
        nearby = [p for p in named if p is not a and haversine(truth, (p["lat"], p["lon"])) < 150
                  and p["core"] != a["core"]]
        k = rng.choice([1, 2, 2, 3])
        if len(nearby) < k - 1:
            continue
        lms = [a] + rng.sample(nearby, k - 1)
        style = rng.choice(list(REL_SPOKEN))
        parts = []
        for p in lms:
            d = haversine(truth, (p["lat"], p["lon"]))
            rel = "opposite" if d < 45 and rng.random() < 0.5 else ("next_to" if d < 45 else "near")
            rw = rng.choice(REL_SPOKEN[style][rel])
            nm = spoken_name(p, rng, noise, drop)
            parts.append(f"{rw} {nm}" if style == "english" else f"{nm} {rw}")
        text = rng.choice(OPENERS[style]) + ", ".join(parts)
        return {"truth": truth, "text": text, "style": style, "landmarks": [p["name"] for p in lms]}
    return None


def answer_disc(q: dict, truth, gz: Gazetteer) -> str:
    near = [p for p in gz.pois if p["category"] == q["category"] and haversine(truth, (p["lat"], p["lon"])) < 150]
    return "yes" if near else "no"


def run(n: int, seed: int, noise: float, drop: float, out_csv: Path | None, city: str = "chennai", gazetteer_path: Path | None = None) -> dict:
    if gazetteer_path is not None:
        gz = Gazetteer(gazetteer_path, lazy_cities=False)
    else:
        gz = Gazetteer(ROOT / "data" / "gazetteer.json")
    if city != "all":
        gz = gz.for_city(city)          # one city at a time, exactly as a live call searches
    names = gz.names_for_extract()
    rng = random.Random(seed)
    rows = []
    while len(rows) < n:
        case = make_case(gz, rng, noise, drop)
        if not case:
            continue
        ex = extract(case["text"], names, use_llm=False)
        res = locate(ex, gz)
        truth = case["truth"]
        if not res["candidates"]:
            rows.append({**case, "err1": 99999, "err3": 99999, "conf": 0, "auto": False, "err_final": 99999, "asked": 0, "err_rb": 99999})
            continue
        errs = [haversine(truth, (c["lat"], c["lon"])) for c in res["candidates"]]
        auto = res["status"] == "confident"
        final, asked = errs[0], 0
        if not auto:
            q = discriminating_question(res, gz)
            if q:
                asked = 1
                ans = answer_disc(q, truth, gz)
                idx = q["expect_yes_for"] if ans == "yes" else 1 - q["expect_yes_for"]
                final = errs[min(idx, len(errs) - 1)]
        # read-back: if the pin is wrong the caller says "no" and we move to the next guess
        after_rb = final
        if final > 100 and len(errs) > 1:
            nxt = [e for e in errs if e != final]
            after_rb = nxt[0] if nxt else final
        rows.append({**case, "err1": errs[0], "err3": min(errs), "conf": res["confidence"],
                     "auto": auto, "err_final": final, "asked": asked, "err_rb": after_rb})

    def pct(xs):
        return round(100 * sum(xs) / len(xs), 1) if xs else 0.0

    # baseline: what 108 has today for a keypad caller ~ a coarse area (tower) centre
    base = [haversine(r["truth"], gz.centre()) for r in rows]
    auto_rows = [r for r in rows if r["auto"]]
    report = {
        "cases": len(rows),
        "top1_within_100m_pct": pct([r["err1"] <= 100 for r in rows]),
        "top3_within_100m_pct": pct([r["err3"] <= 100 for r in rows]),
        "after_one_question_within_100m_pct": pct([r["err_final"] <= 100 for r in rows]),
        "after_readback_correction_within_100m_pct": pct([r["err_rb"] <= 100 for r in rows]),
        "median_error_m": round(statistics.median(r["err_final"] for r in rows)),
        "never_located_pct": pct([r["err1"] >= 99999 for r in rows]),
        "auto_confident_pct": pct([r["auto"] for r in rows]),
        "wrong_when_confident_pct": pct([r["err1"] > 150 for r in auto_rows]),
        "asked_one_question_pct": pct([r["asked"] == 1 for r in rows]),
        "baseline_area_only_median_error_m": round(statistics.median(base)),
        "city": city, "places_in_city": len(gz.pois),
        "settings": {"seed": seed, "asr_noise": noise, "name_dropped": drop},
    }
    by_style = {}
    for st in REL_SPOKEN:
        rs = [r for r in rows if r["style"] == st]
        by_style[st] = {"n": len(rs), "within_100m_pct": pct([r["err_final"] <= 100 for r in rs])}
    report["by_language_style"] = by_style
    if out_csv:
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["style", "text", "true_lat", "true_lon", "err_top1_m", "err_final_m", "confidence", "auto", "asked"])
            for r in rows:
                w.writerow([r["style"], r["text"], f'{r["truth"][0]:.5f}', f'{r["truth"][1]:.5f}',
                            round(r["err1"]), round(r["err_final"]), r["conf"], r["auto"], r["asked"]])
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--noise", type=float, default=0.3, help="chance each name word is misheard")
    ap.add_argument("--drop", type=float, default=0.15, help="chance caller says only the category")
    ap.add_argument("--csv", default=str(ROOT / "bench" / "results.csv"))
    ap.add_argument("--city", default="chennai", choices=["chennai", "bengaluru", "all"],
                    help="which city's landmarks (a live call searches one city)")
    ap.add_argument("--gazetteer", default="", help="optional path to a specific gazetteer JSON/JSON.GZ")
    ap.add_argument("--report", default="", help="also save the summary as JSON here")
    a = ap.parse_args()
    gz_path = Path(a.gazetteer) if a.gazetteer else None
    rep = run(a.n, a.seed, a.noise, a.drop, Path(a.csv), a.city, gz_path)
    print(json.dumps(rep, indent=2))
    if a.report:
        Path(a.report).write_text(json.dumps(rep, indent=2), encoding="utf-8")
