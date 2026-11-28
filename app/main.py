"""SayWhere server.  Run:  uvicorn app.main:app --reload --port 8000  then open http://localhost:8000

Optional keys (put in a .env file or your shell):
  SARVAM_API_KEY   - Indian-language speech-to-text and voice (better than the browser's)
  OPENAI_API_KEY   - or GEMINI_API_KEY: smarter landmark understanding (rules are used if absent)
Without any key, everything still works using the browser's speech engine and the rule-based engine.
"""
from __future__ import annotations

import base64
import os
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .dialog import SAY, SESSIONS, Session, handle_turn, session_from_dict
from .kit import router as kit_router
from .locate import Gazetteer
from . import route as routing
from . import incidents
from . import rural
from . import guard
from . import calllog  # developer call log, off unless SAYWHERE_DEBUG_LOG=1
from .extract import extract
from .locate import locate

ROOT = Path(__file__).resolve().parent.parent


def _load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_env()
_gz_path = Path(os.getenv("GAZETTEER", ROOT / "data" / "gazetteer.json"))
if not _gz_path.exists():  # slim deploys ship only the raw OSM rows; build the gazetteer on start
    import sys as _sys
    _sys.path.insert(0, str(ROOT / "tools"))
    from build_gazetteer import main as _build
    _gz_path = Path("/tmp/gazetteer.json")
    _build(str(ROOT / "data" / "raw_pallavaram_chromepet.txt"), str(_gz_path))
GZ = Gazetteer(_gz_path)
app = FastAPI(title="SayWhere")
app.middleware("http")(guard.rate_limit_middleware)
app.include_router(kit_router)
from .phone import router as phone_router  # noqa: E402
app.include_router(phone_router)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.middleware("http")
async def always_fresh_page(request, call_next):
    """The browser must always load the current screen code (no stale copy after an update)."""
    resp = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/") or request.url.path == "/kit":
        resp.headers["Cache-Control"] = "no-cache"
    return resp


class Turn(BaseModel):
    session: str | None = None
    text: str = ""
    snapshot: dict | None = None   # the call's state, carried by the browser (works on serverless hosts)
    asr_conf: float | None = None  # speech recogniser's confidence for this utterance, if the browser gave one


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/kit")
def kit_page():
    return FileResponse(ROOT / "static" / "kit.html")


def _city_lang() -> str:
    from .lexicon import CITY_LANG
    return CITY_LANG.get(os.getenv("SAYWHERE_CITY", "chennai"), "en")


