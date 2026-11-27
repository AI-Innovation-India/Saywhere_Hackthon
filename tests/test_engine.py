"""Run:  python -m pytest -q"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.dialog import Session, handle_turn, detect_lang  # noqa: E402
from app.extract import detect_yes_no, extract_rules  # noqa: E402
from app.locate import Gazetteer, haversine, locate  # noqa: E402

GZ = Gazetteer(ROOT / "data" / "gazetteer.json")


def where(text):
    ex = extract_rules(text, GZ.names_for_extract())
    return locate(ex, GZ)


def test_tanglish_extraction():
    ex = extract_rules("Appa fell down, Murugan kovil pakkathula, opposite Indian Oil bunk")
    got = [(m.category, m.name, m.relation) for m in ex.mentions]
    assert ("temple", "murugan", "near") in got
    assert ("fuel", "indian oil", "opposite") in got


def test_hinglish_extraction_and_area():
    ex = extract_rules("Accident ho gaya, Pammal bus stop ke paas, More supermarket samne")
    assert ex.area == "pammal"
    assert ex.emergency == "road accident"
    assert any(m.relation == "opposite" and m.category == "supermarket" for m in ex.mentions)


def test_tamil_script_relation():
    ex = extract_rules("முருகன் கோவில் பக்கத்தில்")
    assert ex.mentions and ex.mentions[0].category == "temple"


def test_yes_no_multilingual():
    for y in ["aama", "haan", "yes correct", "ஆமா", "sari"]:
        assert detect_yes_no(y) == "yes", y
    for n in ["illa", "nahi", "no", "இல்லை"]:
        assert detect_yes_no(n) == "no", n


def test_disambiguates_duplicate_banks():
    # two Canara/mosque combos don't exist, but there are 2 mosques: the bank picks the right one
    r = where("Jamia masjid pakkathula, Canara bank ethirla")
    top = r["candidates"][0]
    # the mosque is ~235 m from the bank, further than "near" usually means, so the stricter
    # evidence gate may ask one question first; the best guess must still be the right place
    assert haversine((top["lat"], top["lon"]), (12.96814, 80.14877)) < 150


def test_brand_abbreviation():
    r = where("HP petrol bunk pakkathula, St Francis church opposite")
    names = [lm["name"] for lm in r["candidates"][0]["landmarks"]]
    assert "HP" in names and "St. Francis Church" in names


def test_generic_only_is_never_confident():
    r = where("near a petrol bunk")
    assert r["status"] != "confident"


def test_language_detection():
    assert detect_lang("Murugan kovil pakkathula") == "ta"
    assert detect_lang("bus stop ke paas") == "hi"
    assert detect_lang("near the bus stop") == "en"


def test_full_call_with_wrong_guess_recovers():
    s = Session()
    handle_turn(s, "There was an accident, Indian Oil petrol bunk opposite, HDFC bank near", GZ)
    assert s.state == "confirm"
    handle_turn(s, "no", GZ)
    out = handle_turn(s, "Muthamizh Nagar bus stop is next to me", GZ)
    assert s.state == "confirm"
    out = handle_turn(s, "yes", GZ)
    assert out["state"] == "confirmed" and out["sms"]
    assert haversine((s.chosen["lat"], s.chosen["lon"]), (12.97178, 80.14154)) < 200


def test_clarifying_question_flow():
    s = Session()
    out = handle_turn(s, "Pillayar kovil pakkathula irukom", GZ)
    # two Pillayar Koils in different areas: asks which area (or reads back / asks one question)
    assert out["state"] in ("disc", "confirm") or "which pillayar" in out["say_en"].lower()
    assert out["lang"] == "ta"


def test_unknown_landmark_is_not_confident():
    # Kapaleeshwarar temple and Saravana Bhavan are not in the Pallavaram-Chromepet map
    from app.extract import extract
    from app.locate import locate
    ex = extract("Kapaleeshwarar kovil opposite, Saravana Bhavan near", GZ.names_for_extract(), use_llm=False)
    assert locate(ex, GZ)["status"] != "confident"


def test_two_good_landmarks_still_confident():
    from app.extract import extract
    from app.locate import locate
    ex = extract("Pammal bus stop ke paas, More supermarket samne", GZ.names_for_extract(), use_llm=False)
    assert locate(ex, GZ)["status"] == "confident"


def test_wrong_landmarks_are_ignored_not_trusted():
    # two off-map landmarks + two real ones: the pin must follow the two that agree
    from app.extract import extract
    from app.locate import locate, haversine
    t = "Kapaleeshwarar kovil opposite, Saravana Bhavan near, Pallavaram bus stand pakkathula, Janatha theatre ethirla"
    r = locate(extract(t, GZ.names_for_extract(), use_llm=False), GZ)
    top = r["candidates"][0]
    assert haversine((top["lat"], top["lon"]), (12.96978, 80.14936)) < 150   # Janatha Theatre
    assert r["status"] != "confident"                                       # clues disagreed: ask first


# ---- safety behaviours (24 Nov) ----
def _turn(s, text, conf=None):
    from app.dialog import handle_turn
    return handle_turn(s, text, GZ, conf)


def test_caller_can_ask_for_a_human():
    from app.dialog import Session
    r = _turn(Session(), "I want to talk to an operator")
    assert r["state"] == "handoff" and r["handoff"]["reason"] == "caller asked for a person"


def test_handoff_after_three_turns_without_progress():
    from app.dialog import Session
    s = Session()
    for text in ["", "please help", "hurry"]:
        r = _turn(s, text)
    assert r["state"] == "handoff"


def test_unsure_speech_is_not_used_as_a_landmark():
    from app.dialog import Session
    s = Session()
    r = _turn(s, "Pammal bus stop ke paas", conf=0.2)
    assert r["state"] == "listening" and s.location_text == []      # asked to repeat, nothing guessed


def test_confirmation_never_claims_the_ambulance_is_coming():
    from app.dialog import SAY
    for lang in ("en", "ta", "hi"):
        assert "coming" not in SAY["confirmed"][lang].lower()
    assert "AI" in SAY["greet"]["en"]


def test_after_handoff_the_ai_stays_silent():
    from app.dialog import Session
    s = Session()
    _turn(s, "operator please")
    r = _turn(s, "near the temple")
    assert r["state"] == "handoff" and r["say"] == ""


def test_off_map_place_is_named_once_then_varied(monkeypatch):
    from app import rural as _ru
    monkeypatch.setattr(_ru, "get", lambda: None)   # fallback path: no highway data loaded
    from app.dialog import Session, handle_turn
    s = Session()
    r1 = handle_turn(s, "velachery kovil pakkathula irukom", GZ)
    assert "Velachery" in r1["say"] and "Velachery" in r1["say_en"]
    r2 = handle_turn(s, "theriyala", GZ)
    assert r2["say"] != r1["say"]                  # never the same sentence twice in a row
    assert r2["state"] == "listening"


def test_every_reply_has_english_copy_for_voice_fallback():
    from app.dialog import Session, handle_turn
    s = Session()
    r = handle_turn(s, "pallavaram bus stand pakkathula kovil", GZ)
    assert r["say_en"] and all(ord(c) < 0x0B80 or c.isspace() for c in r["say_en"][:20])
