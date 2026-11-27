"""Real transcripts: Dee dictated these caller lines into Wispr Flow (27 Nov 2026), pasted unedited.

Tamil-script speech-to-text output (Wispr Flow, and Sarvam on the phone line) must work, including
its mistakes: Wispr heard "Madurantakam" as "வருந்தானகம்".
"""
import json
import os

import pytest

from app import rural
from app.dialog import Session, handle_turn
from app.locate import haversine
from app.main import GZ
from app.translit import caller_text

TOWN = "அண்ணா, சீக்கிரம் வாங்க. இங்க bike accident ஆயிடுச்சு. முருகன் கோவில் பக்கத்துல, opposite சூர்யா medical இருக்கு."
FAINT = "ஒருத்தர் மயக்கம் போட்டு விழுந்துட்டாங்க. பேரு தெரியல. ஒரு பெரிய school கிட்ட bus stop இருக்கு."
HIGHWAY = "நான் GST road-ல car-ல போயிட்டு இருக்கேன். செங்கல்பட்டு விட்டு ஒரு... ஒரு twenty minutes ஆச்சு. வருந்தானகம் போகுது."
STONE_MISHEARD = "இங்க ஒரு கல் இருக்கு. வருந்தானகம் பன்னெண்டுன்னு போட்டிருக்கு."
CORRECTION = "நான் பல்லாவரம் bus stop கிட்ட இருக்கேன். இல்ல, இல்ல. அது இல்ல. Petrol bunk பக்கத்துல இருக்கேன்."
CHENGALPATTU, MADURANTAKAM = (12.684, 79.984), (12.508, 79.888)
DATA = os.path.join(os.path.dirname(__file__), "..", "data", "rural.json")


def test_tamil_script_becomes_tanglish():
    t = caller_text(TOWN)
    assert "murugan temple" in t and "surya medical" in t and "opposite" in t
    assert "sengalpattu vittu" in caller_text(HIGHWAY) and "20 minutes" in caller_text(HIGHWAY)
    assert "12" in caller_text(STONE_MISHEARD)                          # பன்னெண்டுன்னு = 12


def test_correction_keeps_only_what_came_after():
    t = caller_text(CORRECTION)
    assert "pallavaram" not in t.lower() and "petrol bunk" in t.lower()


def test_town_call_reads_back_surya_medical():
    s = Session()
    r = handle_turn(s, TOWN, GZ)
    assert r["state"] == "confirm" and "Surya" in r["say_en"]


def test_no_name_call_does_not_ask_about_the_school_already_said():
    r = handle_turn(Session(), FAINT, GZ)
    assert "is there a school" not in r["say_en"].lower()      # "which school? tell me its name" is fine


@pytest.fixture
def real_roads(monkeypatch):
    if not os.path.exists(DATA):
        pytest.skip("no rural data")
    monkeypatch.setattr(rural, "_R", rural.Rural(json.load(open(DATA))))


def _between(pt):
    """South of Chengalpattu and north of Madurantakam: the stretch the caller is driving."""
    return MADURANTAKAM[0] - 0.01 < pt[0] < CHENGALPATTU[0] + 0.01


def test_misheard_destination_is_asked_again_never_guessed(real_roads):
    s = Session()
    r = handle_turn(s, HIGHWAY, GZ)
    assert r["state"] != "confirm" and "town" in r["say_en"].lower()


def test_highway_petrol_bunk_lands_on_the_right_stretch(real_roads):
    s = Session()
    for t in [HIGHWAY, "மதுராந்தகம்", "Petrol bunk பக்கத்துல இருக்கேன்"]:
        r = handle_turn(s, t, GZ)
    assert r["state"] == "confirm"
    assert _between((s.chosen["lat"], s.chosen["lon"]))


def test_stone_town_misheard_is_read_again_then_placed_correctly(real_roads):
    s = Session()
    for t in [HIGHWAY, "மதுராந்தகம்", STONE_MISHEARD]:
        r = handle_turn(s, t, GZ)
    assert "stone" in r["say_en"].lower() and r["state"] != "confirm"
    r = handle_turn(s, "மதுராந்தகம்", GZ)
    assert r["state"] == "confirm"
    pt = (s.chosen["lat"], s.chosen["lon"])
    assert _between(pt) and abs(haversine(pt, MADURANTAKAM) - 12000) < 4000
