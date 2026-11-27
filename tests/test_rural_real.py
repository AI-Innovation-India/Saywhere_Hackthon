"""Highway locating on REAL OpenStreetMap data (data/rural.json, Chengalpattu district).
Synthetic tests hid two real-world problems that these guard against:
  * NH32 is stored in broken pieces (e.g. the Palar bridge is unlabelled: a 912 m gap)
  * NH32 is a divided highway; a broken carriageway made the engine U-turn and double-count distance."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import rural  # noqa: E402
from app.rural import haversine  # noqa: E402

DATA = ROOT / "data" / "rural.json"
pytestmark = pytest.mark.skipif(not DATA.exists(), reason="real highway data not downloaded")

CHENGALPATTU = (12.6841, 79.9836)
MADURANTAKAM = (12.5082, 79.8882)


@pytest.fixture(scope="module")
def R():
    return rural.Rural(json.loads(DATA.read_text(encoding="utf-8")))


def top(text, R):
    r = rural.locate(text, R)
    assert r["candidates"], r
    c = r["candidates"][0]
    return r, (c["lat"], c["lon"]), c


def test_direction_of_travel_south(R):
    _, p, _ = top("left Chengalpattu 15 minutes ago by bike towards Trichy on GST road", R)
    assert p[0] < CHENGALPATTU[0]                                # went SOUTH, towards Trichy
    assert 6000 < haversine(p, CHENGALPATTU) < 14000             # ~11 km by road


def test_direction_of_travel_north(R):
    _, p, _ = top("left Chengalpattu 15 minutes ago by bike towards Chennai on GST road", R)
    assert p[0] > CHENGALPATTU[0]


def test_trip_without_road_number_reaches_madurantakam(R):
    _, p, _ = top("came from Chengalpattu 20 minutes back by car, going to Madurantakam", R)
    assert haversine(p, MADURANTAKAM) < 7000


def test_road_distance_not_inflated_by_broken_carriageway(R):
    import heapq
    ways = R.road_nodes("NH 32")
    adj = R._graph(ways)
    start, _ = R.project(ways, CHENGALPATTU)
    dist, pq = {start: 0.0}, [(0.0, start)]
    while pq:
        d, n = heapq.heappop(pq)
        if d > dist[n]:
            continue
        for m, w in adj[n]:
            if d + w < dist.get(m, 1e18):
                dist[m] = d + w
                heapq.heappush(pq, (d + w, m))
    near = min((n for n in dist if R.nodes[n][0] < 12.52), key=lambda n: haversine(R.nodes[n], MADURANTAKAM))
    straight = haversine(R.nodes[near], CHENGALPATTU)
    assert dist[near] < 1.5 * straight                            # was ~6x before the fix


def test_km_stone_town_is_still_ahead(R):
    _, p, _ = top("NH32 Chengalpattu 10 km stone, going to Trichy", R)
    assert p[0] > CHENGALPATTU[0]                                 # stone says Chengalpattu is ahead -> caller is north


def test_km_stone_madurantakam(R):
    _, p, c = top("NH32 Madurantakam 5 km stone, going to Trichy", R)
    assert haversine(p, MADURANTAKAM) < 7000 and c["radius_m"] <= 1000


def test_toll_plaza(R):
    _, p, c = top("GST road, just crossed Paranur toll", R)
    assert c["radius_m"] <= 500 and any("Paranur" in lm["name"] for lm in c["landmarks"])


def test_petrol_bunk_snaps_inside_trip_window(R):
    r, p, c = top("came from Chengalpattu 20 minutes back by car, going to Madurantakam, petrol bunk here", R)
    assert c["radius_m"] <= 300 and haversine(p, MADURANTAKAM) < 8000


def test_gst_road_name_covers_whole_highway(R):
    ways = R.road_nodes("gst")
    lats = [R.nodes[n][0] for w in ways for n in w if n in R.nodes]
    assert min(lats) < 12.55 < 12.9 < max(lats)                   # named "GST road" only near Chennai in OSM


def test_full_call_stranger_with_petrol_bunk_real_roads(R, monkeypatch):
    from app.dialog import Session, handle_turn
    from app.main import GZ
    monkeypatch.setattr(rural, "_R", R)
    s = Session()
    out = [handle_turn(s, t, GZ) for t in ["I left Chengalpattu 20 minutes ago by car, going to Madurantakam",
                                         "there is a petrol bunk here"]]
    assert out[-1]["state"] == "confirm", [o["say_en"] for o in out]
    first = (s.chosen["lat"], s.chosen["lon"])
    r = handle_turn(s, "no", GZ)                          # wrong bunk
    r = handle_turn(s, "the other petrol bunk", GZ)
    if r["state"] == "confirm":
        assert haversine((s.chosen["lat"], s.chosen["lon"]), first) > 80   # never the rejected one again
