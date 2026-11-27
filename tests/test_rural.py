"""Rural / highway locating on a synthetic NH: every expected answer is known exactly."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import rural  # noqa: E402
from app.rural import Rural, haversine, locate, parse  # noqa: E402

# NH 32 runs straight north-south at lon 79.95 from lat 12.30 to 12.95, a node every ~500 m
LATS = [round(12.30 + i * 0.0045, 5) for i in range(int((12.95 - 12.30) / 0.0045) + 1)]
NODES = {str(i): [la, 79.95] for i, la in enumerate(LATS)}
NODES.update({"x1": [12.80, 80.02], "x2": [12.80, 80.10]})          # an unrelated side road
bridge_i = min(range(len(LATS)), key=lambda i: abs(LATS[i] - 12.62))
DATA = {
    "nodes": NODES,
    "roads": [{"ref": "NH 32", "old": "NH 45", "name": "Grand Southern Trunk Road", "h": "trunk",
               "nd": [str(i) for i in range(bridge_i)]},
              {"ref": "NH 32", "old": "NH 45", "name": "Grand Southern Trunk Road", "h": "trunk", "br": "Palar bridge",
               "nd": [str(i) for i in range(bridge_i - 1, bridge_i + 2)]},
              {"ref": "NH 32", "old": "NH 45", "name": "Grand Southern Trunk Road", "h": "trunk",
               "nd": [str(i) for i in range(bridge_i + 1, len(LATS))]},
              {"ref": "SH 58", "old": "", "name": "Other road", "h": "primary", "nd": ["x1", "x2"]}],
    "places": [{"n": "Chengalpattu", "en": "", "ta": "செங்கல்பட்டு", "alt": "", "k": "town", "lat": 12.70, "lon": 79.954},
               {"n": "Padalam", "en": "", "ta": "", "alt": "", "k": "village", "lat": 12.49, "lon": 79.952},
               {"n": "Padalam", "en": "", "ta": "", "alt": "", "k": "hamlet", "lat": 12.85, "lon": 80.06},  # same name elsewhere
               {"n": "Kalavai", "en": "", "ta": "", "alt": "", "k": "village", "lat": 12.40, "lon": 79.947},
               {"n": "Velachery", "en": "", "ta": "", "alt": "", "k": "suburb", "lat": 12.98, "lon": 80.22}],
    "tolls": [{"n": "Paranur Toll Plaza", "lat": 12.735, "lon": 79.95}],
    "stones": [],
    "fuel": [{"n": "Indian Oil", "lat": 12.567, "lon": 79.9503}, {"n": "HP", "lat": 12.47, "lon": 79.9502}],
    "rail": [],
}
R = Rural(DATA)


def near(c, lat, tol_m):
    return haversine((c["lat"], c["lon"]), (lat, 79.95)) <= tol_m


def test_km_stone_on_named_highway():
    r = locate("NH 32, Chengalpattu 23 km stone", R)
    assert r["candidates"] and near(r["candidates"][0], 12.70 - 23 / 111.0, 1500)


def test_km_stone_plus_village_is_confident():
    r = locate("NH 32 la Chengalpattu 21 km nu kallu, Padalam village pakkathula", R)
    assert r["status"] == "ok", r
    assert near(r["candidates"][0], 12.51, 2500)


def test_old_highway_number_still_works():
    assert locate("NH 45 Chengalpattu 23 km", R)["candidates"]


def test_road_alias_gst():
    assert R.road_nodes("gst")


def test_village_name_shared_by_two_places_is_resolved_by_the_road():
    r = locate("on NH 32 near Padalam village", R)
    assert near(r["candidates"][0], 12.49, 1500)       # the Padalam ON the highway, not the hamlet 12 km away


def test_stranger_no_landmarks_dead_reckoning():
    # 20 min by bike (~15 km) south from Chengalpattu towards Trichy
    r = locate("I left Chengalpattu 20 minutes ago by bike going towards Trichy on NH 32", R)
    c = r["candidates"][0]
    assert near(c, 12.70 - 15 / 111.0, 5000)
    assert c["lat"] < 12.70                            # went the right way (south), not north


def test_road_inferred_from_two_towns_without_highway_number():
    r = locate("came from Chengalpattu half an hour back by car, going to Kalavai", R)
    assert r["road_found"] and r["candidates"]


def test_dead_reckoning_plus_petrol_bunk_snaps_to_the_bunk():
    r = locate("left Chengalpattu 20 minutes back on bike towards Trichy, NH 32, there is a petrol bunk here", R)
    c = r["candidates"][0]
    assert abs(c["lat"] - 12.567) < 0.002 and c["radius_m"] <= 600


def test_tanglish_trip_with_bridge():
    r = locate("Chengalpattu la irundhu 7 nimisham bike la vandhen, Trichy ku poren, NH 32, oru palam pakkathula", R)
    assert r["candidates"] and abs(r["candidates"][0]["lat"] - LATS[bridge_i]) < 0.01


def test_toll_then_minutes():
    r = locate("GST road, crossed Paranur toll, accident here", R)
    assert r["candidates"] and near(r["candidates"][0], 12.735, 800)


def test_city_suburb_without_landmark_gives_area():
    r = locate("some need to velachery", R)
    assert r["candidates"] and r["candidates"][0]["radius_m"] >= 1000


def test_nothing_useful():
    assert locate("please come fast", R)["status"] == "none"


def test_describe_in_three_languages():
    c = locate("NH 32 Chengalpattu 23 km, Padalam village", R)["candidates"][0]
    assert "23 km before Chengalpattu" in rural.describe(c, "en")
    assert "கிலோமீட்டர்" in rural.describe(c, "ta") and "किलोमीटर" in rural.describe(c, "hi")


def test_parse_minutes_forms():
    assert parse("arai mani neram")["minutes"] == 30
    assert parse("1 hour back")["minutes"] == 60
    assert parse("15 mins")["minutes"] == 15


# ---------------- full conversations through the dialog
from app.dialog import Session, handle_turn  # noqa: E402
from app.main import GZ  # noqa: E402


def talk(lines):
    rural._R = R
    s, out = Session(), []
    for t in lines:
        out.append(handle_turn(s, t, GZ))
    return s, out


def test_call_stranger_on_highway_gets_pinned_and_confirmed():
    s, out = talk(["accident, I don't know this place, only trees here",
                   "NH 32, going towards Trichy",
                   "left Chengalpattu 20 minutes ago on bike",
                   "there is a petrol bunk here",
                   "yes"])
    says = [o["say_en"] for o in out]
    assert out[-1]["state"] == "confirmed", says
    assert abs(s.chosen["lat"] - 12.567) < 0.003
    assert "HIGHWAY/RURAL PIN" in out[-1]["sms"]
    assert len(set(says)) == len(says)                 # never repeated a question


def test_call_km_stone_first_turn():
    s, out = talk(["NH 32 la Chengalpattu 21 km kallu, Padalam village pakkathula"])
    assert out[0]["state"] == "confirm" and "Chengalpattu" in out[0]["say_en"]


def test_call_only_vague_gets_honest_best_guess_not_silence():
    s, out = talk(["accident on NH 32", "don't know", "Chengalpattu la irundhu bike la vandhen", "nothing here", "no idea"])
    states = [o["state"] for o in out]
    assert "handoff" in states or "confirm" in states
    assert any("within about" in o["say_en"] for o in out) or out[-1]["state"] == "handoff"


def test_call_city_area_name():
    s, out = talk(["Velachery"])
    # Velachery is on the street map now (27 Nov): ask for a landmark there; off-map areas get the area read-back
    assert (out[0]["state"] == "confirm" and "area" in out[0]["say_en"]) or "Velachery" in out[0]["say_en"]


def test_call_no_road_number_only_towns_and_time():
    s, out = talk(["bike accident on highway, only trees and malai", "Trichy", "Chengalpattu, 20 nimisham, bike",
                   "petrol bunk irukku", "aama"])
    assert out[-1]["state"] == "confirmed", [o["say_en"] for o in out]
    assert abs(s.chosen["lat"] - 12.567) < 0.003


def test_call_too_little_info_goes_to_operator_not_a_fake_pin():
    s, out = talk(["bike accident on highway, only trees", "theriyala", "Chengalpattu", "no", "nothing"])
    assert out[-1]["state"] == "handoff"
    assert all("within about" not in o["say_en"] for o in out)


# ---------------- ideas from the ChatGPT / Gemini review
import datetime as _dt  # noqa: E402


def test_fastag_sms_time_gives_minutes():
    now = _dt.datetime(2026, 11, 24, 14, 32)
    p = rural.parse_trip("fastag sms says paid at paranur toll at 14:12", now=now)
    assert p["minutes"] == 20
    assert rural.parse_trip("upi paid 2.02 pm", now=now)["minutes"] == 30


def test_fastag_toll_becomes_trip_start():
    from zoneinfo import ZoneInfo
    now = _dt.datetime.now(ZoneInfo("Asia/Kolkata"))
    t = (now - _dt.timedelta(minutes=10)).strftime("%H:%M")
    r = locate(f"GST road towards Trichy, FASTag SMS Paranur toll {t}, car", R)
    c = r["candidates"][0]
    assert c["lat"] < 12.735 and abs(c["lat"] - (12.735 - 10 / 111.0)) < 0.06   # ~10 km south of the toll


def test_hectometre_stone():
    assert parse("Chengalpattu 23/4 km stone")["km"] == 23.4


def test_contradiction_is_detected_not_averaged():
    # km stone says ~12.49, travel time says ~12.65 (5 km after Chengalpattu): 18 km apart
    r = locate("NH 32 Chengalpattu 23 km stone, left Chengalpattu 7 minutes ago by bike towards Trichy", R)
    assert r["status"] == "conflict" and len(r["candidates"]) == 2


def test_call_with_contradiction_asks_to_recheck():
    s, out = talk(["NH 32 Chengalpattu 23 km stone, left Chengalpattu 7 minutes ago by bike towards Trichy"])
    assert "don't match" in out[0]["say_en"]


def test_carriageway_in_sms():
    s, out = talk(["left Chengalpattu 20 minutes back on bike towards Trichy, NH 32, petrol bunk here", "yes"])
    assert "CARRIAGEWAY: towards Trichy" in out[-1]["sms"]
