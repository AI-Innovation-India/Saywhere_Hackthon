"""Dee's human-style QA pass (27 Nov): what a real caller says, and what a human operator would answer."""
import pytest

from app import incidents
from app.dialog import Session, handle_turn
from app.main import GZ


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(incidents, "_save", lambda *a, **k: None, raising=False)


def talk(*lines):
    s = Session()
    return s, [handle_turn(s, t, GZ) for t in lines]


def test_plain_bus_stop_asks_which_one_by_name():
    s, out = talk("near bus stop", "Nehru Nagar bus stop")
    assert out[0]["say_en"].startswith("Which bus stop")
    assert out[1]["state"] == "confirm" and "Nehru" in out[1]["say_en"] and out[1]["say_en"].count("near") == 1


def test_answer_to_which_temple_is_the_temple_name():
    s, out = talk("near the temple", "Kumaran Kundram")
    assert "Which temple" in out[0]["say_en"] and "Kumaran Kundram Kovil" in out[1]["say_en"]


def test_same_name_in_two_areas_asks_which_area():
    s, out = talk("Pillayar kovil kitta", "Chromepet pakkam")
    assert "Chromepet" in out[0]["say_en"] and "Pammal" in out[0]["say_en"]
    assert out[1]["state"] == "confirm"


def test_never_asks_about_the_kind_of_place_just_said():
    s, out = talk("I'm just passing by, saw an accident near Pallavaram bus stand")
    assert "bus stop near you" not in out[0]["say_en"] and "Pallavaram Bus Stand" in out[0]["say_en"]


def test_area_inside_the_map_asks_for_a_landmark_not_highway_questions():
    for said, area in [("Pallavaram flyover kitta bike accident", "Pallavaram"), ("GST road Chromepet signal", "Chromepet")]:
        r = talk(said)[1][0]
        assert area in r["say_en"] and "town did you pass" not in r["say_en"].lower(), said


def test_area_outside_the_map_goes_to_an_operator_after_yes():
    # Chengalpattu is outside both Chennai and Bengaluru bboxes -> rural highway / operator flow
    s, out = talk("I'm near Chengalpattu bus stop, I saw old man fell down", "operator")
    assert out[0]["state"] == "listening" and "road" in out[0]["say_en"].lower()
    assert out[1]["state"] == "handoff" and "operator" in out[1]["say_en"]


def test_honorific_is_part_of_the_name():
    r = talk("near Sree Balaji hospital")[1][0]
    assert r["state"] == "confirm" and "Balaji Medical College" in r["say_en"] and not r["say_en"].rstrip(". Correct?").endswith("And")


def test_hindi_fell_down():
    assert talk("Chromepet station ke paas, ek aadmi gir gaya")[1][0]["emergency"] == "fall"


def test_read_back_does_not_say_the_kind_twice():
    for said, bad in [("Apollo hospital pakkathula", "Hospitals hospital"), ("Hasthinapuram bus terminus", "Terminus bus stand")]:
        assert bad not in talk(said)[1][0]["say_en"], said


def test_bank_branch_in_the_named_area():
    r = talk("near SBI bank Chromepet")[1][0]
    assert "State Bank of India" in r["say_en"] and "Indian Oil" not in r["say_en"]


def test_long_call_with_two_far_landmarks_asks_which_is_closer():
    long = ("Hello hello sir please listen. My father suddenly fell down on the road, he is not talking. "
            "We were going to the market. We are near Chromepet bus stand, there is a Saravana Stores opposite. "
            "Please come fast sir.")
    s, out = talk(long, "Saravana Stores")
    assert "closer to" in out[0]["say_en"] and "Bus Stand" in out[0]["say_en"] and out[0]["emergency"] == "fall"
    assert out[1]["state"] == "confirm" and out[1]["say_en"].count("Saravana") == 1


def test_hindi_long_call_station_or_pothys():
    s, out = talk("Bhaiya jaldi aao, mere dost ko chakkar aaya aur gir gaya. Hum Chromepet station ke paas hain, "
                  "saamne Pothys ki dukaan hai. Please jaldi.", "Pothys ke paas")
    assert "closer to" in out[0]["say_en"] and "Pothys Swarna Mahal" in out[1]["say_en"]


