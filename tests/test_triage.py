"""After the pin: the ambulance is already moving, then two questions for the crew (Dee's review, 27 Nov)."""
import pytest

from app import incidents
from app.dialog import Session, handle_turn
from app.incidents import choose_hospital
from app.main import GZ


@pytest.fixture(autouse=True)
def fresh_incidents(monkeypatch):
    monkeypatch.setattr(incidents, "_save", lambda *a, **k: None, raising=False)
    incidents.INCIDENTS.clear() if hasattr(incidents, "INCIDENTS") else None
    yield
    incidents.INCIDENTS.clear() if hasattr(incidents, "INCIDENTS") else None


def talk(lines):
    s, out = Session(), []
    for t in lines:
        out.append(handle_turn(s, t, GZ))
    return s, out


def test_unknown_emergency_asks_what_happened_then_breathing():
    s, out = talk(["I am near to a Chrompet railway station", "yes", "someone fainted", "yes he is breathing"])
    assert out[1]["state"] == "confirmed" and out[1]["sms"]          # ambulance sent before any question
    assert "what happened" in out[1]["say_en"].lower() and not out[1]["done"]
    assert "breathing" in out[2]["say_en"].lower()
    assert out[3]["done"] and s.patient["condition"] == "awake and breathing"
    assert s.emergency == "unconscious / fainted" and "awake and breathing" in out[3]["sms"]


def test_known_emergency_skips_straight_to_breathing():
    s, out = talk(["There was an accident, Indian Oil petrol bunk opposite, HDFC bank near", "yes"])
    assert "breathing" in out[-1]["say_en"].lower() and "what happened" not in out[-1]["say_en"].lower()


def test_not_breathing_goes_to_a_human_and_is_critical():
    s, out = talk(["I am near to a Chrompet railway station", "yes", "my father fell down", "he is not breathing"])
    assert out[-1]["state"] == "handoff" and out[-1]["done"]
    assert "CRITICAL" in out[-1]["sms"] and "operator" in out[-1]["say_en"].lower()


def test_bleeding_but_awake_is_not_sent_to_cpr():
    s, out = talk(["There was an accident, Indian Oil petrol bunk opposite, HDFC bank near", "yes",
                   "yes, he is awake and talking, his leg is bleeding"])
    assert out[-1]["state"] == "confirmed" and "bleeding" in out[-1]["sms"]


def test_chest_or_tb_hospital_is_never_the_default():
    for emg in (None, "road accident", "fall", "unconscious / fainted"):
        h = choose_hospital(12.9522, 80.1412, emg)
        assert h and not h.get("specialty"), (emg, h and h["name"])
