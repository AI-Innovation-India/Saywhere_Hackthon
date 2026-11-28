"""Real phone line for SayWhere.

Caller dials a normal phone number (any phone: keypad or smart, no app, no data)
  -> Vobiz streams the call audio to /phone/ws
  -> our noise-aware speech detector cuts out each thing the caller says
  -> Sarvam Saaras (speech-to-text, trained on noisy 8 kHz Indian phone audio)
  -> the SAME SayWhere engine the web demo uses (app/dialog.py)
  -> Sarvam Bulbul (natural Indian voice) -> played back into the call.
The web dashboard shows the call live (/api/live), so judges watch the pin appear.

Setup (needs your own accounts):
  .env:  SARVAM_API_KEY=...            PUBLIC_URL=https://<your ngrok or railway host>
         PHONE_LANG=ta                 (greeting language; switches per caller automatically)
  Vobiz application: Answer URL = PUBLIC_URL/phone/answer (POST), Hangup URL = PUBLIC_URL/phone/hangup
  Protocol follows Sarvam's "Build a Voice Agent using Vobiz" guide.

Noise: see NoiseAwareVAD. Human feel: see FILLERS / speak().
"""
from __future__ import annotations

import array
import asyncio
import base64
import io
import json
import math
import os
import random
import time
import wave
from typing import Callable

import httpx
from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

from . import guard
from .dialog import SAY, Session, handle_turn

router = APIRouter()

SARVAM = "https://api.sarvam.ai"
LANG_CODE = {"ta": "ta-IN", "hi": "hi-IN", "en": "en-IN"}
CODE_LANG = {v: k for k, v in LANG_CODE.items()}

# Live view for the dashboard: newest call first. Only demo data (no phone numbers stored).
LIVE: dict = {"calls": {}, "order": []}


# ---------------------------------------------------------------- audio helpers (no audioop: gone in Python 3.13)
def _ulaw_table() -> list[int]:
    t = []
    for b in range(256):
        u = ~b & 0xFF
        sign, exp, man = u & 0x80, (u >> 4) & 0x07, u & 0x0F
        s = ((man << 3) + 0x84) << exp
        s -= 0x84
        t.append(-s if sign else s)
    return t


ULAW = _ulaw_table()


def ulaw_to_pcm16(b: bytes) -> bytes:
    return array.array("h", (ULAW[x] for x in b)).tobytes()


def rms(pcm: bytes) -> float:
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) // 2 * 2])
    return math.sqrt(sum(x * x for x in a) / len(a)) if a else 0.0


