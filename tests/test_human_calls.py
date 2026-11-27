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
    # Velachery joined the street map on 27 Nov; Perungalathur is still outside it
    s, out = talk("I'm near Perungalathur bus stop, I saw old man fell down", "yes")
    assert "Perungalathur" in out[0]["say_en"]
    assert out[1]["state"] == "handoff" and "operator" in out[1]["say_en"] and "AREA ONLY" in out[1]["sms"]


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
