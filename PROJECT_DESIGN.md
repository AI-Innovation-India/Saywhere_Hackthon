# PROJECT_DESIGN.md — SayWhere

## 1. Overview
**One-line promise:** A caller on any phone describes where they are in their own words (Tamil, Hindi, English, mixed), and the 108 operator gets a pin the caller has confirmed.
**Target user (Round 2):** callers to a private ambulance network's SayWhere number (B2B first; 108/112 later). Originally: 108/112 emergency callers without GPS location (keypad phones, panicked callers, people calling for someone else) and the operators who take their calls.
**Problem evidence:** TN 108 handles ~12,500 calls a day. A CAG audit found triage above the 3-minute target in 47% of cases, and in the audited period only 3% of disconnected callers were called back. Indians give directions by landmarks, not addresses.

## 2. Job to be done
When I call for an ambulance and can't give an address, I want to describe what I can see, so the ambulance reaches me without a long back-and-forth.

## 3. MVP scope
**In:** voice in/out in Tamil, Hindi, English and mixed speech (incl. Tamil script) · landmark and relation extraction · map matching over 2,923 real OpenStreetMap places (Pallavaram–Chromepet, Velachery–Guindy, central Bengaluru; one city per call) · highway location (NH32) · spoken read-back with voice yes/no · human-style clarifying questions · two crew questions after the pin · caller can interrupt the AI · human handoff · operator map with A* ambulance routing · phone line (Vobiz + Sarvam).
**Out (deliberately):** real SMS, real dispatch, user accounts. See CHANGES.md for everything added in Round 2.

## 4. Primary flow
Call → caller speaks → engine extracts landmarks → map search → (clarifying question if needed) → read-back → caller says yes → pin and SMS sent to driver (**simulated**).
**On no:** that pin is excluded and the AI asks what else they see.

## 5. States the UI shows
Waiting · Locating · Clarifying · Confirming with caller · ✅ Location confirmed · 👤 Human operator.

## 6. Data
OpenStreetMap places fetched with Overpass (`tools/fetch_pois.py`), stored locally (`data/gazetteer.json`). Static and cached, so the demo runs offline. Map tiles need internet.

## 7. AI behaviour rules
- **The engine decides geography; no language model ever invents coordinates.** An optional LLM only extracts landmark mentions.
- **A pin is "confident" only when the evidence holds up:** every named landmark matched a real place, and each sits where the caller said it is. Otherwise the AI asks a question.
- **A landmark that contradicts the others is ignored, not trusted.**
- **Every pin is read back.** It stays "AI-estimated" until the caller says yes.
- **Never claim an action that didn't happen.** Confirmation says the location is being sent, not that the ambulance is coming. Dispatch and SMS are labelled SIMULATED.
- **If unsure, ask again:** low speech-recognition confidence means the AI asks the caller to repeat.
- **Hand over to a human** when the caller asks ("operator"), after 3 turns without progress, or if the engine fails. The operator gets everything heard so far.
- **The greeting says it is an AI assistant.**

## 8. Architecture
Browser (mic, speech synthesis, Leaflet map) → FastAPI (`/api/turn`) → `extract.py` (rules, optional LLM) → `locate.py` (combination scoring) → `dialog.py` (call state machine). Optional: Sarvam STT/TTS, OpenAI/Gemini extraction. Call state travels with the browser, so the app can run on serverless hosts.

## 9. Security and privacy
Keys stay server-side in `.env`. Nothing is stored after a call, and no audio is saved. Recording real test calls needs the speaker's consent.

## 10. Acceptance criteria
See `TEST_CASES.md`. Benchmark: `python bench/run_benchmark.py --n 500 --seed 42` (held out from tuning). Real calls: `bench/real_calls.csv` → `python bench/run_real.py`.

## 11. Known limitations
- Accuracy numbers come from synthetic calls until real recordings are scored.
- One 270-place zone.
- Browser speech recognition on real Tanglish is untested; Sarvam is recommended.
- No real telephony yet.