@app.get("/api/config")
def config():
    lat, lon = GZ.centre(os.getenv("SAYWHERE_CITY", "chennai"))
    return {"sarvam": bool(os.getenv("SARVAM_API_KEY")),
            "edge_tts": _has_edge_tts(),
            "default_lang": os.getenv("PHONE_LANG") or _city_lang(),
            "geocode": ("ola" if os.getenv("OLA_MAPS_KEY", "").strip()
                        else ("nominatim" if os.getenv("NOMINATIM_GEOCODE", "").strip().lower() in ("1", "true", "on", "yes") else "off")),
            "llm": bool(os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY")),
            "gmaps_key": os.getenv("GOOGLE_MAPS_KEY", ""),
            "centre": [lat, lon], "pois": len(GZ.pois), "city": os.getenv("SAYWHERE_CITY", "chennai"),
            "greet": SAY["greet"],
            "sarvam_usage": guard.sarvam_usage(),
            "debug_log": calllog.enabled()}


@app.get("/api/pois")
def pois():
    return [{k: p[k] for k in ("name", "category", "lat", "lon")} for p in GZ.pois]


@app.get("/api/road_grid")
def road_grid(bbox: str | None = None):
    """Return road segments inside the requested bbox (south,west,north,east), max 3 MB."""
    if bbox:
        try:
            s, w, n, e = (float(x) for x in bbox.split(","))
        except ValueError:
            return []
    else:
        s, w, n, e = routing.BBOX
    if s > n or w > e:
        return []
    gr = routing.graph_for((s + n) / 2, (w + e) / 2)
    if gr is None:
        return []
    lats, lons = gr.lats, gr.lons
    ci0, ci1 = int(s * 500) - 1, int(n * 500) + 1
    cj0, cj1 = int(w * 500) - 1, int(e * 500) + 1
    lines = []
    seen_edges = set()
    approx_bytes = 2
    max_bytes = 3 * 1024 * 1024
    for i in range(ci0, ci1 + 1):
        for j in range(cj0, cj1 + 1):
            for u in gr._grid.get(routing._grid_key(i, j), ()):
                ulat, ulon = lats[u], lons[u]
                if not (s <= ulat <= n and w <= ulon <= e):
                    continue
                for e_idx in range(gr.head[u], gr.head[u + 1]):
                    v = gr.edge_to[e_idx]
                    edge = (u, v) if u < v else (v, u)
                    if edge in seen_edges:
                        continue
                    seen_edges.add(edge)
                    seg = [[round(ulat, 5), round(ulon, 5)], [round(lats[v], 5), round(lons[v], 5)]]
                    approx_bytes += 42
                    if approx_bytes > max_bytes:
                        return lines
                    lines.append(seg)
    return lines


@app.post("/api/session")
def new_session():
    s = Session()
    SESSIONS[s.id] = s
    return {"session": s.id}


@app.post("/api/turn")
def turn(t: Turn):
    if t.snapshot:
        s = session_from_dict(t.snapshot)
    else:
        s = SESSIONS.get(t.session or "") or Session()
    SESSIONS[s.id] = s
    t0 = time.perf_counter()
    from .dialog import unsupported_lang
    calllog.log(t.session or s.id, "TURN_IN", raw=t.text, asr_conf=t.asr_conf, other_language=unsupported_lang(t.text or ""))
    try:
        from .translit import caller_text as _ct
        calllog.log(t.session or s.id, "NORMALISED", text=_ct(t.text or ""))
    except Exception:
        pass
    out = handle_turn(s, t.text, GZ, t.asr_conf)
    out["server_ms"] = round((time.perf_counter() - t0) * 1000)
    calllog.log(t.session or s.id, "UNDERSTOOD", **calllog.summarize_turn(out))
    calllog.log(t.session or s.id, "AI_SAYS", say=out.get("say"), say_en=out.get("say_en") if out.get("say_en") != out.get("say") else None, ms=out["server_ms"])
    return out


class Peek(BaseModel):
    text: str


@app.post("/api/peek")
def peek(p: Peek):
    """Live guess while the caller is still talking: runs the locator on the partial words.
    Read-only: it never changes the conversation, so a half-heard word can't trigger a read-back."""
    t0 = time.perf_counter()
    try:
        gz = GZ.for_city(os.getenv("SAYWHERE_CITY", "chennai"))
        ex = extract(p.text, gz.names_for_extract())
        r = locate(ex, gz)
    except Exception:
        return {"candidates": [], "status": "none"}
    cands = r.get("candidates") or []
    if not cands and (R := rural.get()):           # highway / village talk: try the rural engine too
        try:
            cands = rural.locate(p.text, R)["candidates"]
        except Exception:
            cands = []
    top = [{k: c[k] for k in ("lat", "lon", "confidence")} | {"landmarks": [lm["name"] for lm in c["landmarks"]]}
           for c in cands[:3]]
    return {"status": r["status"], "candidates": top, "rough": r.get("rough"),
            "heard": [m.text for m in ex.mentions], "server_ms": round((time.perf_counter() - t0) * 1000)}


@app.get("/api/rural_status")
def api_rural_status():
    rural.get()
    return rural.status()


@app.on_event("startup")
def _warm_up():
    """Start the one-time downloads (highways/villages, hospitals) as soon as the server starts."""
    rural.get()
    incidents.hospitals()
    import threading                                   # roads for the default city, in the background
    threading.Thread(target=routing.warm_up, args=(os.getenv("SAYWHERE_CITY", "chennai"),), daemon=True).start()


@app.get("/api/hospitals")
def api_hospitals():
    return incidents.hospitals()


@app.get("/api/incidents")
def api_incidents():
    return incidents.open_incidents()


@app.post("/api/incidents/reset")
def api_incidents_reset():
    incidents.reset_incidents()
    return {"ok": True}


class RoadReport(BaseModel):
    lat: float
    lon: float
    kind: str = "blocked"          # "blocked" or "narrow"


@app.get("/api/route")
def api_route(from_lat: float, from_lon: float, to_lat: float, to_lon: float, hour: int | None = None):
    """Fastest vs ambulance-safe route on real OpenStreetMap roads (A*)."""
    t0 = time.perf_counter()
    out = routing.plan((from_lat, from_lon), (to_lat, to_lon), hour)
    out["server_ms"] = round((time.perf_counter() - t0) * 1000)
    return out


@app.post("/api/road_report")
def api_road_report(r: RoadReport):
    """A driver reports a blocked or narrow road; every later route avoids it."""
    if r.kind not in ("blocked", "narrow"):
        return JSONResponse({"error": "kind must be blocked or narrow"}, status_code=400)
    return {"saved": routing.add_feedback(r.lat, r.lon, r.kind), "total": len(routing.load_feedback())}


SARVAM_LANG = {"ta": "ta-IN", "hi": "hi-IN", "en": "en-IN"}


@app.post("/api/stt")
async def stt(audio: UploadFile = File(...), lang: str = Form("unknown"), sid: str = Form("")):
    """Sarvam speech-to-text (code-mixed). Returns 501 if no key -> browser falls back."""
    key = os.getenv("SARVAM_API_KEY")
    if not key:
        return JSONResponse({"error": "no SARVAM_API_KEY"}, status_code=501)
    if not guard.sarvam_budget_ok():   # daily paid-credit cap reached: browser falls back to its free voice
        return JSONResponse({"error": "daily Sarvam limit reached"}, status_code=501)
    data = await audio.read()
    files = {"file": (audio.filename or "audio.webm", data, audio.content_type or "audio/webm")}
    form = {"model": os.getenv("SARVAM_STT_MODEL", "saarika:v2.5"),
            "language_code": SARVAM_LANG.get(lang, "unknown")}
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post("https://api.sarvam.ai/speech-to-text",
                             headers={"api-subscription-key": key}, data=form, files=files)
        j = r.json()
        calllog.log(sid or None, "SARVAM_STT", text=j.get("transcript", ""), lang=j.get("language_code"), bytes=len(data))
        return {"text": j.get("transcript", ""), "lang": j.get("language_code"), "raw": j}
    except Exception as e:  # never let the demo die on a network error
        return JSONResponse({"error": str(e)}, status_code=502)


class TTSIn(BaseModel):
    text: str
    lang: str = "en"
    sid: str = ""


EDGE_VOICES = {
    "ta": "ta-IN-PallaviNeural",
    "hi": "hi-IN-SwaraNeural",
    "en": "en-IN-NeerjaNeural",
}


def _has_edge_tts() -> bool:
    try:
        import edge_tts  # noqa: F401
        return True
    except ImportError:
        return False


async def _edge_tts_audio(text: str, lang: str) -> str:
    import base64
    import edge_tts

    voice = EDGE_VOICES.get(lang, EDGE_VOICES["en"])
    comm = edge_tts.Communicate(text, voice)
    chunks = bytearray()
    async for msg in comm.stream():
        if msg["type"] == "audio":
            chunks.extend(msg["data"])
    if not chunks:
        raise RuntimeError("empty edge-tts audio")
    return base64.b64encode(bytes(chunks)).decode("ascii")


@app.post("/api/tts")
async def tts(t: TTSIn):
    """Sarvam text-to-speech, with zero-key Edge neural voice fallback before browser speechSynthesis."""
    key = os.getenv("SARVAM_API_KEY")
    if key and guard.sarvam_budget_ok():
        model = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3")
        if model in ("bulbul:v1", "bulbul:v2"):         # retired by Sarvam (400 "deprecated", 28 Nov)
            model = "bulbul:v3"
        speaker = os.getenv("SARVAM_SPEAKER", "priya")
        if speaker == "anushka":                        # a v2-only voice
            speaker = "priya"
        body = {"text": t.text, "target_language_code": SARVAM_LANG.get(t.lang, "en-IN"),
                "model": model, "speaker": speaker}
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.post("https://api.sarvam.ai/text-to-speech",
                                 headers={"api-subscription-key": key}, json=body)
                if r.status_code == 400 and "speaker" in r.text.lower():   # unknown voice: use Sarvam's default
                    body.pop("speaker")
                    r = await c.post("https://api.sarvam.ai/text-to-speech",
                                     headers={"api-subscription-key": key}, json=body)
            audio = r.json()["audios"][0]
            calllog.log(t.sid or None, "TTS", engine="sarvam", lang=t.lang, model=model, speaker=body.get("speaker"))
            return {"audio": audio, "mime": "audio/wav", "provider": "sarvam"}
        except Exception as e:   # TEMP: why Sarvam's voice was skipped (28 Nov: calls fell back to Edge)
            calllog.log(t.sid or None, "SARVAM_TTS_FAIL", error=str(e)[:200],
                        status=getattr(locals().get("r"), "status_code", None),
                        body=(getattr(locals().get("r"), "text", "") or "")[:300])
    elif key:
        calllog.log(t.sid or None, "SARVAM_TTS_SKIP", reason="daily Sarvam budget reached")
    try:
        audio = await _edge_tts_audio(t.text, t.lang)
        calllog.log(t.sid or None, "TTS", engine="edge", lang=t.lang)
        return {"audio": audio, "mime": "audio/mpeg", "provider": "edge"}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=501)


# ---- TEMP debug log: the browser reports what the mic heard (interim words, finals, echo, stop, errors)
class ClientLog(BaseModel):
    sid: str = ""
    event: str
    data: dict = {}


@app.post("/api/debuglog")
def api_debuglog(c: ClientLog):
    if not calllog.enabled():
        return {"ok": False}
    calllog.log(c.sid or None, c.event[:20], **{k: v for k, v in (c.data or {}).items()})
    return {"ok": True}
