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

## H. Call log 28 Nov 12:25 (Tamil, Chennai Silks Velachery) – fixed, not pushed
- [x] H1. Sarvam wrote Tamil script: "சென்னை சில்க்" → "sennai silk", "வளைச்செரி" → "valaicheri" → nothing matched, 3 tries → operator. Fixed: Tamil-script place names (Chennai, Velachery + misheard forms, Pallavaram, Guindy, Tambaram, Adyar, T Nagar…), "silk" = textile shop, areas matched by sound ("valaicheri" = Velachery), multi-word names by sound. First sentence now → "You are near Chennai Silks. Correct?"
- [x] H2. Sarvam voice never played: **bulbul:v2 is retired by Sarvam** (400 "deprecated"). Now bulbul:v3, speaker priya (v2's "anushka" doesn't exist in v3). Dee's .env updated (also PHONE_LANG cleared).
- Benchmark: Chennai 91.0% / confidently-wrong 0.5%; Bengaluru 81.3% / 2.5% (was 2.6%). 144 tests.

## I. Call log 28 Nov 12:44 – fixed, not pushed
- [x] I1. Sarvam voice now works (bulbul:v3, priya) ✅
- [x] I2. "landmark vanthu pathinganna Velachery Chennai Silks" → name read as "pathinganna velachery chennai" → "Which Velachery?" loop. Fixed: area said before a real name is the area, not the name; every repeat of the area is skipped; spoken fillers (pathinganna, vanthu, landmark) ignored. Now → "near Chennai Silks. Correct?" first turn.
- [x] I3. Second voices: after the caller speaks, only sound near the caller's own loudness keeps the recording open (bystander/TV can't drag the turn on); logged as far_voice_ms. Background words still reach Sarvam: only landmark/emergency words are used, and the read-back is the safety net.
- [ ] I4. Not done: real speaker separation (Sarvam diarization is batch-only, not live). Round 3.

## J. Call log 28 Nov 12:55 – cut off while still talking (fixed, not pushed)
- [x] J1. Cause: my second-voice rule (I3) treated the caller's own softer words as "someone else" (far_voice_ms=600 in the cut turn), and the Sarvam path ended a turn after only 1.8 s of quiet. Now: 2.4 s of real quiet ends a turn; any sound keeps it open (a quieter voice for at most 4 s past the caller's last clear words). Log adds longest_pause_ms to tune PAUSE_MS from real calls.
- [ ] J2. Sarvam misheard "மயக்கம் போட்டு விழுந்துட்டாரு" as "மாய்க்க மட்டும் வீண்ட்டாரு" → condition not recognised (call still went right: asked "awake and breathing?").

## K. Gaps after "aama" + voice tests in Chrome (28 Nov 13:02 log) – fixed, not pushed
- [x] K1. One-word "ஆமா. கரெக்ட்." recording stayed open **14 s**: room noise slowly counted as the caller (caller loudness faded in the rule). Now the noise floor follows the last 1.5 s and the caller's loudness never fades.
- [x] K2. Yes/no answers (read-back, "awake and breathing?") end after 1.4 s quiet, descriptions after 2.8 s (real pauses up to 2.0 s seen).
- [x] K3. Auto-gain OFF on our mic stream: it boosted a far bystander to caller loudness as soon as the caller paused.
- [x] K4. Automated voice test in real Chrome (fake mic playing speech files, tools/voice_test/): yes-answer, 1.5 s and 2 s mid-sentence pauses, fan noise, fan throughout, bystander −16 dB, trailing off → all end 2.8 s after the caller's last word, none cut; bystander −16 dB ends 6.7 s after. Known limit: a bystander as close as −12 dB keeps the turn open (up to 30 s cap).
- [ ] K5. Reply gap after the caller stops = pause (1.4 / 2.8 s) + Sarvam STT ~0.5 s + Sarvam voice ~1.5–2.3 s. Voice generation is the biggest part; streaming TTS = Round 3.
- [ ] K6. Dee: check caller_peak in the log with auto-gain off on the laptop mic (if < 0.05, quiet callers may not be detected).

