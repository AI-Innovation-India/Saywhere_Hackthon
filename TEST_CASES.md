# TEST_CASES.md — SayWhere

**Automated:** `python -m pytest -q` runs 132 tests (66 in Round 1). Manual: open http://localhost:8000.

| # | Input / situation | Expected behaviour | How checked | Result |
|---|---|---|---|---|
| 1 | Tamil: "Pillayar kovil pakkathula irukom" | Many temples fit, so it asks one clarifying question, then reads back the pin | Demo button 1 + test | Pass |
| 2 | Hindi: "Pammal bus stop ke paas, More supermarket samne" | Confident pin, read back in Hindi, "haan" confirms | Demo button 2 + test | Pass |
| 3 | First guess wrong, caller says "no" | That pin is excluded and never offered again; AI asks what else they see | Demo button 3 + test | Pass |
| 4 | Landmark not on our map ("Kapaleeshwarar kovil") alongside real ones | Unknown landmark ignored; pin follows the landmarks that agree; asks before confirming | `test_wrong_landmarks_are_ignored_not_trusted` | Pass |
| 5 | Two branches of the same bank | Picks the one consistent with the other landmark | `test_disambiguates_duplicate_banks` | Pass |
| 6 | Caller says "operator" / "human" | Immediate handoff with everything heard so far; AI goes silent | `test_caller_can_ask_for_a_human`, `test_after_handoff_the_ai_stays_silent` | Pass |
| 7 | 3 turns in a row with no usable landmark | Handoff to a human instead of looping | `test_handoff_after_three_turns_without_progress` | Pass |
| 8 | Speech recogniser confidence below 0.45 | "Please say it again"; the words are not used as a landmark | `test_unsure_speech_is_not_used_as_a_landmark` | Pass |
| 9 | Caller confirms the pin | Says the location is being sent; never claims the ambulance is coming; SMS labelled SIMULATED | `test_confirmation_never_claims_the_ambulance_is_coming` + UI check | Pass |
| 10 | Caller talks while the AI is speaking | AI stops at once and listens (Space key or ✋ Interrupt button) | Manual | To verify on your laptop |
| 11 | Silence for 8 s | AI nudges once: "Are you there?" | Manual | To verify |
| 12 | Sarvam key missing or failing | Falls back to browser speech automatically | Manual | To verify |
| 13 | Internet down | Engine, voice and demo buttons still work; map tiles blank | Manual | To verify |
| 14 | 500 synthetic calls per city (held out) | Confidently wrong ≤ 2% | `bench/run_benchmark.py --n 500 --seed 42 --city chennai\|bengaluru` | Chennai 85.8% within 100 m · 0.6% wrong-when-sure; Bengaluru 80.0% · 1.7% |
| 15 | 20–30 real recorded calls | Report the real number, whatever it is | `bench/run_real.py` | **Not done yet** |

| 16 | Landmark outside the map (Round 1: "Velachery bus stop"; Velachery is on the map since Round 2) | Says once that it can't find that place in its area, asks for something next to the caller; never repeats the same sentence; operator after 3 tries | `test_off_map_place_is_named_once_then_varied` | Pass |
| 17 | Computer has no Tamil / Indian-English voice | Speaks the English copy of each line, shows a 🔇 note; never silent | Chrome check on Dee's laptop | Pass |
| 18 | **Live guess while the caller is still talking** | Purple dashed marker moves as words arrive (~ms per update); never changes the conversation | `test_live_guess_from_half_a_sentence`, `test_live_guess_never_changes_the_call` | Pass |
| 19 | **Passer-by:** "I saw a man fall near X, I'm now 2 km ahead" | Pin = where they SAW it; read-back "The person who needs help is…"; SMS says PASSER-BY; asks them to go back or get someone to stay | `test_passer_by_is_flagged_and_read_back_differently`, `test_tanglish_passer_by` | Pass |
| 20 | **Second caller, same incident** (within 300 m, 45 min) | Linked to incident #1; "an ambulance is already on its way"; no second ambulance; SMS says SAME AS INCIDENT | `test_second_caller_is_linked_not_dispatched_again` | Pass |
| 21 | Two incidents far apart / an old one | Stay separate | `test_far_apart_incidents_stay_separate`, `test_old_incident_is_not_reused` | Pass |
| 22 | "Bus accident, many people" | Flags MORE THAN ONE PERSON for the operator to send more ambulances | `test_more_casualties_flagged` | Pass |
| 23 | **Outside city:** "accident on NH 32 near Thiruporur toll" | Asks nearest village + last km stone; hands to operator with highway, km and village clues | `test_rural_call_asks_for_village_and_km_stone_then_hands_off_with_clues` | Pass |
| 24 | **Pregnancy** | Prefers maternity / government hospitals over a nearer general clinic | `test_pregnancy_goes_to_maternity_even_if_farther` | Pass |
| 25 | **Accident** | 24/7 emergency hospital, never a clinic, eye or dental centre | `test_accident_goes_to_24x7_emergency_not_clinic` | Pass |
| 26 | Hospital capability only guessed from its name | Says "call ahead"; never claims it is verified | `test_guessed_capability_is_flagged_for_a_phone_call` | Pass |