def test_driver_naming_town_landmarks_is_not_asked_highway_questions():
    r = talk("Sir I was driving and I saw this accident, a lorry hit a bike. I stopped my car. It is on GST road, "
             "near Vetri theatre, there is a Shell petrol bunk next to it. The man is bleeding a lot.")[1][0]
    assert "town did you pass" not in r["say_en"].lower() and "which road" not in r["say_en"].lower()


def test_everyday_words_are_not_shop_names():
    # "place" used to match "Cake Palace" (a Bengaluru bakery) and turn a lost highway caller into a town call
    r = talk("accident, I don't know this place, only trees here")[1][0]
    assert "bus stop near you" not in r["say_en"] and "Palace" not in r["say_en"]


def test_bengaluru_area_switches_city():
    s, out = talk("accident near Forum mall Koramangala")
    assert s.city == "bengaluru" and out[0]["state"] == "confirm" and "Forum" in out[0]["say_en"]


def test_chennai_call_never_reads_back_a_bengaluru_place():
    for said in ["near Indian Oil petrol bunk", "near SBI bank", "Pillayar kovil kitta", "near Joyalukkas"]:
        s, out = talk(said)
        if s.chosen:
            assert s.chosen["lon"] > 78.5, said
        assert s.city == "chennai"


def test_map_opens_on_the_active_city():
    from app.main import GZ
    lat, lon = GZ.centre("chennai")
    assert 12.9 < lat < 13.0 and 80.1 < lon < 80.2
    assert GZ.centre("bengaluru")[1] < 78


def test_road_names_still_work():
    r = talk("near MG Road metro station Bangalore")[1][0]
    assert r["state"] == "confirm" and "MG Road" in r["say_en"]


# ---- Dee's Bengaluru voice test, 28 Nov: "Electronic City" was read back as "UB City" at 95%
def test_electronic_city_is_never_ub_city():
    r = talk("I'm in Bangalore, Electronic City. So I saw")[1][0]
    assert "UB City" not in r["say_en"]
    assert r["state"] == "listening" and "Electronic City" in r["say_en"]


def test_no_its_the_same_area_means_yes_and_operator_takes_over():
    s, out = talk("I'm in Bangalore, Electronic City", "No, it's Electronic City and Trane Technologies", "operator")
    assert out[-1]["state"] == "handoff" and "operator" in out[-1]["say_en"]


def test_area_without_map_data_does_not_guess_elsewhere():
    s, out = talk("I'm in Bangalore, Electronic City", "no", "near Infosys gate, Electronic City")
    for o in out:
        for c in (o.get("result") or {}).get("candidates") or []:
            assert c["lat"] < 12.88, "a pin outside Electronic City"
    # full-city places (28 Nov): Electronic City now has landmarks, so "Infosys gate" is found there
    assert out[-1]["state"] == "confirm" and "Infosys" in out[-1]["say_en"]


def test_full_city_names_said_loosely():
    # "Phoenix Marketcity" (OSM: "Phoenix Market City", 6.5 km from Whitefield's centre) and "Infosys gate"
    assert "Phoenix Market City" in talk("Bangalore Whitefield Phoenix Marketcity")[1][0]["say_en"]
    r = talk("I am in Bangalore, Electronic City, near Infosys gate")[1][0]
    assert r["state"] == "confirm" and "Infosys" in r["say_en"] and r["chosen"]["lat"] < 12.88


def test_city_word_alone_is_not_a_landmark():
    for said in ["Bangalore, City clinic pakkathula", "Mysore city bus stand"]:
        r = talk(said)[1][0]
        assert "UB City" not in r["say_en"] and "E City" not in r["say_en"], said


def test_short_multiword_names_still_match():
    assert "UB City" in talk("Bangalore, near UB City")[1][0]["say_en"]
    assert "Chennai Silks" in talk("The Chennai Silks opposite")[1][0]["say_en"]


def test_kannada_script_is_flagged_and_answered_in_english():
    from app.dialog import unsupported_lang
    assert unsupported_lang("ನಾನು ಇಲ್ಲಿ ಇದ್ದೀನಿ") == "kn"
    r = talk("ನಾನು ಇಲ್ಲಿ ಇದ್ದೀನಿ")[1][0]
    assert r["lang"] == "en"


