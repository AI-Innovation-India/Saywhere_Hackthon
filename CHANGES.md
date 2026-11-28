# SayWhere: Round 2 changes

Everything below was built during the hackathon (Round 2, 24–30 Nov 2026), on top of the Round 1 prototype
(town landmark locator for Pallavaram–Chromepet, read-back, one clarifying question).
Numbers are from `python -m pytest -q` and `bench/run_benchmark.py --n 500 --seed 42 --city …`.

## 1. Understanding real callers
- **Tamil script input** (`app/translit.py`): Sarvam and Wispr Flow write Tamil in Tamil script, which the
  engine could not read (0 of 5 real Wispr transcripts worked). Tamil script → Tanglish, English loanwords in
  Tamil letters ("ரெயில்வே ஸ்டேஷன்"), number words in Tamil/English/Hindi ("பன்னெண்டு" = 12, "twenty" = 20),
  and mid-sentence corrections ("illa illa, adhu illa, …" keeps what follows).
- **Whole-word matching for Tamil**: "தீ" (fire) inside "பூதீஸ்வர்ண" no longer raises a false fire emergency.
- **Misheard names**: phonetic matching ("Pothisvarna", "Puthisvarnamagal" = Pothys Swarna Mahal); a strong
  name wins even when the caller's kind-of-place word differs.
- **Everyday words are not shop names**: "place" no longer matches "Cake Palace".
- **Hindi "gir gaya" = fall**; honorifics ("Sree", "Sri") stay part of a name; "SBI", "IOB" match their banks.

## 2. Asking like a human operator (`app/dialog.py`)
- "Which bus stop? Tell me its name" for a landmark with no name; the answer is taken as that place's name.
- "Which Pillayar Koil: the one in Chromepet, or the one in Pammal?" for the same name in two areas; the area
  the caller names is used to pick the branch.
- "Are you closer to A or B?" when two named landmarks are too far apart on the map to both be true.
- Never asks about a kind of place the caller just named; the same place mapped twice counts as one.
- An area inside the map ("Pallavaram flyover") → "Which shop, temple or bus stop is next to you?",
  not highway questions. Outside the map (Porur, Perungalathur) → area read-back, ambulance to the area,
  human operator for the exact spot.
- A caller who names town landmarks while also saying "GST road" or "I was driving" stays on the street map.
- After "no" to a highway pin: asks for another petrol bunk, km stone, bridge or toll.
- **Two crew questions after the pin** (ambulance already sent): "What happened?" and "Is the person awake and
  breathing?". Not breathing → human operator for CPR guidance, SMS marked CRITICAL, nearest full emergency
  department. Chest/TB, mental-health and leprosy hospitals are never the default.
- Duplicate-incident window 45 → 15 min; repeat callers are told an ambulance is already on its way.

## 3. Never sure on thin evidence (`app/locate.py`)
A pin is only read back as certain when at least one **named, distinctive** landmark (fewer than 3 in the
city) fits. Chains ("HDFC opposite Kotak") and unnamed places always get one more question.
Bengaluru confidently-wrong: 4.5% → 1.7%; Chennai 0.9% → 0.6%.

## 4. Map coverage: one city at a time
- Named places from OpenStreetMap: shops, jewellers, textile shops, marriage halls, restaurants, parks
  (`data/osm_named_places.txt`, `tools/merge_places.py`): 270 → 486 in Pallavaram–Chromepet.
- **Velachery/Guindy** (216 places) and **central Bengaluru** (2,221 places); hospitals 459 → 775.
- Each call searches **one city** (`SAYWHERE_CITY`, default `chennai`); naming a Bengaluru area switches the
  call. Mixing all cities in one search made common names collide (confidently wrong 0.8% → 5.7%).
- The map opens on the active city's centre. The highway engine runs only for Chennai.

## 5. Voice in and out (`static/app.js`, `app/main.py`)
- **Long speech**: the mic stays open through pauses; the message is sent after ~2.4 s of silence, longer when
  the sentence is unfinished ("we are near…"). Stop mid-sentence sends what was heard.
