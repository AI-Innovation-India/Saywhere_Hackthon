"""Dee's technical test cases: live guess, passer-by calls, duplicate callers, outside coverage, hospitals."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app import incidents  # noqa: E402
from app.dialog import Session, handle_turn, rural_clues  # noqa: E402
from app.main import GZ, app  # noqa: E402

client = TestClient(app)


def confirm_call(lines):
    s = Session()
    r = None
    for t in lines:
        r = handle_turn(s, t, GZ)
        if r["state"] == "disc":
            r = handle_turn(s, "yes", GZ)
        if r["state"] == "confirm":
            r = handle_turn(s, "yes", GZ)
            break
    return s, r


# 0. location while the caller is still talking
def test_live_guess_from_half_a_sentence():
    j = client.post("/api/peek", json={"text": "Pallavaram bus stand pakkathula"}).json()
    assert j["candidates"], j
    assert j["server_ms"] < 500


def test_live_guess_never_changes_the_call():
    s = Session()
    client.post("/api/peek", json={"text": "Pallavaram bus stand"})
    assert s.state == "listening" and not s.location_text


# 1. passer-by: saw someone fall, rode on, called later
def test_passer_by_is_flagged_and_read_back_differently():
    incidents.reset_incidents()
    s = Session()
    r = handle_turn(s, "I saw one man fell down near Pallavaram bus stand, I am now 2 km ahead", GZ)
    assert s.witness
    while r["state"] in ("disc",):
        r = handle_turn(s, "yes", GZ)
    if r["state"] == "confirm":
        assert "person who needs help" in r["say_en"]
        r = handle_turn(s, "yes", GZ)
        assert r["state"] == "confirmed"
        assert "PASSER-BY" in r["sms"]
        assert "stay with the person" in r["say_en"]


def test_tanglish_passer_by():
    s = Session()
    handle_turn(s, "oru aalu vizhundhutaru nu paathen, naan anga illa", GZ)
    assert s.witness


# 2. second caller for the same incident
def test_second_caller_is_linked_not_dispatched_again():
    incidents.reset_incidents()
    s1, r1 = confirm_call(["accident Pallavaram bus stand pakkathula kovil"])
    assert r1["state"] == "confirmed" and r1["incident"]["duplicate"] is False
    s2, r2 = confirm_call(["accident Pallavaram bus stand pakkathula kovil"])
    assert r2["state"] == "confirmed"
    assert r2["incident"]["duplicate"] is True and r2["incident"]["id"] == r1["incident"]["id"]
    assert "already on its way" in r2["say_en"]
    assert "SAME AS INCIDENT" in r2["sms"]


def test_far_apart_incidents_stay_separate():
    incidents.reset_incidents()
    a = incidents.match_or_create(12.968, 80.150, "road accident", "a")
    b = incidents.match_or_create(12.950, 80.140, "road accident", "b")
    assert not b["duplicate"] and a["incident"]["id"] != b["incident"]["id"]


def test_old_incident_is_not_reused():
    incidents.reset_incidents()
    incidents.match_or_create(12.968, 80.150, "road accident", "a", now=1000)
    b = incidents.match_or_create(12.968, 80.150, "road accident", "b", now=1000 + 60 * 60)
    assert not b["duplicate"]


def test_more_casualties_flagged():
    s = Session()
    handle_turn(s, "bus accident, many people injured near Pallavaram bus stand", GZ)
    assert s.casualties


# 3. outside the city map
def test_highway_and_km_stone_clues():
    c = rural_clues("NH 32 la 45 km stone pakkathula, Kovalam village")
    assert c["highway"] == "NH 32" and c["km"] == 45 and c["places"]


def test_rural_call_asks_for_village_and_km_stone_then_hands_off_with_clues(monkeypatch):
    from app import rural as _ru
    monkeypatch.setattr(_ru, "get", lambda: None)   # fallback path: no highway data loaded
    s = Session()
    r = handle_turn(s, "accident on NH 32 near Thiruporur toll", GZ)
    assert "kilometre stone" in r["say_en"]
    for t in ["40 km stone", "don't know"]:
        r = handle_turn(s, t, GZ)
    assert r["state"] == "handoff"
    assert r["handoff"]["clues"]["highway"] == "NH 32" and r["handoff"]["clues"]["km"] == 40


# 4. hospitals by need
H = [incidents.classify(h) for h in [
    {"name": "Near Clinic", "lat": 12.9600, "lon": 80.1500, "amenity": "clinic"},
    {"name": "City Multispeciality Hospital", "lat": 12.9650, "lon": 80.1500, "amenity": "hospital", "emergency": "yes", "opening_hours": "24/7"},
    {"name": "Sri Maternity Hospital", "lat": 12.9700, "lon": 80.1500, "amenity": "hospital", "healthcare:speciality": "gynaecology;obstetrics"},
]]


def test_pregnancy_goes_to_maternity_even_if_farther():
    h = incidents.choose_hospital(12.9600, 80.1500, "pregnancy / labour", H)
    assert h["name"] == "Sri Maternity Hospital"


def test_accident_goes_to_24x7_emergency_not_clinic():
    h = incidents.choose_hospital(12.9600, 80.1500, "road accident", H)
    assert h["name"] == "City Multispeciality Hospital"


def test_guessed_capability_is_flagged_for_a_phone_call():
    pool = [incidents.classify({"name": "Lakshmi Women's Hospital", "lat": 12.96, "lon": 80.15, "amenity": "hospital"})]
    h = incidents.choose_hospital(12.96, 80.15, "pregnancy / labour", pool)
    assert not h["verified_match"] and "phone" in h["note"]


def test_confirmed_call_names_a_hospital():
    incidents.reset_incidents()
    _, r = confirm_call(["delivery pain, Pallavaram bus stand pakkathula kovil"])
    assert r["state"] == "confirmed" and r["hospital"] and r["hospital"]["name"]