def test_greeting_follows_the_city(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.delenv("PHONE_LANG", raising=False)
    monkeypatch.setenv("SAYWHERE_CITY", "bengaluru")
    assert TestClient(app).get("/api/config").json()["default_lang"] == "en"
    monkeypatch.setenv("SAYWHERE_CITY", "chennai")
    assert TestClient(app).get("/api/config").json()["default_lang"] == "ta"


def test_open_greeting_then_ask_what_and_where():
    from app.dialog import SAY
    assert "How can I help" in SAY["greet"]["en"] and "AI" in SAY["greet"]["en"]
    s, out = talk("hello", "my father collapsed", "near Velachery bus stop")
    assert "what happened" in out[0]["say_en"].lower() and "see around you" in out[0]["say_en"]
    assert out[1]["emergency"] and out[2]["state"] in ("disc", "confirm", "listening")
    assert talk("vanakkam, help pannunga")[1][0]["lang"] == "ta"


# ---- Dee's Tamil voice call, 28 Nov 12:25 (Sarvam wrote Tamil script; nothing matched, call went to operator)
def test_tamil_script_chennai_silks_velachery():
    first = "நான் இப்ப வேலைச்சில்ல இருக்கேன். சோ, நியர் டு சென்னை சில்க். சோ, அங்க பாத்தீங்கன்னா ஒரு ஓல்ட் மேன் வந்து மயங்கி வந்துட்டாரு."
    # Full Chennai Tier 2 has Velachery's Chennai Silks (near 12.970, 80.219): must confirm the Velachery one, not Chromepet/Ramraj.
    from app.translit import caller_text
    assert "chennai silks" in caller_text(first) and "velachery" in caller_text("சென்னை சில்க் வளைச்செரி")
    for said in [first, "சென்னை சில்க் வளைச்செரி", "sennai silk valaicheri"]:
        s, out = talk(said)
        assert out[0]["emergency"] or said != first
        assert out[0]["state"] == "confirm" and "Chennai Silks" in out[0]["say_en"] and "Ramraj" not in out[0]["say_en"], said
        assert all(c["lat"] > 12.965 for c in (out[0].get("result") or {}).get("candidates") or []), said
    r = talk("சென்னை சில்க் பக்கத்துல")[1][0]             # no area said: Tier 1 Chromepet one
    assert r["state"] == "confirm" and "Chennai Silks" in r["say_en"]


def test_sarvam_tts_never_uses_retired_model(monkeypatch):
    import asyncio
    from app import main
    sent = {}

    class R:
        status_code, text = 200, ""
        def json(self): return {"audios": ["AAAA"]}

    class C:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        async def post(self, url, headers=None, json=None, **k):
            sent.update(json or {}); return R()

    monkeypatch.setenv("SARVAM_API_KEY", "x")
    monkeypatch.setenv("SARVAM_TTS_MODEL", "bulbul:v2")
    monkeypatch.setenv("SARVAM_SPEAKER", "anushka")
    monkeypatch.setattr(main.httpx, "AsyncClient", C)
    out = asyncio.run(main.tts(main.TTSIn(text="வணக்கம்", lang="ta")))
    assert out["provider"] == "sarvam" and sent["model"] == "bulbul:v3" and sent["speaker"] != "anushka"
    assert sent["text"] == "வணக்கம்" and sent["target_language_code"] == "ta-IN"


def test_area_before_shop_name_is_not_part_of_the_name():
    # 28 Nov 12:44: "...landmark vanthu pathinganna Velachery Chennai Silks" -> "Which Velachery?" loop
    said = ("நான் வேலச்சேரில இருக்கேன். நியர் பைல வந்து பாத்தீங்கன்னா ஒரு ஆக்சிடென்ட். "
            "சோ லேண்ட் மார்க் வந்து பாத்தீங்கன்னா வேலச்சேரி சென்னை சில்க்.")
    r = talk(said)[1][0]
    assert r["emergency"] and "Velachery" not in [m["name"] for m in r["extraction"]["mentions"]]
    assert "chennai" in [m["name"] for m in r["extraction"]["mentions"]]       # the shop name, area left out
    assert "Velachery" in talk("Velachery Vijayanagar bus stop")[1][0]["say_en"]
    assert "Chromepet railway station" in talk("இண்டு குரோம் பேட் நீர் தட் ரெயில்வே ஸ்டேஷன் ஆப்போசிட்டு.")[1][0]["say_en"]


# ---- Home emergencies with a street address (28 Nov): read back as "Chromepet railway station" before
def test_street_address_is_read_back_with_door_number():
    for said in ["My wife is pregnant, pain started. We are in Chromepet, Nehru Nagar 3rd street, house number 12",
                 "என் மனைவி கர்ப்பிணி, வலி ஆரம்பிச்சிடுச்சு. நாங்க குரோம்பேட் நேரு நகர் மூணாவது தெருவுல இருக்கோம், வீட்டு நம்பர் 12"]:
        s, out = talk(said, "yes")
        r = out[0]
        assert r["state"] == "confirm" and "3rd Street" in r["say_en"] and "door 12" in r["say_en"], said
        assert r["emergency"] == "pregnancy / labour"
        assert "DOOR/HOUSE NO: 12" in out[1]["sms"]


def test_street_said_with_wrong_number_or_unknown_is_never_guessed():
    r = talk("my wife is pregnant, we are in Chromepet, 45th cross street")[1][0]
    assert r["state"] == "listening" and "can't find" in r["say_en"]
    r = talk("My mother fell down at home, Gandhi street, Chromepet")[1][0]
    assert r["state"] == "listening" and "more than one Gandhi Street" in r["say_en"]


def test_words_of_a_street_are_not_landmarks():
    r = talk("Accident on Velachery main road")[1][0]
    assert "long road" in r["say_en"] and "Gandhi" not in r["say_en"]
    assert "fell down on the road" not in talk("an old man fell down on the road near Saravana Stores")[1][0]["say_en"].lower()


def test_caller_who_is_the_patient_is_asked_about_themselves():
    s, out = talk("எனக்கு நெஞ்சு வலி, நான் சிட்லபாக்கம் 2nd மெயின் ரோடு, வீடு நம்பர் 4", "ஆமா", "no")
    assert "door 4" in out[0]["say_en"]
    assert "Can you breathe normally" in out[1]["say_en"]
    assert out[2]["state"] == "handoff" and "CAN'T BREATHE" in out[2]["sms"]


def test_two_home_emergencies_on_one_street_are_two_ambulances():
    from app import incidents
    incidents.reset_incidents()
    a = talk("My wife is pregnant, pain started. Chromepet, Nehru Nagar 3rd street, house number 12", "yes")[1][1]
    b = talk("My father has chest pain. Chromepet, Nehru Nagar 3rd street, house number 30", "yes")[1][1]
    c = talk("My mother is pregnant, pain started. Chromepet, Nehru Nagar 3rd street, house number 40", "yes")[1][1]
    assert not b["incident"]["duplicate"] and not c["incident"]["duplicate"]
    assert "already on its way" not in b["say_en"] + c["say_en"]


def test_call_1835_numbered_street_is_pinned_in_the_nagar_the_caller_named():
    # 28 Nov 18:35 (address changed here for privacy): a numbered street + nagar + door; a same-numbered street
    # 2.6 km away was nearly read back
    from app.locate import haversine
    s, out = talk("வைஃப்க்கு வந்து பிரெக்னன்சி பெயின் வந்துருச்சு",
                  "அட்ரஸ் வந்து பாத்தீங்கன்னா நம்பர் 7B, ஃபர்ஸ்ட் ஸ்ட்ரீட், முத்தமிழ் நகர்.")
    assert out[0]["emergency"] == "pregnancy / labour"
    assert "ambulance" not in out[0]["say_en"].lower().split("so the ambulance")[0]   # no "ambulance has left" lie
    r = out[1]
    assert r["state"] == "confirm" and "1st Street, Muthamizh Nagar" in r["say_en"] and "door 7B" in r["say_en"]
    import json
    g = json.load(open("data/gazetteer.json", encoding="utf-8"))
    nagar = next(c for c in (g if isinstance(g, list) else g.get("landmarks", g.get("places")))
                 if c["name"] == "Muthamizh Nagar")
    assert haversine((s.chosen["lat"], s.chosen["lon"]), (nagar["lat"], nagar["lon"])) <= 900


def test_bare_numbered_street_in_a_big_area_is_never_pinned():
    r = talk("my mother fainted, Velachery, 2nd street, door no 5")[1][0]
    assert r["state"] != "confirm" and "2nd Street" in r["say_en"]


def test_what_the_caller_says_is_not_there_is_not_a_landmark():
    from app.extract import extract
    g = GZ.for_city("chennai").names_for_extract()
    for t in ["anga temple ethuvum kidaiyathu, bus stop ethuvum kidaiyathu", "there is no temple here, no bus stop",
              "illa bus stop ethuvum kidaiyathu", "koi mandir nahi hai"]:
        assert extract(t, g, use_llm=False).mentions == [], t
    assert [m.category for m in extract("near the school, no temple", g, use_llm=False).mentions] == ["school"]
    assert [m.name for m in extract("near kumaran temple", g, use_llm=False).mentions] == ["kumaran"]


def test_my_father_is_a_person_not_a_shop_and_big_areas_are_known():
    r = talk("my father fell, T Nagar, Usman road, house 30")[1][0]
    assert "My Father" not in r["say_en"] and "Usman Road" in r["say_en"] and "door 30" in r["say_en"]
    r = talk("my mother fainted, Anna Nagar, 2nd avenue, door no 10")[1][0]
    assert "Krishna Nagar" not in r["say_en"] and r["state"] != "confirm"     # not on our map: ask, never guess
    from app import lexicon as L
    for a in ["anna nagar", "mylapore", "tambaram", "porur", "koramangala", "peenya"]:
        assert a in L.AREAS, a
    assert "vijayanagar" not in L.CITY_WORDS["chennai"]        # in both cities: never switches the city


def test_wedding_hall_word_is_not_an_area():
    from app.extract import extract
    from app.translit import caller_text
    e = extract(caller_text("ஐ சி அ போத்திஸ்வர்ண மஹால்."), GZ.for_city("chennai").names_for_extract(), use_llm=False)
    assert e.area != "manapakkam"


def test_hindi_in_devanagari_finds_the_place():
    # Sarvam writes Hindi speech in Devanagari; place names must still be found (28 Nov: none were)
    cases = [("मेरे पापा को सीने में दर्द हो रहा है, क्रोमपेट में सरवणा स्टोर्स के सामने", "chest pain / heart", "Saravana Stores"),
             ("एक्सीडेंट हो गया, पल्लावरम में वेत्री थिएटर के पास", "road accident", "Vetri Theatre"),
             ("मेरी पत्नी गर्भवती है, दर्द शुरू हो गया, वेलाचेरी में फीनिक्स मॉल के पास", "pregnancy / labour", "Phoenix Mall")]
    for said, emg, place in cases:
        s, out = talk(said, "हाँ")
        assert out[0]["emergency"] == emg and out[0]["state"] == "confirm" and place in out[0]["say_en"], said
        assert out[1]["state"] == "confirmed"


def test_landmark_only_in_the_other_city_switches_the_city_when_the_area_is_misheard():
    # 28 Nov 21:42: "Koramangala" was heard as "Swaramangala"; Sony World Signal is only in Bengaluru
    s, out = talk("There has been an accident near Sony World Signal, Swaramangala, opposite the petrol bunk.")
    assert s.city == "bengaluru" and out[0]["state"] in ("disc", "confirm")
    s, out = talk("accident near the petrol bunk, opposite the bus stand")      # generic: never switches
    assert s.city == "chennai"


def test_old_mall_name_joined_words_and_duplicate_bus_stops():
    # 29 Nov fresh-clone call (browser voice): "grandmall" = Grand Square; two map entries for one bus stop
    assert "Grand Square" in talk("velachery grandmall near accident")[1][0]["say_en"]
    r = talk("accident near Vijayanagar bus stop, Velachery")[1][0]
    assert r["state"] == "confirm" and "Vijayanagar" in r["say_en"]
    from app.translit import caller_text
    assert caller_text("I am small") == "I am small"
