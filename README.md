# SayWhere: speak landmarks, get an exact pin

India gives directions by landmarks, not addresses. Many emergency callers can't share GPS:
keypad phones, panic, no data, or a stranger on a highway who doesn't know where they are.
SayWhere listens to the caller in Tamil, Hindi, English or a mix. It finds the one spot where
all the landmarks fit and reads it back ("near the Murugan temple, opposite Surya Medical, correct?").
After a yes, the ambulance gets a confirmed pin, and SayWhere asks two quick questions for the crew.

Round 2 build for the Scaler × Wispr Flow "India Runs on Voice" hackathon. Theme: healthcare access.
All Round 2 changes are listed in [CHANGES.md](CHANGES.md).

**Demo video (3 min, Tamil · English · Hindi calls):** https://youtu.be/KJkxCRQCyOs

**Live link (until 2 Dec):** https://saywherehackthon-production.up.railway.app

- Every call starts in **Chennai**. To try Bengaluru, say a Bengaluru area or "Bangalore" in your first sentence
  ("accident near Forum Mall, Koramangala"); the call switches to Bengaluru's landmarks. Some names exist in both
  cities (Vijayanagar), so without an area or city word you get the Chennai one.
- Street-by-street routing is on for Chennai only on the live server (to fit its 1 GB memory). Bengaluru landmarks work.
- Voice uses Sarvam with a small daily cap. If the cap is reached, the app switches to Chrome's built-in voice.
  You can always type in the backup text box.

## Run it: one command, no keys needed
```
docker compose up
```
Open http://localhost:8000. The `.env` file is optional.

Without Docker: Python 3.11+, then `run.bat` (Windows) or `./run.sh` (Mac/Linux).
These restart the server by themselves when code or map data changes; just refresh the browser.

**With no keys, every core feature works:** the locator, the conversation, highway location,
ambulance routing, hospital choice and the operator console. Speech recognition uses Chrome's
built-in recogniser; the voice uses free neural Indian voices (`edge-tts`, needs internet) and
falls back to the browser's own voice when offline.

| Optional setting (`.env`, see `.env.example`) | Adds |
|---|---|
| `SARVAM_API_KEY` | Much better Tamil/Hindi speech recognition (trained on noisy Indian audio), automatic language detection, natural voices, the real phone line |
| `SAYWHERE_CITY` | Which city the map opens on and searches first: `chennai` (default) or `bengaluru` |
| `OPENAI_API_KEY` / `GEMINI_API_KEY` | Understands unusual phrasing |
| `GOOGLE_MAPS_KEY` | Google map tiles (OpenStreetMap / CARTO otherwise) |
| `OLA_MAPS_KEY` | Optional street-address lookup (Ola Maps) when a street is not in our local map. Off without a key |
| `NOMINATIM_GEOCODE=on` | Optional free OpenStreetMap address lookup (light use only; same data as our local map, small gain) |
| `PUBLIC_URL`, `PHONE_WS_TOKEN` (+ a Vobiz number) | Real phone line (see PHONE_SETUP.md) |

## Try it in 60 seconds
1. Click a **Demo call** button (Tamil / Hindi / English). A scripted caller runs through the real engine.
2. Or press **Call** and speak (Chrome, allow the microphone; earphones avoid echo):
   *"Accident aayiduchu, Murugan kovil pakkathula, Surya medical opposite"*
3. A caller who doesn't know where they are:
   *"I left Chengalpattu 20 minutes ago by car, going to Madurantakam"* → *"there is a petrol bunk here"*.
   SayWhere answers: "You are on NH32, about 20 km after Chengalpattu, near Bharat Petroleum. Correct?"
   On "no" it asks for another petrol bunk, km stone, bridge or toll, and never offers a rejected spot again.
4. Bengaluru: *"accident near Forum Mall Koramangala"*. Naming a Bengaluru area switches the call to Bengaluru.

## Where it works

| Area | Street-level landmarks | Notes |
|---|---|---|
| Pallavaram, Chromepet, Pammal, Chitlapakkam, Hasthinapuram | 486 | Original Round 1 area |
| Velachery, Guindy | 216 | Added in Round 2 |
| Central Bengaluru (Koramangala, Indiranagar, MG Road, Jayanagar) | 2,221 | Added in Round 2 |
| Chennai–Madurantakam highway (NH32 / GST Road) | road graph, km stones, tolls, fuel | Highway engine, Chennai only |

Beyond these hand-checked areas, the **whole of Chennai (11,096 places) and Bengaluru (31,901 places)** is
searched for strong name matches, and **~140 neighbourhoods** (Anna Nagar, Mylapore, Tambaram, Porur, Peenya,
HSR Layout…) are known as areas. Hospitals: 775 (480 Chennai, 295 Bengaluru). All map data is from OpenStreetMap
and stored locally, so the engine works offline. Each call searches **one city at a time**. When it cannot find
the exact spot, SayWhere says so, reads back the area and hands the call to a human operator.

## What it understands
- **Landmarks:** temples, shops, jewellers, malls, schools, bus stops, banks, hospitals… with "opposite",
  "near", "behind", "next to" mapped to distances. Misheard names are fine ("Pothisvarna" = Pothys Swarna Mahal).
- **Tamil written in Tamil script** (what Sarvam and Wispr Flow produce), including English words in
  Tamil letters ("ரெயில்வே ஸ்டேஷன் ஆப்போசிட்டு" = railway station opposite) and Tamil numbers.
- **Questions a human operator would ask:**
  - "Which bus stop? Tell me its name" when the caller only says "near the bus stop";
  - "Which Pillayar Koil: the one in Chromepet, or the one in Pammal?" when the same name is in two areas;
  - "Chromepet station and Pothys are a little apart. Are you closer to which?" when two named landmarks
    can't both be true;
  - corrections mid-sentence ("Pallavaram… illa illa, petrol bunk pakkathula").