- **Echo**: SayWhere's own voice coming back through the speaker is ignored ("I'm" = "I am").
- **Noise**: "Line: noisy/clear" meter; waits longer on noisy lines; the Sarvam path records with noise
  suppression, echo cancellation and auto gain. (Chrome's built-in recogniser cannot be filtered by a web page.)
- **Mic problems**: blocked mic, busy mic (another app), no internet → one clear message, no endless retry loop.
- **Voice without keys**: `edge-tts` neural Indian voices (Tamil, Hindi, English; needs internet), falling back
  to the browser voice; Sarvam voices when the key is set.
- **Auto language detection** with Sarvam; greeting language from `PHONE_LANG`.
- "Are you there?" repeats a pending yes/no question instead of a generic prompt; it no longer interrupts a
  caller who is still talking.

## 6. Operator console and phone screen (`static/index.html`, `static/style.css`)
- Phone-call style caller panel (large Call / Speak / End buttons, pulsing "Listening" ring).
- Operator cards readable from 2 metres, red only for emergencies, WCAG AA contrast, keyboard focus,
  reduced-motion support, works from 1366×768 down to phone width.
- Dark map with the A* route search drawn live, fastest vs ambulance-safe route, "Report blocked road".
- No "108" branding: SayWhere is its own number; the demo line says "Real emergency? Call 108."

## 7. Running and testing
- `docker compose up` with no keys; `run.bat` / `run.sh` restart the server by themselves on code changes.
- Tests: 66 (Round 1) → **132**, including the real Wispr transcripts, human-style calls, highway calls on
  real roads, crew questions, city switching.
- Benchmark per city (`--city chennai|bengaluru`); results in the README.

---

## 6. Full Chennai & Bengaluru A\* Routing + Viewport Road Grid
- **Files**: `tools/fetch_city_roads.py`, `app/route.py`, `app/main.py`, `static/app.js`, `tests/test_route.py`, `data/roads_chennai.json.gz`, `data/roads_bengaluru.json.gz`
- **Tiled City Road Fetcher (`tools/fetch_city_roads.py`)**: Downloads drivable OSM roads in `3×3` tiles for all of Chennai (`443,947` nodes, `113,346` ways → `6.34 MB` gzip) and Bengaluru (`623,063` nodes, `181,556` ways → `9.20 MB` gzip), both well under `25 MB`.
- **Compact Lazy `RoadGraph` (`app/route.py`)**: Replaced string-keyed Python dicts/tuples with a Compressed Sparse Row (CSR) C-array graph (`array('f')` coordinates, `array('I')` / `array('B')` / `array('H')` edges), cutting memory with both cities loaded from `628.4 MB` down to `~306.6 MB` RSS (under Railway's `450 MB` limit). Loads one city lazily via `lexicon.city_of(lat, lon)` on first route request; keeps OSRM as fallback outside both cities.
- **Viewport-Filtered `/api/road_grid` (`app/main.py`, `static/app.js`)**: `/api/road_grid?bbox=...` returns only road segments inside the current map view (capped at `3 MB`), and `static/app.js` refreshes it on `moveend` only at `zoom >= 14`.
- **Tests (`tests/test_route.py`)**: Added Tambaram + Electronic City A\* routing tests and `/api/road_grid` bbox/size-cap test.

---

## 7. Full Chennai & Bengaluru Landmarks + Indexed Lazy Gazetteer
- **Files**: `tools/fetch_city_places.py`, `tools/build_gazetteer.py`, `app/locate.py` (`Gazetteer`), `bench/run_benchmark.py`, `data/gazetteer_chennai.json.gz`, `data/gazetteer_bengaluru.json.gz`
- **Tiled City Landmark Fetcher (`tools/fetch_city_places.py`)**: Downloads named OSM landmarks in `3×3` tiles for Chennai (`11,394` places → `0.24 MB` gzip) and Bengaluru (`32,892` places → `0.65 MB` gzip), preserving `data/gazetteer.json` unchanged (`2,923` places).
- **Category Mapping (`tools/build_gazetteer.py`)**: Extended `CAT_MAP` for `atm`, `restaurant`, `fast_food`, `cafe`, `hotel`, `attraction`, `park`, `company`, `station`, defaulting unmapped tags to `"shop"`.
- **Indexed Lazy `Gazetteer` (`app/locate.py`)**:
  - `for_city()` lazily loads `data/gazetteer_{city}.json.gz`.
  - Added spatial grid (`_grid`), category index (`_by_cat`), `O(1)` token index (`_tok_idx`), and phonetic-prefix index (`_pkey_idx`) so `candidates_for()` and `places_near()` avoid full-list scans; capped `names_for_extract()` to `900` entries for large city gazetteers.
  - Measured `/api/turn` latency: Chennai `p50=103.4 ms / p95=134.6 ms`, Bengaluru `p50=165.5 ms / p95=245.7 ms`; RSS `194.8 MB` (Chennai roads + both gazetteers) and `306.7 MB` (both cities loaded).
- **Benchmark Flag (`bench/run_benchmark.py`)**: Added `--gazetteer <file>` to run against `data/gazetteer.json` (`OLD Chennai: 90.3%`, `OLD Bengaluru: 81.3%`) or the full-city sets.

---

## 8. Two-Tier Gazetteer (`PLACES=tiered`), Category Refinement & Curated Merge
- **Files**: `tools/build_gazetteer.py`, `tools/fetch_city_places.py`, `app/locate.py`, `requirements.txt`, `tests/test_human_calls.py`, `data/gazetteer_chennai.json.gz`, `data/gazetteer_bengaluru.json.gz`
- **Category Mapping (`tools/build_gazetteer.py`, `tools/fetch_city_places.py`)**: Mapped OSM `shop=*` values (`clothes`/`fabric`/`saree`/`boutique`/`fashion` → `textile`, `jewelry` → `jewellery`, `supermarket`, `bakery`, `pharmacy`) plus name/brand rules (`silks`/`textiles`, `jewellers`/`swarna`/`gold`, `mahal`+`pothys`/`jewel`), dropping Chennai `shop` count from `3,294` to `3,092`.
- **Curated Superset Merge**: Merged all `2,923` hand-checked rows from `data/gazetteer.json` into `data/gazetteer_chennai.json.gz` (`11,096` places, `0.23 MB`, `702/702` curated Chennai places present) and `data/gazetteer_bengaluru.json.gz` (`31,901` places, `0.63 MB`), deduplicating same name within `150 m`.
- **Two-Tier `Gazetteer` (`app/locate.py`)**: Added `PLACES=tiered|curated|full` (default `tiered`). Tier 1 searches the hand-checked set; Tier 2 (`data/gazetteer_{city}.json.gz`) is queried only for named mentions with no Tier 1 match `>= WEAK_MATCH` within the named area (`area_centre`). Unnamed mentions never use Tier 2.
- **Dependencies & Tests**: Added `tzdata>=2024.1` to `requirements.txt` (fixing Windows `ZoneInfo("Asia/Kolkata")` test) and updated the 4 specified tests in `tests/test_human_calls.py` (`144 passed, 1 failed` due to `app/translit.py` mapping `"போத்திஸ்வர்ண மஹால்"` to `"pothys kalyana mandapam"`).

---

## 9. Street-Address Geocoding Fallback (Ola Maps + Zero-Key Nominatim)
- **Files**: `app/geocode.py` (new), `app/dialog.py`, `app/main.py`, `.env.example`, `README.md`, `tests/test_geocode.py` (new)
- **Geocoder (`app/geocode.py`)**:
  - `geocode_address(text, city, area, door, sid)` queries **Ola Maps** (`https://api.olamaps.io/places/v1/geocode`) when `OLA_MAPS_KEY` is set, or **OpenStreetMap Nominatim** (`https://nominatim.openstreetmap.org/search`, zero API key) when `NOMINATIM_GEOCODE=on`.
  - Enforces `2.5 s` timeout, in-memory query cache, `OLA_DAILY_LIMIT=300` cap, and `GEOCODE_FAIL` logging via `app/calllog.py`.
  - `safe_to_use()` rejects locality centroids (`locality`/`other`), results `> 30 km` from `CITY_CENTRES`, wrong-locality matches (`partial_ratio < 85`), and pins `> 1.5 km` from a confident landmark.
- **Dialog Hook (`app/dialog.py`)**: `_try_geocode()` runs inside `_use_street()` only when `st["status"]` is `"none"`, `"ambiguous"`, or `"unique"` with `radius_m > 450` and no door number; reads back the caller's street + door for `"yes"` confirmation and appends `ADDRESS (geocoded): ...` to `sms_text()`.
- **Config & Docs (`app/main.py`, `.env.example`, `README.md`)**: `/api/config` reports `"geocode": "ola" | "nominatim" | "off"`; documented `OLA_MAPS_KEY=` and `NOMINATIM_GEOCODE=`.
- **Tests (`tests/test_geocode.py`)**: 7 mocked-HTTP tests covering no-key, Koramangala door 22, wrong locality, centroid rejection, landmark conflict, timeout/500, and Nominatim fallback (`161 passed` across full `pytest -q`).
