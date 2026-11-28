"""Sounds human, never pretends to be one."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.dialog import Session, handle_turn  # noqa: E402
from app.main import GZ  # noqa: E402


def test_are_you_a_robot_gets_honest_answer_and_call_continues():
    s = Session()
    r = handle_turn(s, "are you a robot?", GZ)
    assert r["state"] == "listening" and "AI assistant" in r["say_en"]
    r = handle_turn(s, "Pallavaram bus stand pakkathula kovil", GZ)
    assert r["state"] in ("confirm", "disc")


def test_tamil_and_hindi_robot_questions():
    for q in ("neenga robot ah?", "kya aap robot ho?"):
        assert "AI" in handle_turn(Session(), q, GZ)["say_en"]


def test_asking_for_a_person_still_goes_to_operator():
    assert handle_turn(Session(), "are you human? give me a real person", GZ)["state"] == "handoff"


def test_reassures_once_when_emergency_known():
    s = Session()
    r1 = handle_turn(s, "accident, please come", GZ)
    r2 = handle_turn(s, "theriyala", GZ)
    assert "Don't worry" in r1["say_en"] and "Don't worry" not in r2["say_en"]


def test_pregnancy_gets_its_own_reassurance():
    r = handle_turn(Session(), "delivery pain started", GZ)
    assert r["say_en"].startswith("Stay calm")


def test_wording_varies_across_calls():
    random.seed(0)
    def second(s):                       # turn 1 asks "what happened and what can you see" (one fixed line)
        handle_turn(s, "help me please", GZ)
        return handle_turn(s, "help me please", GZ)["say_en"]
    says = {second(Session()) for _ in range(20)}
    assert len(says) >= 2


def test_english_copy_matches_spoken_variant():
    random.seed(3)
    s = Session()
    handle_turn(s, "எனக்கு உதவி வேணும்", GZ)            # turn 1: "what happened, what can you see"
    r = handle_turn(s, "எனக்கு உதவி வேணும்", GZ)
    assert s.lang == "ta"
    assert r["say"] != r["say_en"] and r["say_en"]          # Tamil spoken, English copy of the SAME variant
    from app.dialog import SAY, SAY_ALT
    key = next(k for k in ("need_landmark", "noisy", "what_else") if any(
        r["say"].endswith(t) for t in [SAY[k]["ta"]] + SAY_ALT.get(k, {}).get("ta", [])))
    i = ([SAY[key]["ta"]] + SAY_ALT.get(key, {}).get("ta", [])).index(next(
        t for t in [SAY[key]["ta"]] + SAY_ALT.get(key, {}).get("ta", []) if r["say"].endswith(t)))
    assert r["say_en"].endswith(([SAY[key]["en"]] + SAY_ALT.get(key, {}).get("en", []))[i])
