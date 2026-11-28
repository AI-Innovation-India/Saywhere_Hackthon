# SayWhere – TODO

Deadline: Round 2 submit **30 Nov 2026, 11:59 pm** (target 8 pm). Code freeze: **29 Nov, 12 noon**.
Status: `[ ]` open · `[~]` in progress · `[x]` done

## A. Bugs found in Dee's voice test (28 Nov, 10:30) – Bengaluru call

Call: *"I'm in Bangalore, Electronic City. So I saw…"* → SayWhere: *"near **UB City**. Correct?"* → *"No, it's Electronic City and Train (Trane) Technologies, IBC National IBC Park"* → *"What else do you see near you?"*

- [x] **A1. Confidently wrong pin (critical).** "Electronic City" matched **UB City** only because both contain the word "city". A generic word must never pick a named place. Fix: add "city" (and similar suffix words) to the generic/suffix list so it can't drive a match on its own; add a regression test.
- [x] **A2. Electronic City is not in our data at all.** Bengaluru data covers only central Bengaluru (lat 12.92–12.99, lon 77.58–77.65). Electronic City, Whitefield, Hebbal, Yelahanka etc. are outside. Fix: add Bengaluru area names to AREAS (at least the big ones) so the caller's area is recognised; decide whether to pull more OSM places for those areas.
- [x] **A3. Unknown area should be said honestly.** When the caller names an area we have no data for, reply "I have Electronic City, tell me a landmark/road there" or hand off – not guess another place.
- [x] **A4. Correction ignored.** After "No, it's Electronic City…", the reply was a generic "What else do you see?". It should use the corrected area and ask for a landmark *in Electronic City*.
- [x] **A5. Confidence shown as 95% for a wrong, unconfirmed guess.** Top bar showed "95%" and status "Locating…" while the caller had said No. Confidence must drop after a "no", and must not show high % before the caller confirms.
- [x] **A6. UI shows ambulance + route before location is confirmed.** Ambulance, route and "Ambulance arrived" button were visible during "Locating…". Only show after the pin is confirmed.
- [x] **A7. Sentence cut mid-way.** "…Electronic City. So I saw" – the caller was cut off mid-sentence. "saw" should count as an unfinished word (wait longer) – add to UNFINISHED set; recheck PAUSE_MS.
- [ ] **A8. Speech-to-text mishears names.** "Trane Technologies" → "Train Technologies", park name garbled ("IBC National IBC Park"). This is Chrome's recogniser, not our code. Fix options: (a) fuzzy/phonetic match tolerates it (Train→Trane), (b) test Sarvam STT on the same sentence and compare, (c) show the heard text so the caller can correct it. Record which works.
- [x] **A9. Greeting language.** Dropdown says "Tanglish / English" but greeting was in Tamil script. Check: greeting should follow the selected language (or be bilingual on purpose).
- [ ] **A10. EMERGENCY box stays "—"** even though the caller started "So I saw…" – fine for now, but check it fills once the incident is said.

### Fixed 28 Nov (not yet pushed) – how
- A1: a city/area word alone ("city", "Bangalore", "Chennai") can no longer pick a place; multi-word names said exactly ("UB City") still match. Area words match whole words only ("Mysore city" ≠ "E City").
- A2/A3: 24 outer Bengaluru areas added. If an area has **no landmarks in our data**, SayWhere never searches the rest of the city: "You are somewhere in the Electronic City area. Correct?" → yes → ambulance to the area + operator for the exact spot.
- A4: "No, it's Electronic City" when we read back Electronic City = yes. Second time in a no-data area → operator, no loop.
- A5: confidence label now "NN% · guess, not confirmed" until the caller says yes.
- A6: the early ambulance (sent to the rough area on purpose) now shows "In the area · waiting for the exact spot", not "Ambulance arrived".
- A7: real cause = with a Sarvam key, recording was a **fixed 7-second window**. Now ends on a pause (same PAUSE_MS), max 30 s.
- A9: not a bug: dropdown was Auto at greeting (→ Tamil), Sarvam heard English and switched the dropdown. Greeting language now follows the city (see F).
- Benchmark: Chennai 90.0→90.7% (after read-back), Bengaluru 80.0→81.7%; confidently-wrong unchanged (0.5% / 2.6%). 139 tests pass.