| 27 | **Stranger on a highway, only trees** | Skips "name a shop"; asks road → last town + minutes + vehicle → km stone / petrol bunk / bridge / toll / railway gate; pins ±150 m at the petrol bunk | `test_call_stranger_on_highway_gets_pinned_and_confirmed` | Pass |
| 28 | No highway number, only "came from Chengalpattu 20 min on bike, going to Trichy" | Finds the road from the two towns; walks 15 km in the direction of travel | `test_call_no_road_number_only_towns_and_time` | Pass |
| 29 | Km stone "Chengalpattu 23" (+ village) | Walks 23 km along that road; village picks the right side | `test_km_stone_*` | Pass |
| 30 | Hectometre stone "23/4" | 23.4 km | `test_hectometre_stone` | Pass |
| 31 | FASTag / UPI SMS "Paranur toll 14:12" | Toll = start, minutes from the SMS time, travel forward | `test_fastag_*` | Pass |
| 32 | Km stone and travel time disagree by 18 km | Says they don't match and asks to re-read; never averages | `test_contradiction_*` | Pass |
| 33 | Two villages with the same name | The one on the named road | `test_village_name_shared_*` | Pass |
| 34 | Too little information | Hands to operator; never invents a "within 2 km" pin | `test_call_too_little_info_*` | Pass |
| 35 | Fenced dual carriageway | SMS says which side ("towards Trichy, check U-turn") | `test_carriageway_in_sms` | Pass |
| 36 | City area name only ("Velachery") | Area pin (±1.5 km), labelled AREA ONLY | `test_call_city_area_name` | Pass |

**Reply time:** shown on the operator screen for every turn. Engine time is about 1–15 ms; speech recognition and speech synthesis add the rest.

**Data honesty (hospitals):** OpenStreetMap lists 459 named health facilities around Pallavaram–Chromepet, but only 15 are tagged "emergency" and 3 "24/7". Everything else is guessed from names and marked "call ahead". A real deployment needs the state's own list (Tamil Nadu health department / National Health Facility Registry) with verified 24/7, maternity and trauma flags.

**Rural limits (say these before judges do):** tested on a synthetic highway, not yet on real calls; speed × time is ±35 %; OSM misses some petrol bunks and bridges; an unconscious or silent caller still needs the operator, cell-tower location (telecom) and a callback.
| 19 | Real Wispr Flow transcripts in Tamil script (5 lines, unedited) | Tamil script understood; misheard town asked again, never guessed | `tests/test_wispr_calls.py` | Pass |
| 20 | Long call, 4–5 sentences with two far-apart landmarks | "Are you closer to A or B?", then reads back the chosen one | `test_long_call_with_two_far_landmarks_asks_which_is_closer` | Pass |
| 21 | "near bus stop" / "near the temple" | "Which bus stop? Tell me its name"; answer used as the name | `test_plain_bus_stop_asks_which_one_by_name` | Pass |
| 22 | Same name in two areas ("Pillayar kovil") | "Which one: Chromepet or Pammal?" | `test_same_name_in_two_areas_asks_which_area` | Pass |
| 23 | After the pin: not breathing | Human operator (CPR guidance), SMS CRITICAL, nearest full emergency department | `tests/test_triage.py` | Pass |
| 24 | Bengaluru area named ("Forum Mall Koramangala") | Call switches to Bengaluru; Chennai calls never read back a Bengaluru place | `test_bengaluru_area_switches_city` | Pass |
| 25 | "I don't know this place, only trees" | Highway questions, not a bakery called "Palace" | `test_everyday_words_are_not_shop_names` | Pass |
| 26 | Mic blocked / busy / echo through speakers | One clear message, no loop; own voice ignored | Chrome on Dee's laptop | Pass |
| 27 | Traffic noise, Chrome vs Sarvam | Measure words heard and location accuracy at 10/5/0 dB | needs Sarvam key | **Not done yet** |
