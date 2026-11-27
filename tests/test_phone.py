"""Phone line: noise-aware speech detection and a full simulated call (Sarvam mocked)."""
import asyncio
import base64
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import phone  # noqa: E402
from app.main import GZ  # noqa: E402

RATE = 8000


def lin2ulaw(x: int) -> int:
    BIAS, CLIP = 0x84, 32635
    sign = 0x80 if x < 0 else 0
    x = min(abs(x), CLIP) + BIAS
    exp = 7
    for e in range(7, -1, -1):
        if x & (0x4000 >> (7 - e)):
            exp = e
            break
    man = (x >> (exp + 3)) & 0x0F
    return ~(sign | (exp << 4) | man) & 0xFF


def tone(ms, amp, noise=0):
    n = RATE * ms // 1000
    return [int(amp * math.sin(2 * math.pi * 300 * i / RATE) + random.gauss(0, noise)) for i in range(n)]


def hum(ms, noise):
    return [int(random.gauss(0, noise)) for _ in range(RATE * ms // 1000)]


def ulaw_b64(samples):
    return base64.b64encode(bytes(lin2ulaw(max(-32000, min(32000, s))) for s in samples)).decode()


def test_ulaw_roundtrip_is_close():
    for v in (0, 100, -100, 1000, -5000, 20000):
        got = phone.ULAW[lin2ulaw(v)]
        assert abs(got - v) <= max(16, abs(v) * 0.07)


def run_vad(samples):
    v = phone.NoiseAwareVAD()
    evs = []
    for i in range(0, len(samples), 160):
        import array
        e = phone.rms(array.array("h", samples[i:i + 160]).tobytes())
        ev = v.push(e)
        if ev:
            evs.append(ev)
    return v, evs


def test_quiet_line_detects_one_sentence():
    random.seed(1)
    v, evs = run_vad(hum(1000, 60) + tone(1200, 4000, 60) + hum(1200, 60))
    assert evs == ["start", "end"] and not v.noisy


def test_steady_traffic_noise_is_not_speech():
    random.seed(2)
    v, evs = run_vad(hum(5000, 900))          # 5 s of loud road noise, nobody talking
    assert evs == [] and v.noisy


def test_speech_over_traffic_still_detected():
    random.seed(3)
    v, evs = run_vad(hum(3000, 900) + tone(1500, 9000, 900) + hum(1500, 900))
    assert evs == ["start", "end"]


def test_horn_blast_is_dropped():
    random.seed(4)
    v, evs = run_vad(hum(1000, 60) + tone(220, 9000, 60) + hum(1200, 60))
    assert "end" not in evs


def test_full_call_with_mocked_sarvam():
    random.seed(5)
    sent, spoken = [], []
    said = iter(["Pallavaram bus stand pakkathula kovil", "aama"])

    async def fake_stt(pcm, rate, lang):
        return next(said), "ta-IN"

    async def fake_tts(text, lang, rate):
        spoken.append(text)
        return b"\x00\x00" * 800          # 100 ms of silence

    async def send(m):
        sent.append(m)

    async def call():
        c = phone.CallSession(send, GZ, stt=fake_stt, tts=fake_tts)
        await c.on_start({"event": "start", "streamId": "s1",
                          "start": {"mediaFormat": {"sampleRate": 8000, "encoding": "audio/x-mulaw"}}})
        c.playing = False
        for _ in range(2):
            audio = hum(800, 60) + tone(1500, 5000, 60) + hum(1200, 60)
            for i in range(0, len(audio), 160):
                await c.on_media(ulaw_b64(audio[i:i + 160]))
            await asyncio.gather(*list(c.tasks))
            c.playing = False
        return c

    c = asyncio.run(call())
    out = phone.LIVE["calls"][c.s.id]["out"]
    assert out["state"] == "confirmed", spoken
    assert any(m["event"] == "playAudio" for m in sent)
    assert spoken[0].startswith(phone.DISCLAIMER["ta"])      # "demo line, dial 108/112" said first
    assert "108" in spoken[0]
    assert any(t in phone.FILLERS["ta"] for t in spoken)     # human "mm, sari" while thinking


def test_answer_xml_points_to_websocket():
    from fastapi.testclient import TestClient
    from app.main import app
    x = TestClient(app).post("/phone/answer").text
    assert "<Stream" in x and "/phone/ws" in x and 'bidirectional="true"' in x


def test_lorry_passing_mid_call_is_relearned_then_speech_works():
    random.seed(6)
    v, evs = run_vad(hum(1500, 60) + hum(14000, 1500) + tone(1500, 12000, 1500) + hum(1500, 1500))
    assert evs[0] == "start" and "drop" in evs          # the lorry was not treated as a sentence
    assert evs[-2:] == ["start", "end"]                  # and the caller's next sentence still counts
