"""Ambulance routing rules, on a tiny made-up road network.

    A ---- lane (narrow, 400 m) ---- B
    |                                |
    Gandhi Road (normal) C --------- D        A -> B by lane is shortest; A -> C -> D -> B is a detour
"""
import json

import pytest

from app import route as R

# ~111 m per 0.001 degree of latitude
NODES = {"A": [12.950, 80.140], "B": [12.950, 80.1437], "C": [12.9498, 80.140], "D": [12.9498, 80.1437]}


def make(tmp_path, monkeypatch, lane_len_factor=1.0, oneway_main=""):
    nodes = dict(NODES)
    if lane_len_factor != 1.0:                      # stretch the main-road detour
        nodes["C"] = [12.950 - 0.0002 * lane_len_factor, 80.140]
        nodes["D"] = [12.950 - 0.0002 * lane_len_factor, 80.1437]
    data = {"nodes": nodes, "ways": [
        {"h": "residential", "n": "Pillayar Koil Lane", "nd": ["A", "B"]},
        {"h": "residential", "n": "Gandhi Road", "nd": ["A", "C", "D", "B"], "o": oneway_main},
    ]}
    roads, fb = tmp_path / "roads.json", tmp_path / "fb.json"
    roads.write_text(json.dumps(data))
    monkeypatch.setattr(R, "ROADS_FILE", roads)
    monkeypatch.setattr(R, "FEEDBACK_FILE", fb)
    monkeypatch.setattr(R, "_GRAPH", None)


def test_lane_name_counts_as_narrow():
    assert R.is_narrow({"h": "residential", "n": "Pillayar Koil Lane"})
    assert R.is_narrow({"h": "service"})
    assert R.is_narrow({"h": "residential", "w": "3"})
    assert not R.is_narrow({"h": "residential", "w": "6"})
    assert not R.is_narrow({"h": "tertiary", "n": "GST Main Road"})


def test_short_detour_avoids_narrow_lane(tmp_path, monkeypatch):
    make(tmp_path, monkeypatch)
    p = R.plan(NODES["A"], NODES["B"], hour=14)
    assert p["ok"] and p["fastest"]["narrow_m"] > 0
    assert p["chosen"] == "safe" and p["safe"]["narrow_m"] == 0


def test_long_detour_keeps_fastest_and_warns(tmp_path, monkeypatch):
    make(tmp_path, monkeypatch, lane_len_factor=10)          # main road detour far longer than 25%
    p = R.plan(NODES["A"], NODES["B"], hour=14)
    assert p["chosen"] == "fastest" and "warn driver" in p["reason"]


def test_blocked_report_reroutes(tmp_path, monkeypatch):
    make(tmp_path, monkeypatch, lane_len_factor=10)
    R.add_feedback(12.950, 80.1418, "blocked")              # middle of the lane
    p = R.plan(NODES["A"], NODES["B"], hour=14)
    assert p["ok"] and p["fastest"]["narrow_m"] == 0 and p["blocked_reports"] >= 1


def test_one_way_is_respected(tmp_path, monkeypatch):
    make(tmp_path, monkeypatch, oneway_main="-1")           # main road only drivable B -> D -> C -> A
    R.add_feedback(12.950, 80.1418, "blocked")
    p = R.plan(NODES["A"], NODES["B"], hour=14)
    assert not p["ok"]                                      # lane blocked + main road one-way the wrong way


def test_peak_hour_is_slower_and_labelled(tmp_path, monkeypatch):
    make(tmp_path, monkeypatch)
    off, peak = R.plan(NODES["A"], NODES["B"], hour=14), R.plan(NODES["A"], NODES["B"], hour=18)
    assert peak["safe"]["time_s"] > off["safe"]["time_s"]
    assert "SIMULATED" in peak["traffic_note"]
