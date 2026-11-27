"""Dee's Tamil test calls (27 Nov): a big named landmark must be read back at once, no extra questions."""
from app.dialog import Session, handle_turn
from app.main import GZ
from app.translit import caller_text


def first_reply(text):
    return handle_turn(Session(), text, GZ)


def test_english_words_in_tamil_script_find_chromepet_station():
    r = first_reply("இண்டு குரோம் பேட் நீர் தட் ரெயில்வே ஸ்டேஷன் ஆப்போசிட்டு.")
    assert r["state"] == "confirm" and "Chromepet railway station" in r["say_en"]


def test_pothys_swarna_mahal_as_speech_to_text_spells_it():
    for said in ["ஐ சி அ போத்திஸ்வர்ண மஹால்.", "பூதீஸ்வர்ணமகால் த பக்கத்தில் இருக்கிறேன்.", "I am near Pothys Swarna Mahal"]:
        r = first_reply(said)
        assert r["state"] == "confirm" and "Pothys Swarna Mahal" in r["say_en"], said


def test_fire_inside_a_word_is_not_fire():
    assert "fire" not in caller_text("பூதீஸ்வர்ணமகால்")
    assert first_reply("பூதீஸ்வர்ணமகால் த பக்கத்தில் இருக்கிறேன்.")["emergency"] is None
    assert "fire" in caller_text("இங்க தீ பிடிச்சிருக்கு")         # real fire still is


def test_kind_of_place_breaks_a_name_tie():
    assert "Vetri Theatre" in first_reply("Vetri theatre pakkathula irukkom")["say_en"]
    assert "Saravana Stores." in first_reply("accident near Saravana Stores Chromepet")["say_en"]


def test_shops_and_halls_are_on_the_map():
    for said, name in [("near Joyalukkas", "Joyalukkas"), ("The Chennai Silks opposite", "Chennai Silks"),
                       ("Magizh Mahal pakkathula", "Magizh Mahal")]:
        r = first_reply(said)
        assert r["state"] == "confirm" and name in r["say_en"], said
