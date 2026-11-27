# SayWhere — speak landmarks, get an exact pin

India gives directions by landmarks, not addresses. Many emergency callers can't share GPS:
keypad phones, panic, no data, or a stranger on a highway who doesn't know where they are.
SayWhere listens to the caller in Tamil, Hindi, English or a mix. It finds the one spot where
all the landmarks fit and reads it back ("near the Murugan temple, opposite Indian Oil, correct?").
After a yes, it sends a confirmed pin to the ambulance.

Round 2 build for the Scaler × Wispr Flow "India Runs on Voice" hackathon. Theme: healthcare access.

## Run it: one command, no keys needed
```
docker compose up
```
Open http://localhost:8000. That's all. The `.env` file is optional.

Without Docker: Python 3.11+, then `run.bat` (Windows) or `./run.sh` (Mac/Linux).

**With no keys, every core feature still works:** the locator, the dialog, highway/rural
location, A* ambulance-safe routing, hospital choice, and the operator console. Features that need a key say
"key not set" and fall back: TTS uses **Edge Neural Indian voices** (`edge-tts`) with browser `speechSynthesis` as offline backup, and STT uses Chrome's built-in recogniser.

| Optional key (`.env`, see `.env.example`) | Adds |
|---|---|
| `SARVAM_API_KEY` | Better Tamil/Hindi speech-to-text and natural Indian voices; the real phone line |
| `OPENAI_API_KEY` / `GEMINI_API_KEY` | Understands unusual phrasing |
| `GOOGLE_MAPS_KEY` | Google map tiles (OpenStreetMap is used otherwise) |
| `PUBLIC_URL`, `PHONE_WS_TOKEN` (+ a Vobiz number) | Real phone line (see PHONE_SETUP.md) |

## Try it in 60 seconds
1. Click a **Demo call** button (Tamil / Hindi / English). A scripted caller runs through the real engine.
2. Or press **Call** and speak (Chrome, allow the microphone):
   *"Accident aayiduchu, Murugan kovil pakkathula, Surya medical opposite"*
3. Highway caller who doesn't know where they are:
   *"I left Chengalpattu 20 minutes ago by car, going to Madurantakam"* → *"there is a petrol bunk here"*.
   SayWhere answers: "on NH32, about 20 km after Chengalpattu, near Bharat Petroleum, correct?"
   If you say "no", it offers the next petrol bunk. It never offers a rejected spot again.

## What it understands
- **Town landmarks:** temples, shops, schools, bus stops, with "opposite", "near" and "behind" mapped to distances.
  It handles misheard names (fuzzy plus Tamil aliases) and asks **one** clarifying question when two spots fit.
- **Highways and villages:** road names ("GST road" means NH32), km stones ("Madurantakam 12"),
  hectometre stones, tolls, bridges, rail gates and fuel stations.
  It also works out distance from "left X, N minutes ago by bike/car/bus", and reads the time from a FASTag or UPI SMS.
  It flags contradictions, and the SMS tells the crew which carriageway (direction) the caller is on.
- **Ambulance-safe A\* routing & operator console:** Computes `fastest` vs. `ambulance-safe` (penalizing narrow lanes 4×) on `4,338` local OpenStreetMap road segments with an animated A\* search tree, offline vector street grid, live **🚧 Report blocked road** rerouting, 2-metre readable status cards, and an amber `Line: noisy` indicator.
- **Auto-detect language:** Automatically detects Tamil, Hindi, or English when using Sarvam STT.
- **Noisy lines:** an adaptive noise floor, and no barge-in on noisy calls.
- **Honest voice:** it says once that it is an AI assistant, answers truthfully if asked "are you a robot?",
  and hands over to a human operator on request.

## Accuracy (reproducible)
```
python bench/run_benchmark.py --n 500 --seed 42
python -m pytest -q          # 114 tests, including highway tests on real OpenStreetMap roads
```
Results on 500 synthetic calls (30% of names misheard, 15% with no names):
- **92% within 100 m after read-back**; 88% on the first guess.
- Median error 28 m.
- Confidently wrong only 0.8% of the time.
- Map: 486 named places (temples, shops, jewellers, halls, hospitals...) from OpenStreetMap.
- Rough-area baseline: 1,329 m.

Honest limit: the synthetic calls come from the same map the engine searches.
Field accuracy needs real recorded calls (`bench/run_real.py`).

## How it works
```
speech ─► STT (Sarvam | Chrome) ─► landmark extractor (rules | LLM)
  ─► candidates per landmark (category + fuzzy name + Tamil aliases)
  ─► score combinations: name match × distance fit for the spoken relation
     (highway path: road graph + km stones + travel time ± 35%)
  ─► top place + confidence ─► read back, or ask ONE question ─► yes/no ─► pin + SMS + nearest suitable hospital
```
| File | Role |
|---|---|
| `app/locate.py`, `app/extract.py`, `app/lexicon.py` | Town locator and word lists |
| `app/rural.py` | Highway/rural engine (road graph, km stones, dead reckoning) |
| `app/dialog.py` | Conversation: read-back, one question, yes/no, operator hand-off |
| `app/phone.py`, `app/guard.py` | Phone line (Vobiz + Sarvam), rate limits, daily cost cap |
| `app/incidents.py`, `data/hospitals.json` | Incident log and hospital choice |
| `data/*.json` | OpenStreetMap data: Pallavaram–Chromepet landmarks, Chennai–Madurantakam roads |

## Business model
A private number, sold B2B to private ambulance networks and hospitals first. 108/112 integration comes later.
The evidence that callers struggle to give their location is in `EVIDENCE.md`.

## Use your own area
```
python tools/fetch_pois.py --bbox 12.97,80.20,13.01,80.24 --out data/raw_myarea.txt
python tools/build_gazetteer.py data/raw_myarea.txt data/gazetteer.json
```
bbox = south,west,north,east. Then add locality names to `AREAS` in `app/lexicon.py`.

## Security notes
- Never commit `.env`. It is in `.gitignore`.
- `GOOGLE_MAPS_KEY` is sent to the browser, so restrict it by HTTP referrer in Google Cloud.