## F. Language (28 Nov)
- [x] F1. Greeting language follows SAYWHERE_CITY: Chennai → Tamil, Bengaluru → English. `PHONE_LANG` in .env overrides (Dee's .env has `PHONE_LANG=ta` → remove it or Bengaluru also greets in Tamil).
- [x] F2. New greeting asks for what the caller SEES (the product idea), not an address: "SayWhere emergency line. I'm an AI assistant. Tell me what happened, and what you can see around you." (TA/HI too)
- [x] F3. Kannada/Telugu/Malayalam/Bengali script is detected and logged (`other_language=`); SayWhere replies in English.
- [ ] F4. Kannada replies + Kannada landmark names (Round 3).
- [ ] F5. Without a Sarvam key, Auto mode uses Chrome's English (en-IN) recogniser: Tamil/Hindi speech comes out as rough English spellings. Pick the language in the dropdown for Chrome, or use Sarvam (auto-detects).
- [ ] F6. Language is NOT chosen per caller's city mid-call: greeting is per server city; replies follow what the caller speaks from the first sentence.

## B. Today's voice tests (Dee) – write PASS/FAIL + what was heard
- [ ] B1. "I'm near Velachery bus stop, an old man fell down" → Velachery bus stop, then asks what happened
- [ ] B2. 4–5 sentences with 2–3 s pauses → nothing cut off
- [ ] B3. Press Stop mid-sentence → words so far are sent
- [ ] B4. Speaker on, no headphones → no echo answers
- [ ] B5. TV/fan noise → works or asks to repeat, never wrong pin
- [ ] B6. Tamil: "Pothys pakkathula irukken" → Pothys
- [ ] B7. Hindi: "Phoenix Mall ke paas hoon, koi gir gaya" → Bengaluru, Phoenix Mall
- [ ] B8. "Pillayar kovil pakkathula" → asks which area
- [ ] B9. Say "no", then correct → takes correction, no yes/no loop (**FAILED in A4**)
- [ ] B10. Highway: "GST road, km stone 32" → highway questions → pin
- [ ] B11. "Not breathing" → CPR handoff at once
- [ ] B12. Fresh `git clone` → `docker compose up` with **no .env** → app starts, "key not set" for Sarvam (ask a friend to do this on their machine)

## C. Round 2 deliverables
- [ ] C1. 3–5 real users (not Dee) do one call each, unaided. Record: finished? time? wrong pin?
- [ ] C2. Pitch deck PDF (text, not pictures): problem & solution · users + how many (addressable market: 108 call volumes TN/India, % with no address) · dependencies & what if costly/down (Chrome STT, Sarvam, edge-tts, OSM) · launch plan · Round 3 plan (phone line + dispatcher screen + 1 city)
- [ ] C3. Live link on Railway (optional) – must stay up till 2 Dec; watch Sarvam credit use
- [ ] C4. YouTube video ≤ 3 min (public/unlisted): live voice call, one Tamil call, ends with pin + ambulance. Record 2 takes.
- [ ] C5. Make GitHub repo public, keep public till Round 3 ends
- [ ] C6. Submit on portal by 30 Nov 8 pm (failed checks send it back to draft)

## D. Known limits (say them in the deck, don't hide)
- [ ] D1. Browser demo, not a real phone call (Round 3: phone number → same engine)
- [ ] D2. Chennai: Pallavaram/Chromepet + Velachery/Guindy only; Bengaluru: central only
- [ ] D3. Highway engine Chennai only
- [ ] D4. No Kannada names for Bengaluru
- [ ] D5. Tambaram station read back as Tambaram Sanatorium
- [ ] D6. No real recorded emergency calls tested (bench/run_real.py waiting for data)
- [ ] D7. Noise test Chrome vs Sarvam not done

## E. Temporary debug logging (added 28 Nov) – REMOVE before final submit
- [x] E1. Per-call log in `logs/<date>/<time>_<session>.log`: mic interim/final words, pauses, echo drops, Stop, errors, what was sent, how the AI normalised/understood it (mentions, top 3 places, confidence), what the AI said, which voice engine. Off with `SAYWHERE_DEBUG_LOG=0`.
- [ ] E2. Remove before submit: delete `app/calllog.py`, the `calllog.log` lines + `/api/debuglog` in `app/main.py`, `dlog(...)` calls in `static/app.js`, the `logs` volume in `docker-compose.yml`. (`logs/` is gitignored.)

## G. Call log 28 Nov 11:04 (Electronic City, voice, Sarvam) – findings
- [x] G1. Full 11 s sentence captured, ended on pause (7 s cut fixed). Area read back, "yes" → operator. Correct flow.
- [ ] G2. **Sarvam key is set but every reply was spoken by Edge, not Sarvam** → Sarvam TTS is failing silently. Logging added (`SARVAM_TTS_FAIL` / `SARVAM_TTS_SKIP`); next call shows why.
- [ ] G3. Caller said two areas ("Electronic City, Whitefield", 15 km apart): we took one silently. Should ask "Electronic City or Whitefield?"
- [ ] G4. Greeting was Tamil because server city = Chennai and dropdown = Auto; caller was in Bengaluru. Expected by design (greeting can't know the city before the caller speaks).
- [ ] G5. Map: no A* outside our road data (Electronic City) → route came from public OSRM. Dark map tiles looked empty – check the "Streets" layer. A* for full Chennai + Bengaluru → Antigravity (prompt in chat, 28 Nov).
