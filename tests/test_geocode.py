"""Tests for Ola Maps street-address geocoding fallback (all HTTP mocked, no real network)."""
from __future__ import annotations

import httpx
import pytest

from app import geocode as G
from app.dialog import Session, handle_turn
from app.locate import Gazetteer

GZ = Gazetteer("data/gazetteer.json")


@pytest.fixture(autouse=True)
def _clean_geocode_state(monkeypatch):
    G._CACHE.clear()
    G._DAILY["day"] = ""
    G._DAILY["count"] = 0
    monkeypatch.delenv("OLA_MAPS_KEY", raising=False)
    monkeypatch.delenv("NOMINATIM_GEOCODE", raising=False)


class _Resp:
    def __init__(self, status_code: int, body: dict):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


def _ola_payload(lat: float, lng: float, formatted: str, types: list[str]):
    return {
        "status": "ok",
        "geocoding_results": [{
            "formatted_address": formatted,
            "geometry": {"location": {"lat": lat, "lng": lng}},
            "types": types,
        }],
    }


def test_no_key_never_calls_ola(monkeypatch):
    called = False

    def fake_get(*a, **kw):
        nonlocal called
        called = True
        raise AssertionError("should not call HTTP without OLA_MAPS_KEY")

    monkeypatch.setattr(httpx, "get", fake_get)
    s = Session()
    r = handle_turn(s, "My wife is pregnant, Chromepet, Nehru Nagar 3rd street, house number 12", GZ)
    assert not called
    assert r["state"] in ("confirm", "listening")


def test_bengaluru_koramangala_good_geocode_confirms_with_door(monkeypatch):
    monkeypatch.setenv("OLA_MAPS_KEY", "test-key")
    monkeypatch.setattr(
        httpx, "get",
        lambda *a, **kw: _Resp(200, _ola_payload(
            12.9355, 77.6248,
            "22, 1st Cross, 5th Block, Koramangala, Bengaluru, Karnataka 560095, India",
            ["street_address"],
        )),
    )
    s = Session()
    r = handle_turn(s, "my wife is in labour, Koramangala 5th block, 1st cross, door no 22", GZ)
    assert r["state"] == "confirm"
    assert "door 22" in r["say_en"].lower()
    assert r["chosen"]["geocoded_address"].startswith("22, 1st Cross")
    r_yes = handle_turn(s, "yes", GZ)
    assert "ADDRESS (geocoded):" in (r_yes.get("sms") or "")


def test_wrong_locality_rejected(monkeypatch):
    monkeypatch.setenv("OLA_MAPS_KEY", "test-key")
    monkeypatch.setattr(
        httpx, "get",
        lambda *a, **kw: _Resp(200, _ola_payload(
            13.0850, 80.2101,
            "1st Cross, Anna Nagar, Chennai, Tamil Nadu, India",
            ["route"],
        )),
    )
    res = G.geocode_address("5th block, 1st cross", "bengaluru", area="koramangala")
    assert res is not None and res["locality_ok"] is False
    assert G.safe_to_use(res, "bengaluru", area="koramangala") is False


def test_area_centroid_rejected(monkeypatch):
    monkeypatch.setenv("OLA_MAPS_KEY", "test-key")
    monkeypatch.setattr(
        httpx, "get",
        lambda *a, **kw: _Resp(200, _ola_payload(
            12.9352, 77.6245,
            "Koramangala, Bengaluru, Karnataka, India",
            ["sublocality", "locality"],
        )),
    )
    res = G.geocode_address("1st cross", "bengaluru", area="koramangala")
    assert res is not None and res["precision"] == "locality"
    assert G.safe_to_use(res, "bengaluru", area="koramangala") is False


def test_far_from_confident_landmark_rejected(monkeypatch):
    monkeypatch.setenv("OLA_MAPS_KEY", "test-key")
    monkeypatch.setattr(
        httpx, "get",
        lambda *a, **kw: _Resp(200, _ola_payload(
            12.9650, 77.6400,   # > 3 km from Koramangala centre
            "1st Cross, Koramangala, Bengaluru, India",
            ["route"],
        )),
    )
    res = G.geocode_address("1st cross", "bengaluru", area="koramangala")
    assert res is not None
    assert G.safe_to_use(res, "bengaluru", area="koramangala", landmark_pos=(12.9352, 77.6245)) is False


def test_timeout_or_http_500_falls_back_cleanly(monkeypatch):
    monkeypatch.setenv("OLA_MAPS_KEY", "test-key")
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: _Resp(500, {}))
    assert G.geocode_address("1st cross", "bengaluru", area="koramangala") is None

    G._CACHE.clear()
    def _timeout(*a, **kw):
        raise httpx.TimeoutException("timed out")
    monkeypatch.setattr(httpx, "get", _timeout)
    assert G.geocode_address("1st cross", "bengaluru", area="koramangala") is None


def test_nominatim_zero_key_fallback(monkeypatch):
    monkeypatch.delenv("SAYWHERE_NO_FETCH", raising=False)
    monkeypatch.setenv("NOMINATIM_GEOCODE", "on")
    monkeypatch.setattr(
        httpx, "get",
        lambda *a, **kw: _Resp(200, [{
            "lat": "12.9355",
            "lon": "77.6248",
            "display_name": "1st Cross Road, 5th Block, Koramangala, Bengaluru, Karnataka, India",
            "addresstype": "road",
            "category": "highway",
        }]),
    )
    res = G.geocode_address("5th block, 1st cross", "bengaluru", area="koramangala")
    assert res is not None and res["precision"] == "street" and res["locality_ok"] is True
    assert G.safe_to_use(res, "bengaluru", area="koramangala") is True


def test_bare_numbered_street_in_a_big_area_is_never_geocoded():
    from app import geocode as G
    good = {"lat": 12.98, "lon": 80.21, "formatted": "2nd Street, Velachery, Chennai", "locality_ok": True,
            "precision": "street"}
    assert not G.safe_to_use(good, "chennai", "velachery", "2nd street")
    assert G.safe_to_use(good, "chennai", "velachery", "2nd street, muthamizh nagar")
    assert not G.safe_to_use(good, "chennai", None, "gandhi street")      # no area named at all