## L. Call log 28 Nov 13:36 – fixed, not pushed
- [x] L1. **Double AI voice**: the 8–11 s "Are you there?" timer fired while a quiet caller was still recording (auto-gain off → "இல்ல" not detected) → it spoke "are you there" AND sent the recording → reply spoken on top. Now: only the newest line plays; the nudge never fires while the mic hears sound; if it fires, that recording is dropped. Speech threshold lowered for quiet mics (caller_peak was 0.045).
- [x] L2. **Wrong pin "Ramraj Cotton"**: caller in Velachery said Chennai Silks; our map's only Chennai Silks is in Chromepet (9 km). Engine searched the whole city, then asked "supermarket?", then guessed another textile shop. Now a named place found only >4 km from the area the caller named is never used: "I can't find Chennai Silks in the area I cover…". Chennai 91.0→90.3% (safer refusals), confidently-wrong unchanged 0.5%.
- [x] L3. "வெளச்செடி" (velachedi) recognised as Velachery and kept out of the shop name; "." ends a name; fillers ana/intha/angathan ignored; said back as "Velachery" (not "Velacheri").
- [ ] L4. **Map data gap**: only 2,923 landmarks (Pallavaram/Chromepet, Velachery/Guindy, central Bengaluru). Big shops like Chennai Silks Velachery are missing. Option: full-city OSM landmark download (Antigravity, like roads) + faster name index.
- [ ] L5. First reply in L2 case says "Okay, Velachery. Which shop…" without saying Chennai Silks isn't on our map (second reply does).

## M. Full-city landmarks (Antigravity + fixes, 28 Nov) – not pushed yet
- [x] M1. Two tiers: hand-checked places first; full-city OSM (Chennai 11,096 / Bengaluru 31,901) only for a named place with a STRONG name match. PLACES=tiered|curated|full.
- [x] M2. "Adyar Bakery" no longer read as area Adyar (was the Chennai 1.8% wrong-pin source). "sennai" = Chennai by sound. Pothys Swarna Tamil spelling fixed.
- [x] M3. Full-city names found when said loosely: "Phoenix Marketcity" = Phoenix Market City, "Infosys gate" = Infosys Gate 6 (first-word index, fast). Big areas (Whitefield 7 km, Electronic City 5 km) have a wider radius.
- [x] M4. "Indian Oil + HDFC opposite" asking "which Indian Oil?" is correct: two Indian Oil/HDFC pairs ~3 km apart, neither actually opposite.
- Bench: Chennai 91.3% / wrong 0.5%; Bengaluru 81.7% / 2.6% (no new wrong pins). p95: Chennai 116 ms, Bengaluru 222 ms. 146 tests.

## N. Calls 28 Nov 17:33 (Dee) and 17:36 (Dee's wife) – fixed and pushed
- [x] N1. "நோயாளி" (formal "patient") sounded odd → "அவங்க" (them) in all Tamil lines.
- [x] N2. Wife: "ஸ்டொமக் பெயின்… ஹாஸ்பிட்டலுக்கு போகணும்" not seen as an emergency → English medical words in Tamil script + "severe pain / illness" type.
- [x] N3. A helper prompting ("லொகேஷன் சொல்லு டி") got glued into the shop name → "sollu/di/location…" ignored.
- [x] N4. "You are somewhere in the Chennai area" (whole city as a pin) → a city name alone is never a pin.
- [x] N5. In read-back, a caller repeating a place ("சென்னை சில்க்ஸ்") got "say yes or no" → now treated as more location detail.
- [x] N6. Home emergencies with a street address ("Nehru Nagar 3rd Street, door 12"): street matched from our road data (app/streets.py), read back with the door number, door number in the crew SMS. Long road without a door → asks for a landmark; two streets of that name → asks which nagar; unknown street → says so, never guesses.
- [x] N7. Caller IS the patient ("எனக்கு…") → asks "Can you breathe normally?"; "no" → CRITICAL + operator.
- [x] N8. SAFETY: two home patients on the same street were merged as one incident ("ambulance already on its way"). Now only road accidents / fires merge, and never across different door numbers.
- [x] N9. Bug found by benchmark: a place listed twice in the map data was counted twice (over-confident pin). Fixed.

## O. Call 28 Nov 18:35 (pregnancy, street + nagar + door number) – fixed
- [x] O1. "Ambulance has left" said before the location was known → removed; asks for a landmark honestly.
- [x] O2. Tamil "பிரெக்னன்சி" heard as general pain → pregnancy / labour.
- [x] O3. Door numbers like "7B" not read; numbered street ("2nd Street") pinned 2.6 km away → only inside the nagar named.
- [x] O4. "No temple, no bus stop" became a temple and a bus stop → negation understood (ta/en/hi).
- [x] O5. After End call the AI kept speaking + nudged → End stops voice, mic and timers.
- [x] O6. "My father fell" → "My Father Shop"; Anna Nagar → Krishna Nagar; 80+ big areas added (exact match only).
- [ ] O7. Street addresses in Bengaluru's Main/Cross grid and streets missing from OSM: needs Ola/Mappls key (code ready, app/geocode.py). Round 3.
- [ ] O8. Apartment names ("Narayana Garden apartment") are not on our map.
- [x] O9. Hindi in Devanagari (what Sarvam writes) found no places at all → Devanagari converted to Latin like Tamil; known Hindi words kept.