def wav_bytes(pcm: bytes, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def strip_wav(b: bytes) -> bytes:
    if b[:4] == b"RIFF":
        i = b.find(b"data")
        if i != -1:
            return b[i + 8:]
    return b


# ---------------------------------------------------------------- noise-aware speech detection
class NoiseAwareVAD:
    """Decides when the caller starts and stops talking, on a noisy roadside line.

    Sarvam's sample uses one fixed loudness threshold, so a passing lorry counts as speech
    and cuts our reply off. Instead we LEARN this call's background level and treat as
    speech only sound clearly above it:
      * noise floor  = slow 20th-percentile of recent frame energy (tracks traffic, fans, wind)
      * speech start = energy > max(250, 3 x floor) for >= 200 ms (>= 300 ms on noisy lines)
      * speech end   = back near the floor for 700 ms (1000 ms on noisy lines: shaken callers pause)
      * too short (< 250 ms) = a bang or a horn, thrown away
    Honest limit: steady noise is handled well; another person talking near the phone is not
    (that needs a neural VAD such as Silero; hook left in `speechy`)."""

    FRAME_MS = 20

    def __init__(self):
        self.history: list[float] = []
        self.floor = 120.0
        self.in_speech = False
        self.loud_ms = 0
        self.quiet_ms = 0
        self.speech_ms = 0
        self.frames = 0
        self.recent: list[float] = []

    @property
    def noisy(self) -> bool:
        return self.floor > 600

    def threshold(self) -> float:
        return max(250.0, 3.0 * self.floor)

    def speechy(self, energy: float) -> bool:
        return energy > self.threshold()

    def push(self, energy: float) -> str | None:
        """Feed one 20 ms frame's energy. Returns 'start', 'end', 'drop' or None."""
        self.frames += 1
        if not self.in_speech:                       # learn the background only while nobody talks
            self.history.append(energy)
            self.history = self.history[-150:]       # last 3 s
            srt = sorted(self.history)
            target = srt[len(srt) // 5]
            # first second: jump straight to the measured level; after that move slowly
            self.floor = target if self.frames <= 50 else 0.9 * self.floor + 0.1 * target
        if self.frames <= 25:                        # listen 0.5 s before deciding anything
            return None
        start_need = 300 if self.noisy else 200
        end_need = 1000 if self.noisy else 700
        if self.speechy(energy):
            self.loud_ms += self.FRAME_MS
            self.quiet_ms = 0
        else:
            self.quiet_ms += self.FRAME_MS
            if not self.in_speech:
                self.loud_ms = 0
        if not self.in_speech and self.loud_ms >= start_need:
            self.in_speech, self.speech_ms = True, self.loud_ms
            return "start"
        if self.in_speech:
            self.speech_ms += self.FRAME_MS
            self.recent.append(energy)
            if self.speech_ms >= 12000:              # nobody talks 12 s without a pause: it's noise
                srt = sorted(self.recent[-300:])
                self.floor = srt[len(srt) // 2]      # re-learn at the new, louder background
                self.history = self.recent[-150:]    # forget the old quiet level
                self.in_speech, self.loud_ms, self.recent = False, 0, []
                return "drop"
            if self.quiet_ms >= end_need:
                self.in_speech, self.loud_ms, self.recent = False, 0, []
                real = self.speech_ms - self.quiet_ms
                return "end" if real >= 250 else "drop"
        return None


# ---------------------------------------------------------------- human feel
# A real call-taker says "mm, okay" the moment you stop, then answers. Playing a short
# acknowledgement instantly hides the 1-2 s of speech-to-text + thinking time.
FILLERS = {"ta": ["ம்ம், சரி.", "சரி சரி.", "ஓகே."], "hi": ["हाँ, ठीक है.", "अच्छा.", "जी."],
           "en": ["Mm, okay.", "Okay.", "Right."]}
# Our number is NOT 108. Anyone who dials it with a real emergency must be told at once.
# Kept to ~2 seconds; turn off with PHONE_DISCLAIMER=off for a judges-only demo. Inside the real 108 line: none.
DISCLAIMER = {"ta": "SayWhere டெமோ. நிஜ அவசரம்னா 108 அழைங்க.",
              "hi": "SayWhere डेमो। असली इमरजेंसी में 108 मिलाएँ।",
              "en": "SayWhere demo. Real emergency? Call 108."}
# What a caller hears first: one breath, says "AI" once, then straight to the point.
OPENING = {"ta": "வணக்கம், SayWhere AI உதவி. என்ன ஆச்சு? நீங்க எங்க இருக்கீங்க?",
           "hi": "नमस्ते, SayWhere AI सहायता। क्या हुआ? आप कहाँ हैं?",
           "en": "Hello, SayWhere AI help. What happened? Where are you?"}
OPENING_DEMO = {lg: DISCLAIMER[lg] + " " + OPENING[lg] for lg in OPENING}
NOISE_TIP = {"ta": "பின்னாடி சத்தம் அதிகமா இருக்கு. ஃபோனை வாய் பக்கத்துல வெச்சு கொஞ்சம் சத்தமா பேசுங்க.",
             "hi": "पीछे बहुत शोर है। फ़ोन मुँह के पास रखकर थोड़ा ज़ोर से बोलिए।",
             "en": "There is a lot of noise behind you. Hold the phone close to your mouth and speak a little louder."}


def tts_speaker(lang: str) -> str:
    """Pick per-language voices in the Sarvam dashboard and put their IDs in .env."""
    return os.getenv(f"PHONE_SPEAKER_{lang.upper()}") or os.getenv("PHONE_SPEAKER", "priya")


async def sarvam_stt(pcm: bytes, rate: int, lang_hint: str | None = None) -> tuple[str, str | None]:
    key = os.getenv("SARVAM_API_KEY", "")
    if not guard.sarvam_budget_ok():
        raise RuntimeError("daily Sarvam limit reached")
    files = {"file": ("utt.wav", wav_bytes(pcm, rate), "audio/wav")}
    form = {"model": os.getenv("PHONE_STT_MODEL", "saaras:v4"), "mode": os.getenv("PHONE_STT_MODE", "codemix"),
            "language_code": "unknown"}
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.post(f"{SARVAM}/speech-to-text", headers={"api-subscription-key": key}, data=form, files=files)
    j = r.json()
    return j.get("transcript", "") or "", j.get("language_code")


async def sarvam_tts(text: str, lang: str, rate: int = 8000) -> bytes:
    key = os.getenv("SARVAM_API_KEY", "")
    if not guard.sarvam_budget_ok():
        raise RuntimeError("daily Sarvam limit reached")
    body = {"text": text, "target_language_code": LANG_CODE.get(lang, "en-IN"), "speaker": tts_speaker(lang),
            "model": os.getenv("PHONE_TTS_MODEL", "bulbul:v3"), "speech_sample_rate": rate,
            "output_audio_codec": "linear16", "pace": float(os.getenv("PHONE_TTS_PACE", "0.95"))}
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.post(f"{SARVAM}/text-to-speech", headers={"api-subscription-key": key}, json=body)
    j = r.json()
    if "audios" not in j:
        raise RuntimeError(f"TTS failed: {str(j)[:200]}")
    return strip_wav(b"".join(base64.b64decode(a) for a in j["audios"]))


# ---------------------------------------------------------------- one phone call
class CallSession:
    def __init__(self, ws_send: Callable, gz, stt=None, tts=None):
        self.send = ws_send
        self.gz = gz
        self.stt, self.tts = stt or sarvam_stt, tts or sarvam_tts
        self.stream_id = None
        self.rate = 8000
        self.encoding = "audio/x-mulaw"
        self.vad = NoiseAwareVAD()
        self.s = Session()
        from .lexicon import CITY_LANG
        self.s.lang = os.getenv("PHONE_LANG") or CITY_LANG.get(os.getenv("SAYWHERE_CITY", "chennai"), "en")
        self.buf = bytearray()
        self.preroll: list[bytes] = []
        self.playing = False
        self.busy = False
        self.noise_warned = False
        self.started = time.time()
        self.filler_cache: dict[str, bytes] = {}
        self.tasks: set[asyncio.Task] = set()
        LIVE["calls"][self.s.id] = {"id": self.s.id, "started": self.started, "events": [], "out": None,
                                    "noise_floor": 0, "noisy": False, "active": True}
        LIVE["order"].insert(0, self.s.id)
        del LIVE["order"][20:]

    # ---- dashboard
    def _event(self, who: str, text: str):
        LIVE["calls"][self.s.id]["events"].append({"t": round(time.time() - self.started, 1), "who": who, "text": text})

    def _out(self, out: dict):
        c = LIVE["calls"][self.s.id]
        c["out"], c["noise_floor"], c["noisy"] = out, round(self.vad.floor), self.vad.noisy

    # ---- playback
    async def play(self, pcm: bytes, rate: int):
        self.playing = True
        chunk = rate * 2 * 20 // 1000                # 20 ms of 16-bit mono
        for i in range(0, len(pcm), chunk):
            if not self.playing:                     # caller barged in
                return
            await self.send({"event": "playAudio", "streamId": self.stream_id,
                             "media": {"contentType": "audio/x-l16", "sampleRate": rate,
                                       "payload": base64.b64encode(pcm[i:i + chunk]).decode()}})
        await self.send({"event": "checkpoint", "streamId": self.stream_id, "name": "tts"})

    async def speak(self, text: str, lang: str | None = None):
        if not text:
            return
        lang = lang or self.s.lang
        self._event("saywhere", text)
        try:
            pcm = await self.tts(text, lang, 8000)
        except Exception as e:
            self._event("system", f"voice error: {e}")
            return
        await self.play(pcm, 8000)

    async def filler(self):
        opts = FILLERS.get(self.s.lang, FILLERS["en"])
        text = random.choice(opts)
        key = f"{self.s.lang}:{text}"
        try:
            if key not in self.filler_cache:
                self.filler_cache[key] = await self.tts(text, self.s.lang, 8000)
            await self.play(self.filler_cache[key], 8000)
        except Exception:
            pass

    async def barge_in(self):
        self.playing = False
        await self.send({"event": "clearAudio", "streamId": self.stream_id})

    # ---- call events
    async def on_start(self, msg: dict):
        st = msg.get("start") or {}
        self.stream_id = msg.get("streamId") or st.get("streamId")
        fmt = st.get("mediaFormat") or {}
        self.rate = int(fmt.get("sampleRate") or 8000)
        self.encoding = (fmt.get("encoding") or "audio/x-mulaw").lower()
        table = OPENING_DEMO if os.getenv("PHONE_DISCLAIMER", "on") != "off" else OPENING
        greet = table.get(self.s.lang, table["en"])
        self._out({"state": "listening", "say": greet})
        await self.speak(greet)

    async def on_media(self, payload_b64: str):
        raw = base64.b64decode(payload_b64)
        pcm = ulaw_to_pcm16(raw) if "mulaw" in self.encoding or "ulaw" in self.encoding else raw
        frame = self.rate * 2 * 20 // 1000
        for i in range(0, len(pcm), frame):
            f = pcm[i:i + frame]
            ev = self.vad.push(rms(f))
            if self.vad.in_speech or ev == "start":
                self.buf.extend(f)
            else:
                self.preroll = (self.preroll + [f])[-10:]      # keep 200 ms before speech starts
            if ev == "start":
                self.buf[:0] = b"".join(self.preroll)
                # barge-in: caller talks over the AI. On a very noisy line we don't, or the
                # traffic would keep cutting our own sentences off.
                if self.playing and not self.vad.noisy:
                    await self.barge_in()
            elif ev == "end":
                utt, self.buf = bytes(self.buf), bytearray()
                self._spawn(self.on_utterance(utt))
            elif ev == "drop":
                self.buf = bytearray()
        if self.vad.noisy and not self.noise_warned and time.time() - self.started > 3 and not self.playing:
            self.noise_warned = True
            self._event("system", f"noisy line (background level {round(self.vad.floor)})")
            self._spawn(self.speak(NOISE_TIP.get(self.s.lang, NOISE_TIP["en"])))

    def _spawn(self, coro):
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def on_utterance(self, pcm: bytes):
        if self.busy:                                # still answering the previous sentence
            return
        self.busy = True
        try:
            filler = asyncio.create_task(self.filler())
            t0 = time.perf_counter()
            try:
                text, code = await self.stt(pcm, self.rate, self.s.lang)
            except Exception as e:
                self._event("system", f"speech-to-text error: {e}")
                text, code = "", None
            if code in CODE_LANG:
                self.s.lang = CODE_LANG[code]
            self._event("caller", text or "(could not hear)")
            out = handle_turn(self.s, text, self.gz, None if text else 0.0)
            out["server_ms"] = round((time.perf_counter() - t0) * 1000)
            self._out(out)
            await filler
            await self.speak(out.get("say", ""))
        finally:
            self.busy = False

    def close(self):
        if self.s.id in LIVE["calls"]:
            LIVE["calls"][self.s.id]["active"] = False
        for t in list(self.tasks):
            t.cancel()


# ---------------------------------------------------------------- routes
def _ws_url(request: Request) -> str:
    base = os.getenv("PUBLIC_URL") or str(request.base_url).rstrip("/")
    url = base.replace("https://", "wss://").replace("http://", "ws://").rstrip("/") + "/phone/ws"
    return url + (f"?t={guard.phone_token()}" if guard.phone_token() else "")


@router.api_route("/phone/answer", methods=["GET", "POST"])
async def answer(request: Request):
    """Vobiz asks this URL what to do with an incoming call: stream it to our WebSocket."""
    base = (os.getenv("PUBLIC_URL") or str(request.base_url)).rstrip("/")
    xml = ('<?xml version="1.0" encoding="UTF-8"?><Response>'
           '<Stream bidirectional="true" audioTrack="inbound" keepCallAlive="true" '
           'contentType="audio/x-mulaw;rate=8000" '
           f'statusCallbackUrl="{base}/phone/stream-status" statusCallbackMethod="POST">'
           f'{_ws_url(request)}</Stream><Hangup/></Response>')
    return Response(xml, media_type="application/xml")


@router.api_route("/phone/stream-status", methods=["GET", "POST"])
async def stream_status():
    return {"ok": True}


@router.api_route("/phone/hangup", methods=["GET", "POST"])
async def hangup():
    return {"ok": True}


@router.websocket("/phone/ws")
async def phone_ws(ws: WebSocket):
    from .main import GZ
    if not guard.phone_token_ok(ws.query_params.get("t")):
        await ws.close(code=1008)                   # not from our Vobiz app: refuse (protects paid credits)
        return
    active = sum(1 for c in LIVE["calls"].values() if c.get("active"))
    if active >= guard.MAX_CALLS:
        await ws.close(code=1013)                   # too many calls at once for a demo budget
        return
    await ws.accept()
    call = CallSession(ws.send_json, GZ)
    try:
        while True:
            if time.time() - call.started > guard.MAX_CALL_SECONDS:
                break
            msg = json.loads(await ws.receive_text())
            ev = msg.get("event")
            if ev == "start":
                await call.on_start(msg)
            elif ev == "media":
                await call.on_media((msg.get("media") or {}).get("payload", ""))
            elif ev in ("playedStream", "clearedAudio"):
                call.playing = False
            elif ev == "stop":
                break
    except WebSocketDisconnect:
        pass
    finally:
        call.close()


@router.get("/api/live")
def live(since: str | None = None):
    """Dashboard polls this to mirror the newest phone call."""
    if not LIVE["order"]:
        return {"call": None}
    c = LIVE["calls"][LIVE["order"][0]]
    return {"call": c, "phone_ready": bool(os.getenv("SARVAM_API_KEY"))}