- **Never sure on thin evidence:** a pin is only read back as certain when at least one *named, distinctive*
  landmark fits. Chains ("HDFC opposite Kotak") and unnamed places ("a bakery") always get one more question.
- **Home emergencies with a street address:** "Nehru Nagar, 3rd Street, door 12" is read back as
  "You are on 3rd Street, Nehru Nagar, door 12. Correct?" and the door number goes to the ambulance crew.
  A numbered street ("2nd Street", "3rd Cross") is only pinned inside the nagar the caller named, never just
  "somewhere in Velachery"; two streets of the same name → "which nagar?"; a street not on our map → it says so
  and asks for a landmark. It never guesses. Coverage depends on OpenStreetMap street names (good in most of
  Chennai, weaker in Bengaluru's Main/Cross grid).
- **Says what is NOT there:** "no temple, no bus stop" (கோயில் எதுவும் கிடையாது / koi mandir nahi) is never
  taken as a temple or a bus stop.
- **When the caller is the patient:** "I have chest pain" → "Can you breathe normally?"; "no" → critical + operator.
- **After the pin:** "What happened?" and "Is the person awake and breathing?" Not breathing goes
  straight to a human operator (CPR guidance) and the SMS is marked CRITICAL; the hospital is chosen from the answer.
- **Highways and villages:** road names ("GST road" = NH32), km stones, hectometre stones, tolls, bridges,
  rail gates, fuel; distance from "left X, N minutes ago by bike/car/bus"; time from a FASTag/UPI SMS.
- **Long, messy speech:** 3–5 sentences with pauses are taken as one message; it waits longer when a
  sentence is clearly unfinished ("we are near…").
- **Noise and echo:** a "Line: noisy/clear" meter; on noisy lines it waits longer before replying; its own
  voice coming back through the speaker is ignored. Chrome's built-in recogniser cannot be noise-filtered by
  a web page; with the Sarvam key the audio is recorded with noise suppression and echo cancellation.
- **Honest voice:** says once that it is an AI assistant, answers truthfully if asked "are you a robot?",
  and hands over to a human operator on request.

## Accuracy (reproducible)
```
python -m pytest -q                                              # 132 tests
python bench/run_benchmark.py --n 500 --seed 42 --city chennai   # or --city bengaluru
```
500 synthetic calls per city (30% of names misheard, 15% with no names), searched exactly as a live call is
(re-run 28 Nov; the default 300-call run gives Chennai 91.3% / 0.5% and Bengaluru 81.7% / 2.6%):

| | Chennai (702 places) | Bengaluru (2,221 places) |
|---|---|---|
| Within 100 m after read-back | 85.2% | 82.2% |
| First guess within 100 m | 82.0% | 76.4% |
| Median error | 32 m | 33 m |
| **Confidently wrong** | **0.9%** | **2.8%** |
| Reads back straight away / asks one question | 69% / 25% | 49% / 44% |
| Rough-area baseline (median error) | 1,796 m | 2,787 m |

Honest limits: the synthetic calls come from the same map the engine searches, so field accuracy needs
real recorded calls (`bench/run_real.py`). Bengaluru is harder: denser map, many chain branches, and no
Kannada aliases yet.

## How it works
```
speech ─► STT (Sarvam | Chrome) ─► Tamil script → Tanglish, numbers, corrections
  ─► landmark extractor (rules | optional LLM)
  ─► candidates per landmark in the caller's city (category + fuzzy/phonetic name + Tamil aliases)
  ─► score combinations: name match × distance fit for the spoken relation
     (highway path: road graph + km stones + travel time ± 35%)
  ─► sure? read back : ask ONE human-style question ─► yes/no ─► pin + SMS + hospital + 2 crew questions
```
| File | Role |
|---|---|
| `app/locate.py`, `app/extract.py`, `app/lexicon.py`, `app/translit.py` | Locator, landmark extraction, word lists, Tamil-script handling |
| `app/rural.py` | Highway engine (road graph, km stones, dead reckoning) |
| `app/dialog.py` | Conversation: read-back, questions, yes/no, crew questions, operator hand-off |
| `app/route.py` | A* ambulance routing (fastest vs ambulance-safe) on local OpenStreetMap roads |
| `app/phone.py`, `app/guard.py` | Phone line (Vobiz + Sarvam), rate limits, daily cost cap |
| `app/incidents.py` | Incident log, duplicate callers, hospital choice |
| `static/` | Caller phone + operator console (Leaflet map) |
| `data/` | OpenStreetMap data: landmarks, hospitals, roads, highway graph |
| `tools/` | Fetch and merge OpenStreetMap places for a new area |
| `bench/` | Accuracy benchmark and real-call scorer |

## Business model
A private number, sold B2B to private ambulance networks and hospitals first. 108/112 integration comes later.
The evidence that callers struggle to give their location is in `EVIDENCE.md`.

## Add your own area
```
python tools/fetch_pois.py --bbox 12.97,80.20,13.01,80.24 --out data/raw_myarea.txt
python tools/build_gazetteer.py data/raw_myarea.txt data/gazetteer.json
python tools/merge_places.py          # adds data/osm_named_places.txt without duplicates
```
bbox = south,west,north,east. Then add locality names to `AREAS` (and the city's words to `CITY_WORDS`)
in `app/lexicon.py`.

## Security notes
- Never commit `.env`; it is in `.gitignore`.
- `SARVAM_DAILY_LIMIT` caps paid Sarvam calls per day; requests are rate-limited per IP.
- `GOOGLE_MAPS_KEY` is sent to the browser, so restrict it by HTTP referrer in Google Cloud.
