# SayWhere — Complete Change Log

Repository: `https://github.com/AI-Innovation-India/Saywhere_Hackthon` (`main`)

---

## 1. Phone Call Screen UI, Accessibility & 2-Metre Operator Console
- **Files**: `static/index.html`, `static/style.css`
- **Caller Phone Panel**:
  - Styled `#btn-call`, `#btn-mic`, and `#btn-end` as large circular call-screen buttons (`80px`/`88px` desktop, `68px`/`76px` laptop, `72px`/`80px` mobile).
  - Added `.mic.listening` pulsing ring animation (`@keyframes mic-pulse`) and a `"Listening…"` CSS `::after` badge.
- **2-Metre Operator Console**:
  - Enlarged `.stat-card` typography (`clamp(18px, 1.6vw, 24px)` values, `12px` bold uppercase labels) with WCAG AA contrast via CSS variables in `:root`.
  - Reserved red strictly for emergencies (`.stat-emergency`, `.eta` ambulance badge, active `#btn-end`), switching the header `.dot` to green and `.mic.listening` to blue.
- **`Line: noisy` Amber Indicator**:
  - Styled `#pill-line:not(.on)` in amber (`--amb`, `--amb-border`, `--amb-bg`) while `.pill.on` remains green.
- **Responsive Layout & Overflow Fix**:
  - Desktop (`1366×768` / `1366×650`): Locked `body`/`main`/`.phone` to `100vh` with `overflow: hidden` so `#chat` scrolls internally without clipping controls or bottom panels (`HEARD`, `TOP LOCATIONS`, `DISPATCH`).
  - Mobile (`≤ 900px`): Stacked caller panel on top, operator console and map below, `2`-column `.stats` grid.
- **Accessibility & Standards**:
  - Semantic HTML5 (`<header>`, `<main>`, `<section>`, `<article>`, `<h1>`, `<h2>`, `<p>`), `aria-label`s, `aria-live="polite"`, `:focus-visible` outlines, 8px spacing grid, and `@media (prefers-reduced-motion: reduce)`.

---

## 2. Dark Vector Map, Animated A\* Search Tree & Map HUD
- **Files**: `app/route.py`, `app/main.py`, `static/app.js`, `static/index.html`, `static/style.css`
- **A\* Search Tree Export (`app/route.py`)**: `RoadGraph.astar()` returns `explored_edges` (up to `1,500` tree edges in exploration order).
- **Offline Vector Street Grid (`app/main.py`, `static/app.js`)**: Added `GET /api/road_grid` serving all `4,338` local OpenStreetMap road polylines from `data/roads.json` so the dark street grid renders even without external map tiles.
- **Dark Basemap & HUD (`static/app.js`, `static/index.html`, `static/style.css`)**:
  - Set CARTO **Dark** as the default basemap (`Streets` and `Satellite` remain in the layer switcher).
  - Added `animateSearchTree()` to progressively draw explored A\* road segments in glowing cyan (`#38bdf8`), highlight the optimal ambulance route in neon green (`#22c55e`), and display `#map-hud` (`A* JUNCTIONS`, `ROUTE`, and legend).
  - Verified live **🚧 Report blocked road** mid-trip rerouting in Chrome.

---

## 3. Voice Pipeline, Zero-Key Neural TTS & Auto Language Detection
- **Files**: `requirements.txt`, `app/main.py`, `static/app.js`, `static/index.html`, `app/dialog.py`
- **Zero-Key Human-Sounding TTS (`edge-tts`)**: Added `edge-tts>=6.1` fallback (`ta-IN-PallaviNeural`, `hi-IN-SwaraNeural`, `en-IN-NeerjaNeural`) when `SARVAM_API_KEY` is not set (before falling back to browser `speechSynthesis` if offline).
- **Voice Turn-Taking Fixes (`static/app.js`)**:
  - Increased `PAUSE_MS` from `1700` ms to `2400` ms to avoid cutting off mid-sentence.
  - Fixed `Sarvam` `recordForSarvam()` vs `armSilence()` race condition (`7s` recording vs `11s` silence timer, clearing timers on stop) and detached `recog = null` in `stopListening()` so async `onend` never triggers double voices or blocks the next turn.
  - Added a `15s` safety timeout in `playAudio()`.
- **Auto-Detect & Regional Greeting (`static/index.html`, `app/main.py`, `static/app.js`)**:
  - Added `Auto-detect (TA / HI / EN)` as the default `#lang` option (sending `"unknown"` to Sarvam STT and updating `#lang` from the detected `language_code`).
  - Exposed `default_lang` from `PHONE_LANG` in `/api/config` so auto-detect greets in the region's language (Tamil `"ta"` by default) before adapting to the caller.
- **Natural Emergency Phrasing (`app/dialog.py`)**: Replaced `"Mm."` / `"ம்ம்."` / `"हम्म।"` in `SAY_ALT["what_else"]` with calm, reassuring prompts.

---

## 4. Duplicate Incident Window & Multi-City Expansion
- **Files**: `app/incidents.py`, `app/dialog.py`, `data/gazetteer.json`, `data/hospitals.json`, `app/lexicon.py`, `app/locate.py`
- **Duplicate Incidents**: Reduced `DUP_WINDOW_S` from `45` minutes to `15` minutes and updated `confirmed_dup` so callers aren't told to stay on the line indefinitely.
- **Velachery & Bengaluru Data**: Fetched and merged `216` Velachery landmarks and `2,240` Bengaluru landmarks (`2,923` total POIs in `data/gazetteer.json`), `316` hospitals (`775` total in `data/hospitals.json`), and added locality coordinates to `AREAS` in `app/lexicon.py`.
- **Primary Hub Centre (`app/locate.py`)**: Anchored `GZ.centre()` on the primary Chennai road-grid cluster (`self.pois[:486]`) so multi-city POIs don't pull the default map centre outside the mapped road network.

---

## 5. Documentation, `.env` & GitHub Push
- **Updated**: `README.md` with all new routing, UI, `edge-tts`, and auto-detect features.
- **Local `.env`**: Created from `.env.example` (gitignored) with `SARVAM_DAILY_LIMIT=80` to protect free credits.
- **GitHub**: Pushed all changes to `https://github.com/AI-Innovation-India/Saywhere_Hackthon.git` (`main`).
