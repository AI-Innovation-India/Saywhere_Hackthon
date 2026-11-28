// SayWhere front end: caller phone (left) + 108 operator console (right).
// Speech: Sarvam via server if a key is set, else the browser's own speech engine.
const $ = (id) => document.getElementById(id);
let CFG = {}, SESSION = null, SNAP = null, speaking = false, curAudio = null, lastConf = null, replyTimes = [], T0 = 0, timer = null, busy = false, silenceTimer = null, nudged = false;
let map, roughLayer, candLayer, pinLayer, poiLayer, roadGridLayer, ambLayer, liveLayer, hospLayer, incLayer, routeSearchLayer;

const DEMOS = [
  ["Appa mayangi vizhundhutaru, Pillayar kovil pakkathula irukom", "Chromepet pakkam", "aama", "aama, moochu vidraru, pesuraru"],
  ["Accident ho gaya, Pammal bus stop ke paas, More supermarket samne", "haan", "haan, hosh mein hai, saans le raha hai"],
  ["There was an accident, Indian Oil petrol bunk opposite, HDFC bank near", "no",
   "Muthamizh Nagar bus stop is next to me", "yes", "yes, he is awake and talking, his leg is bleeding"],
];

// ---------- setup
async function init() {
  CFG = await (await fetch("/api/config")).json();
  const browserSTT = !!(window.SpeechRecognition || window.webkitSpeechRecognition);
  setPill("pill-speech", CFG.sarvam ? "Speech: Sarvam" : browserSTT ? "Speech: Browser" : "Speech: type only", CFG.sarvam || browserSTT);
  setPill("pill-brain", CFG.llm ? "Brain: LLM + rules" : "Brain: rules (offline)", true);
  setPill("pill-pois", `Map: ${CFG.pois} landmarks`, true);
  map = L.map("map", { zoomControl: true }).setView(CFG.centre, 14);
  const streets = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "© OpenStreetMap contributors", maxZoom: 19 });
  const satellite = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
    attribution: "Tiles © Esri", maxZoom: 19 });
  const dark = L.tileLayer("https://{s}.basemap.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
    attribution: "© OpenStreetMap, © CARTO", maxZoom: 19 }).addTo(map);
  L.control.layers({ "Dark": dark, "Streets": streets, "Satellite": satellite }).addTo(map);
  roughLayer = L.layerGroup().addTo(map); candLayer = L.layerGroup().addTo(map);
  pinLayer = L.layerGroup().addTo(map); roadGridLayer = L.layerGroup().addTo(map); poiLayer = L.layerGroup().addTo(map); routeSearchLayer = L.layerGroup().addTo(map); ambLayer = L.layerGroup().addTo(map);
  liveLayer = L.layerGroup().addTo(map); hospLayer = L.layerGroup().addTo(map); incLayer = L.layerGroup().addTo(map);
  let gridReq = 0;
  function refreshRoadGrid() {
    if (map.getZoom() < 14) { roadGridLayer.clearLayers(); return; }
    const b = map.getBounds(), token = ++gridReq;
    const q = `${b.getSouth().toFixed(5)},${b.getWest().toFixed(5)},${b.getNorth().toFixed(5)},${b.getEast().toFixed(5)}`;
    fetch("/api/road_grid?bbox=" + encodeURIComponent(q)).then(r => r.json()).then(lines => {
      if (token !== gridReq) return;
      roadGridLayer.clearLayers();
      if (lines && lines.length) L.polyline(lines, { color: "#1e3a5f", weight: 1, opacity: 0.55, interactive: false }).addTo(roadGridLayer);
    }).catch(() => {});
  }
  map.on("moveend", refreshRoadGrid);
  refreshRoadGrid();
  const pois = await (await fetch("/api/pois")).json();
  pois.forEach(p => L.circleMarker([p.lat, p.lon], { radius: 2, color: "#38bdf8", weight: 1, fillOpacity: .35, opacity: .45 })
    .bindTooltip(`${p.name || p.category} · ${p.category}`).addTo(poiLayer));
  $("btn-sv").onclick = openStreetView;
  $("btn-phone").onclick = togglePhone;
  $("btn-report").onclick = toggleReport;
  map.on("click", reportRoad);
  $("sv-close").onclick = closeStreetView;
  $("btn-call").onclick = startCall;
  $("btn-end").onclick = endCall;
  $("btn-mic").onclick = () => { if (speaking) return interrupt(); if (listening || autoRestart) { stoppedByUser = true; autoRestart = false; stopListening(); } else { stoppedByUser = false; listen(); } };
  document.addEventListener("keydown", e => {        // Space = talk over the AI / start / stop listening
    if (e.code !== "Space" || e.target.tagName === "INPUT" || !SESSION) return;
    e.preventDefault();
    if (speaking) interrupt(); else if (listening || autoRestart) { stoppedByUser = true; autoRestart = false; stopListening(); } else { stoppedByUser = false; listen(); }
  });
  $("typeform").onsubmit = (e) => { e.preventDefault(); const v = $("typein").value.trim(); if (v) { $("typein").value = ""; send(v); } };
  document.querySelectorAll("[data-demo]").forEach(b => b.onclick = () => runDemo(+b.dataset.demo));
}
// ---------- ambulance: drives along real roads toward the target.
// 1st choice: our own A* router (/api/route) - fastest vs ambulance-safe route on OpenStreetMap roads.
// 2nd: OSRM demo router. 3rd (offline): straight line.
let amb = null, searchAnim = 0;   // { marker, trail, pos:[lat,lon], iv }
function stopAmbulance() {
  searchAnim++;
  if (amb && amb.iv) clearInterval(amb.iv);
  amb = null;
  if (ambLayer) ambLayer.clearLayers();
  if (routeSearchLayer) routeSearchLayer.clearLayers();
  $("amb-eta").classList.add("hidden");
  $("map-hud").classList.add("hidden");
}
function animateSearchTree(edges, totalExplored, kmText) {
  const token = ++searchAnim;
  if (routeSearchLayer) routeSearchLayer.clearLayers();
  const hud = $("map-hud");
  if (hud) hud.classList.remove("hidden");
  if ($("hud-dist")) $("hud-dist").textContent = kmText;
  if (!edges || !edges.length) {
    if ($("hud-explored")) $("hud-explored").textContent = String(totalExplored || 0);
    return;
  }
  const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduce) {
    L.polyline(edges, { color: "#38bdf8", weight: 2, opacity: 0.45, interactive: false }).addTo(routeSearchLayer);
    if ($("hud-explored")) $("hud-explored").textContent = String(totalExplored);
    return;
  }
  const frames = 22, step = Math.max(1, Math.ceil(edges.length / frames));
  let idx = 0;
  function tick() {
    if (token !== searchAnim) return;
    const end = Math.min(edges.length, idx + step);
    L.polyline(edges.slice(idx, end), { color: "#38bdf8", weight: 2, opacity: 0.5, interactive: false }).addTo(routeSearchLayer);
    idx = end;
    if ($("hud-explored")) $("hud-explored").textContent = String(Math.round((idx / edges.length) * totalExplored));
    if (idx < edges.length) requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}
async function roadRoute(from, to) {
  try {
    const q = `from_lat=${from[0]}&from_lon=${from[1]}&to_lat=${to[0]}&to_lon=${to[1]}`;
    const j = await (await fetch("/api/route?" + q)).json();
    if (j.ok) {
      const pick = j[j.chosen] || j.fastest, other = j.chosen === "safe" ? j.fastest : j.safe;
      if (other && j.chosen === "safe" && other.narrow_m > pick.narrow_m)
        L.polyline(other.coords, { color: "#94a3b8", weight: 3, dashArray: "4 6", opacity: .8 })
          .bindTooltip(`Fastest: ${(other.length_m / 1000).toFixed(1)} km · ${other.narrow_m} m narrow road`).addTo(ambLayer);
      const km = (pick.length_m / 1000).toFixed(1);
      animateSearchTree(pick.explored_edges, pick.explored, `${km} km`);
      event(j.chosen === "safe"
        ? `🛣️ Ambulance-safe route ${km} km: ${j.reason} · A* searched ${pick.explored} junctions`
        : `🛣️ Fastest route ${km} km: ${j.reason}`);
      event(`🚦 ${j.traffic_note}`);
      return { pts: pick.coords, dist: pick.length_m, timeS: pick.time_s, narrow: pick.narrow_m };
    }
    if (j.reason) event(`🛣️ Own router unavailable (${j.reason}) — using fallback`);
  } catch (_) {}
  try {
    const u = `https://router.project-osrm.org/route/v1/driving/${from[1]},${from[0]};${to[1]},${to[0]}?overview=full&geometries=geojson`;
    const j = await (await fetch(u)).json();
    if (j.routes && j.routes[0]) return { pts: j.routes[0].geometry.coordinates.map(c => [c[1], c[0]]), dist: j.routes[0].distance };
  } catch (_) {}
  return { pts: [from, to], dist: map.distance(from, to) };
}
async function dispatchAmbulance(lat, lon, final) {
  let from;
  if (!amb) {   // ~1.8 km away "station", NE of the incident
    from = [lat + 0.014, lon + 0.010];
    L.marker(from, { icon: L.divIcon({ className: "", html: '<div class="amb-icon">🏥</div>', iconSize: [28, 28] }) })
      .bindTooltip("Ambulance station").addTo(ambLayer);
    amb = { pos: from, marker: L.marker(from, { icon: L.divIcon({ className: "", html: '<div class="amb-icon">🚑</div>', iconSize: [28, 28] }), zIndexOffset: 1000 }).addTo(ambLayer),
            trail: L.polyline([from], { color: "#ef4444", weight: 4, opacity: .8 }).addTo(ambLayer), iv: null };
  } else { from = amb.pos; clearInterval(amb.iv); }
  const my = amb;
  my.target = [lat, lon, final];
  const { pts, dist, timeS } = await roadRoute(from, [lat, lon]);
  if (amb !== my) return;
  L.polyline(pts, { color: "#22c55e", weight: 4, opacity: .9 }).addTo(ambLayer);
  // demo speed: whole trip takes ~45 s on screen (real ETA shown at ~40 km/h)
  const DEMO_MS = 45000, TICK = 100, total = Math.ceil(DEMO_MS / TICK), start = performance.now();
  const realMin = Math.max(1, Math.round(timeS ? timeS / 60 : dist / 1000 / 40 * 60));
  const cum = [0]; for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + map.distance(pts[i - 1], pts[i]));
  const len = cum[cum.length - 1] || 1;
  $("amb-eta").classList.remove("hidden");
  if (final) map.fitBounds(L.latLngBounds([from, [lat, lon]]).pad(0.3), { maxZoom: 17 });
  my.iv = setInterval(() => {
    const f = Math.min(1, (performance.now() - start) / DEMO_MS), d = f * len;
    let i = 1; while (i < cum.length - 1 && cum[i] < d) i++;
    const seg = (cum[i] - cum[i - 1]) || 1, t = Math.min(1, Math.max(0, (d - cum[i - 1]) / seg));
    const pos = [pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * t, pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * t];
    my.pos = pos; my.marker.setLatLng(pos); my.trail.addLatLng(pos);
    $("amb-eta").textContent = f >= 1 ? (final ? "🚑 Ambulance arrived" : "🚑 In the area · waiting for the exact spot") : `🚑 SIMULATED · ETA ${Math.max(1, Math.ceil(realMin * (1 - f)))} min · ${(dist * (1 - f) / 1000).toFixed(1)} km`;
    if (f >= 1) { clearInterval(my.iv); if (final) event("🚑 Ambulance arrived at pin"); }
  }, TICK);
}

// ---------- driver feedback: report a blocked / narrow road; every later route avoids it
let reportMode = false;
function toggleReport() {
  reportMode = !reportMode;
  $("btn-report").textContent = reportMode ? "🚧 Click the road on the map…" : "🚧 Report blocked road";
  map.getContainer().style.cursor = reportMode ? "crosshair" : "";
}
async function reportRoad(e) {
  if (!reportMode) return;
  toggleReport();
  const { lat, lng } = e.latlng;
  const r = await (await fetch("/api/road_report", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lat, lon: lng, kind: "blocked" }) })).json();
  L.marker([lat, lng], { icon: L.divIcon({ className: "", html: '<div class="amb-icon">🚧</div>', iconSize: [28, 28] }) })
    .bindTooltip("Reported blocked").addTo(ambLayer);
  event(`🚧 Road reported blocked (${r.total} report${r.total === 1 ? "" : "s"} saved) — re-routing`);
  if (amb && amb.target) dispatchAmbulance(...amb.target);
}

// ---------- street view for the best (or confirmed) location
let svPoint = null;
function setSvPoint(lat, lon) { svPoint = [lat, lon]; $("btn-sv").disabled = false; }
function closeStreetView() { $("sv-frame").classList.add("hidden"); $("sv-frame").querySelector("iframe")?.remove(); }
function openStreetView() {
  if (!svPoint) return;
  const [lat, lon] = svPoint;
  if (CFG.gmaps_key) {
    $("sv-frame").classList.remove("hidden");
    $("sv-frame").querySelector("iframe")?.remove();
    $("sv-frame").insertAdjacentHTML("beforeend", `<iframe loading="lazy" allowfullscreen
      src="https://www.google.com/maps/embed/v1/streetview?key=${encodeURIComponent(CFG.gmaps_key)}&location=${lat},${lon}&fov=90"></iframe>`);
  } else {
    window.open(`https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${lat},${lon}`, "_blank", "noopener");
  }
}
function setPill(id, text, on) { $(id).textContent = text; $(id).classList.toggle("on", !!on); }

// ---------- call lifecycle
let starting = false;
// ---- TEMP debug log (remove after voice bugs are fixed): sends what the mic heard to logs/<date>/*.log
let _dlLastInterim = "", _dlLastFinal = "", _dlEchoT = 0;
function dlog(event, data = {}) {
  if (!CFG.debug_log) return;                     // developer call log is off unless SAYWHERE_DEBUG_LOG=1
  try { fetch("/api/debuglog", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sid: SESSION || "", event, data }) }).catch(() => {}); } catch (_) {}
}
async function startCall() {
  if (starting || active) return;                  // a double click used to start two calls (two greetings)
  starting = true; $("btn-call").disabled = true;
  try { await startCallInner(); } finally { starting = false; }
}
async function startCallInner() {
  resetUI();
  if (!demoRunning && navigator.mediaDevices) {   // ask for the mic on the click itself so listening can start right away
    try { startLineMeter(await navigator.mediaDevices.getUserMedia({ audio: MIC_CLEAN })); }
    catch (_) { event("🎙️ Microphone blocked — allow it in the address bar, or type instead"); }
  }
  SESSION = (await (await fetch("/api/session", { method: "POST" })).json()).session; SNAP = null;
  dlog("CALL_START", { dropdown: $("lang").value, stt: CFG.sarvam ? "sarvam" : "chrome", tts: CFG.sarvam ? "sarvam" : (CFG.edge_tts ? "edge" : "browser"), city: CFG.city, autolisten: $("autolisten").checked, pause_ms: PAUSE_MS, ua: navigator.userAgent.slice(0, 80) });
  T0 = performance.now();
  timer = setInterval(() => $("st-time").textContent = ((performance.now() - T0) / 1000).toFixed(1) + "s", 100);
  $("btn-call").disabled = true; $("btn-mic").disabled = false; $("btn-end").disabled = false;
  active = true;
  $("st-status").textContent = "On call";
  event("Call connected");
  showOpenIncidents();
  fetch("/api/rural_status").then(x => x.json()).then(j => { if (j.downloading) event("🌾 Highway & village data still downloading (first run only)"); else if (j.error) event("🌾 Highway data download failed: " + j.error); }).catch(() => {});
  const greet = CFG.greet[langKey()] || CFG.greet.en;
  addMsg("ai", greet); dlog("AI_GREETS", { text: greet, lang: langKey() });
  await speak(greet, langKey(), CFG.greet.en);
  if ($("autolisten").checked) listen();
}
function endCall() {
  if (active) dlog("CALL_END", {});
  active = false; stopLineMeter();
  speakSeq++;                                        // 18:36: ended mid-sentence, AI kept talking + nudged
  try { speechSynthesis.cancel(); } catch (_) {}
  try { curAudio && curAudio.pause(); } catch (_) {}
  speaking = false; autoRestart = false;
  stopListening(); clearInterval(timer); clearTimeout(silenceTimer);
  $("btn-call").disabled = false; $("btn-mic").disabled = true; $("btn-end").disabled = true;
  event("Call ended");
}
function resetUI() {
  $("chat").innerHTML = ""; $("events").innerHTML = ""; $("sms").classList.add("hidden");
  $("cands").innerHTML = '<li class="muted">—</li>'; $("chips").innerHTML = ""; $("transcript").textContent = "—";
  ["st-emg", "st-conf", "st-reply"].forEach(i => $(i).textContent = "—"); replyTimes = [];
  roughLayer.clearLayers(); candLayer.clearLayers(); pinLayer.clearLayers(); liveLayer.clearLayers(); hospLayer.clearLayers(); nudged = false; lastTurn = null; lastSaid = ""; emptyListens = 0; pinShown = false; lastHospital = ""; lastCondition = ""; peekLast = ""; liveSaid = "";
  stopAmbulance(); svPoint = null; $("btn-sv").disabled = true; closeStreetView();
}
const langKey = () => ({ "ta-IN": "ta", "hi-IN": "hi", "auto": (CFG.default_lang || "en") }[$("lang").value] || "en");
const sttLang = () => ($("lang").value === "auto" ? "unknown" : langKey());
const browserLang = () => ($("lang").value === "auto" ? "en-IN" : $("lang").value);

// ---------- one conversational turn
async function send(text) {
  if (!SESSION) await startCall();
  stopListening(); clearTimeout(silenceTimer); clearTimeout(livePeek.t);
  addMsg("caller", text); dlog("SENT_TO_AI", { text, asr_conf: lastConf });
  busy = true;
  const tStart = performance.now(), conf = lastConf; lastConf = null;
  const r = await (await fetch("/api/turn", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session: SESSION, text, snapshot: SNAP, asr_conf: conf }) })).json();
  busy = false; SNAP = r.snapshot;
  const ms = Math.round(performance.now() - tStart); replyTimes.push(ms);
  $("st-reply").textContent = `${ms} ms`;
  $("st-reply").title = `server ${r.server_ms} ms · average ${Math.round(replyTimes.reduce((a, b) => a + b, 0) / replyTimes.length)} ms over ${replyTimes.length} turns`;
  render(r);
  if (r.state === "handoff" && !r.say) return r;      // operator owns the call; nothing more from the AI
  addMsg("ai", r.say); lastTurn = r;
  await speak(r.say, r.lang, r.say_en);
  if (r.done || r.state === "handoff") { endCall(); return r; }
  if ($("autolisten").checked && !demoRunning) listen();
  return r;
}

function render(r) {
  $("st-emg").textContent = r.emergency || "—";
  $("st-status").textContent = (r.state === "confirmed" && !r.done) ? "✅ Location confirmed · asking about patient" :
    ({ listening: "Locating…", disc: "Clarifying", confirm: "Confirming with caller", confirmed: "✅ Location confirmed", handoff: "👤 Human operator" }[r.state] || r.state);
  if (r.patient && r.patient.condition && r.patient.condition !== lastCondition) {
    lastCondition = r.patient.condition;
    event((/CRITICAL/.test(r.patient.condition) ? "🚨 " : "🩺 ") + "Patient: " + r.patient.condition + (r.patient.said ? ` · "${r.patient.said}"` : ""));
  }
  const res = r.result;
  if (r.extraction) {
    $("chips").innerHTML = r.extraction.mentions.map(m =>
      `<span class="chip">${m.relation ? `<b>${m.relation.replace("_", " ")}</b> ` : ""}${esc(m.name || "")} ${m.category}</span>`).join("") +
      (r.extraction.area ? `<span class="chip">area <b>${esc(r.extraction.area)}</b></span>` : "");
  }
  $("transcript").textContent = r.log.filter(l => l.who === "caller").map(l => l.text).join(" · ");
  if (res) {
    if (!roughLayer.getLayers().length) {
      L.circle([res.rough.lat, res.rough.lon], { radius: res.rough.radius_m, color: "#64748b", dashArray: "6 6", fillOpacity: .04 }).addTo(roughLayer);
      event("🚑 Ambulance heading to rough area (SIMULATED)");
      dispatchAmbulance(res.rough.lat, res.rough.lon);
    }
    $("st-conf").textContent = r.state === "confirmed" ? "Caller-confirmed" : res.candidates.length ? Math.min(95, Math.round(res.confidence * 100)) + "% · guess, not confirmed" : "—";
    if (res.unmatched && res.unmatched.length) event(`⚠ Not on map: "${res.unmatched.join('", "')}" — asking for more`);
    candLayer.clearLayers();
    $("cands").innerHTML = res.candidates.length ? res.candidates.map((c, i) => {
      const names = c.landmarks.map(l => `${l.relation ? l.relation.replace("_", " ") + " " : ""}${esc(l.name)}`).join(", ");
      return `<li class="${i === 0 ? "top" : ""}">${names}<div class="bar"><i style="width:${Math.round(c.confidence * 100)}%"></i></div><span class="muted">${Math.min(95, Math.round(c.confidence * 100))}% · ±${c.radius_m} m</span></li>`;
    }).join("") : '<li class="muted">Need a landmark…</li>';
    res.candidates.forEach((c, i) => {
      L.circle([c.lat, c.lon], { radius: c.radius_m, color: i === 0 ? "#3b82f6" : "#64748b", weight: i === 0 ? 2 : 1, fillOpacity: i === 0 ? .15 : .05 }).addTo(candLayer);
      c.landmarks.forEach(l => L.circleMarker([l.lat, l.lon], { radius: 5, color: "#f59e0b", fillOpacity: .9 }).bindTooltip(l.name || l.category).addTo(candLayer));
    });
    if (res.candidates.length) { shrinkTo(res.candidates[0], res.rough); setSvPoint(res.candidates[0].lat, res.candidates[0].lon); }
  }
  if (r.hospital && JSON.stringify([r.hospital.name, r.emergency]) !== lastHospital) {
    lastHospital = JSON.stringify([r.hospital.name, r.emergency]);           // re-chosen once we know what happened
    if (pinShown) showHospital(r.chosen, r.hospital);
  }
  if (r.state === "confirmed" && r.chosen && !pinShown) {
    pinShown = true;
    pinLayer.clearLayers(); candLayer.clearLayers();
    r.chosen.landmarks.forEach(l => L.circleMarker([l.lat, l.lon], { radius: 6, color: "#f59e0b", fillOpacity: .9 }).bindTooltip(l.name || l.category, { permanent: true, direction: "top" }).addTo(candLayer));
    L.marker([r.chosen.lat, r.chosen.lon]).addTo(pinLayer).bindPopup("Caller confirmed").openPopup();
    L.circle([r.chosen.lat, r.chosen.lon], { radius: 30, color: "#22c55e", fillOpacity: .35 }).addTo(pinLayer);
    map.flyTo([r.chosen.lat, r.chosen.lon], 18, { duration: 1.2 });
    setSvPoint(r.chosen.lat, r.chosen.lon);
    liveLayer.clearLayers();
    event(`✅ Pin confirmed by caller in ${((performance.now() - T0) / 1000).toFixed(1)}s`);
    if (r.chosen.rural) event(`🛣️ Highway / rural pin ±${r.chosen.radius_m} m from ${r.chosen.clues_used} clue(s)` + (r.chosen.heading ? ` · carriageway towards ${r.chosen.heading} (check U-turn)` : ""));
    if (r.witness) event("🚶 Passer-by report: caller is NOT at the scene — pin is where they SAW it, not where they are");
    if (r.casualties) event("⚠ Caller says " + r.casualties + " — operator to decide on more ambulances");
    if (r.incident && r.incident.duplicate) {
      stopAmbulance();
      event(`🔁 Same incident as #${r.incident.id} (first reported ${r.incident.minutes_ago} min ago, ${r.incident.callers} callers) — no second ambulance sent`);
      showOpenIncidents();
    } else {
      dispatchAmbulance(r.chosen.lat, r.chosen.lon, true);
      if (r.incident) event(`🆕 Incident #${r.incident.id} opened`);
    }
    if (r.hospital) showHospital(r.chosen, r.hospital);
    event("📲 SMS to driver (SIMULATED – demo, no real SMS sent)");
    $("sms").textContent = "SIMULATED SMS · " + r.sms; $("sms").classList.remove("hidden");
  } else if (r.state === "handoff" && r.handoff) {
    const h = r.handoff, g = h.best_guess;
    event(`👤 Handed to human operator: ${h.reason}`);
    $("sms").textContent = `OPERATOR HANDOFF · ${h.emergency || "emergency"} · heard: "${h.heard.join(" / ") || "—"}"` +
      (g ? ` · best guess (estimated, unconfirmed): ${g.landmarks.join(", ")} · ${Math.min(95, Math.round(g.confidence * 100))}%` : " · no location yet") +
      (h.clues && Object.keys(h.clues).length ? ` · clues: ${[h.clues.highway, h.clues.km != null ? h.clues.km + " km stone" : null, ...(h.clues.places || [])].filter(Boolean).join(", ")}` : "") +
      (h.witness ? " · PASSER-BY (not at scene)" : "") + (h.casualties ? " · " + h.casualties.toUpperCase() : "");
    $("sms").classList.remove("hidden");
  } else if (r.state === "confirm") event("Reading location back to caller");
  else if (r.state === "disc") event("Asking one clarifying question");
}

// animate the search circle shrinking from the rough area to the best guess
function shrinkTo(c, rough) {
  const start = rough.radius_m, end = c.radius_m, steps = 25;
  const circ = L.circle([c.lat, c.lon], { radius: start, color: "#ef4444", weight: 2, fill: false }).addTo(candLayer);
  let i = 0;
  const iv = setInterval(() => {
    i++; circ.setRadius(start + (end - start) * (1 - Math.pow(1 - i / steps, 3)));
    if (i >= steps) clearInterval(iv);
  }, 40);
  map.flyTo([c.lat, c.lon], c.radius_m < 120 ? 17 : 16, { duration: 1 });
}

// ---------- live guess while the caller is still talking (read-only: never changes the conversation)
let peekLast = "", peekT = 0, liveSaid = "";
function livePeek(text) {
  const prior = (SNAP && SNAP.state === "listening" && SNAP.location_text) ? SNAP.location_text.join(" , ") + " , " : "";
  text = (text || "").trim();
  if (text.split(/\s+/).length < 2 || text === peekLast || !active) return;
  const now = performance.now();
  clearTimeout(livePeek.t);
  if (now - peekT < 400) { livePeek.t = setTimeout(() => livePeek(text), 400); return; }
  peekT = now; peekLast = text;
  fetch("/api/peek", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: prior + text }) })
    .then(r => r.json()).then(j => {
      if (!active || busy) return;
      liveLayer.clearLayers();
      const c = j.candidates && j.candidates[0];
      if (!c) return;
      L.circleMarker([c.lat, c.lon], { radius: 14, color: "#a855f7", weight: 2, dashArray: "3 4", fillOpacity: .15 })
        .bindTooltip("👂 live guess (caller still talking): " + c.landmarks.join(", "), { direction: "top" }).addTo(liveLayer);
      const key = c.landmarks.join(", ");
      if (key !== liveSaid) { liveSaid = key; event(`👂 Live guess while caller talks: ${key} (${Math.round(c.confidence * 100)}%, ${j.server_ms} ms)`); }
    }).catch(() => {});
}

// ---------- mirror a real phone call (Vobiz -> /phone/ws) on this dashboard
let phoneTimer = null, phoneCall = null, phoneSeen = 0, phoneOut = null;
function togglePhone() {
  if (phoneTimer) { clearInterval(phoneTimer); phoneTimer = null; $("btn-phone").classList.remove("on"); event("📞 Phone line view off"); return; }
  if (active) endCall();
  $("btn-phone").classList.add("on");
  event("📞 Watching the phone line — dial the SayWhere number from any phone");
  phoneTimer = setInterval(pollPhone, 800);
  pollPhone();
}
async function pollPhone() {
  let j;
  try { j = await (await fetch("/api/live")).json(); } catch (_) { return; }
  if (!j.call) return;
  const c = j.call;
  if (c.id !== phoneCall) {                          // a new call came in
    phoneCall = c.id; phoneSeen = 0; phoneOut = null;
    resetUI(); T0 = performance.now(); active = true;
    event("📞 Incoming phone call");
    showOpenIncidents();
  }
  for (const e of c.events.slice(phoneSeen)) {
    if (e.who === "caller") addMsg("caller", e.text);
    else if (e.who === "saywhere") addMsg("ai", e.text);
    else event("⚙ " + e.text);
  }
  phoneSeen = c.events.length;
  if (c.noisy && !$("st-status").dataset.noisy) { $("st-status").dataset.noisy = 1; event(`🔊 Noisy line (background ${c.noise_floor}) — longer pauses, no barge-in`); }
  if (c.out && c.out.result !== undefined && JSON.stringify(c.out) !== phoneOut) {
    phoneOut = JSON.stringify(c.out);
    try { render(c.out); } catch (e) { console.warn(e); }
    if (c.out.server_ms) $("st-reply").textContent = c.out.server_ms + " ms";
  }
  if (!c.active && active) { active = false; event("📞 Caller hung up"); }
}

// ---------- other callers' open incidents, and where the patient should be taken
async function showOpenIncidents() {
  try {
    const list = await (await fetch("/api/incidents")).json();
    incLayer.clearLayers();
    list.forEach(i => L.marker([i.lat, i.lon], { icon: L.divIcon({ className: "", html: '<div class="amb-icon">🆘</div>', iconSize: [26, 26] }) })
      .bindTooltip(`Open incident #${i.id} · ${i.emergency || "emergency"} · ${i.minutes_ago} min ago · ${i.callers.length} caller(s)`).addTo(incLayer));
    if (list.length && !SNAP) event(`🆘 ${list.length} open incident(s) on the map from earlier callers`);
  } catch (_) {}
}
function showHospital(scene, h) {
  hospLayer.clearLayers();
  L.marker([h.lat, h.lon], { icon: L.divIcon({ className: "", html: '<div class="amb-icon">🏨</div>', iconSize: [28, 28] }) })
    .bindTooltip(`Take patient to: ${h.name}`, { permanent: true, direction: "top" }).addTo(hospLayer);
  L.polyline([[scene.lat, scene.lon], [h.lat, h.lon]], { color: "#a855f7", weight: 3, dashArray: "8 6" }).addTo(hospLayer);
  event(`🏨 Hospital: ${h.name} · ${(h.distance_m / 1000).toFixed(1)} km · ${h.why.join(", ") || "nearest hospital"}`);
  if (h.alternatives && h.alternatives.length) event("🏨 Other options: " + h.alternatives.map(a => `${a.name} (${(a.distance_m / 1000).toFixed(1)} km)`).join(" · "));
  if (h.note) event("⚠ " + h.note);
}

// ---------- speech in
let active = false, recog = null, listening = false, mediaRec = null, chunks = [], recHeardSound = false, discardRec = false;
let lastSaid = "", lastTurn = null, emptyListens = 0, pinShown = false, lastHospital = "", lastCondition = "";   // echo filter, yes/no re-ask, dead-mic warning
// the mic hears the laptop speaker: drop a 'caller' line that is mostly SayWhere's own last sentence
const CONTRACT = [[/\bi'm\b/g, "i am"], [/\bdon't\b/g, "do not"], [/\bit's\b/g, "it is"], [/\byou're\b/g, "you are"],
  [/\bwe're\b/g, "we are"], [/\bi'll\b/g, "i will"], [/\bcan't\b/g, "can not"], [/\bthat's\b/g, "that is"],
  [/\bwhat's\b/g, "what is"], [/\bthere's\b/g, "there is"], [/\bi've\b/g, "i have"]];
function isEcho(heard) {
  const w = s => { s = s.toLowerCase().normalize("NFKC").replace(/[’`]/g, "'"); for (const [a, b] of CONTRACT) s = s.replace(a, b);
    return s.replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter(x => x.length > 1); };
  const h = w(heard), said = new Set(w(lastSaid));
  if (h.length < 2 || !said.size) return false;                 // "yes" / "illa" are never echo
  if (h.some(x => YESNO.has(x))) return false;                    // an answer, even if it repeats our words
  return h.filter(x => said.has(x)).length / h.length >= 0.8;
}
const YESNO = new Set(["yes", "yeah", "yep", "no", "correct", "right", "wrong", "ok", "okay", "aama", "ama", "amam",
  "illa", "illai", "sari", "haan", "han", "nahi", "nahin", "ஆமா", "ஆமாம்", "இல்ல", "இல்லை", "சரி", "हाँ", "हां", "नहीं"]);
let micDead = "", autoRestart = false, quickEnds = 0, startedAt = 0, lastInterim = "";
const PAUSE_MS = 2400;
const SARVAM_PAUSE_MS = 2800;   // Sarvam turns: real callers paused up to 2.0 s mid-sentence (28 Nov logs)
// ---------- background noise
// Chrome's built-in recogniser reads the raw mic: a web page cannot filter what it hears. What we CAN do:
// (1) record with the browser's noise suppression / echo cancellation / auto gain (used by the Sarvam path),
// (2) measure the noise floor so the operator sees a noisy line and we wait longer before answering.
// No auto-gain: it turns a far bystander up to the caller's loudness as soon as the caller pauses (voice test 28 Nov)
const MIC_CLEAN = { echoCancellation: true, noiseSuppression: true, autoGainControl: false, channelCount: 1 };
let lineStream = null, lineCtx = null, lineTimer = null, lineLevels = [], lineNoisy = false;
function startLineMeter(stream) {
  stopLineMeter();
  try {
    lineStream = stream; lineCtx = new (window.AudioContext || window.webkitAudioContext)();
    const an = lineCtx.createAnalyser(); an.fftSize = 1024;
    lineCtx.createMediaStreamSource(stream).connect(an);
    const buf = new Float32Array(an.fftSize);
    lineTimer = setInterval(() => {
      if (speaking) return;                              // our own voice is not background noise
      an.getFloatTimeDomainData(buf);
      let sum = 0; for (const x of buf) sum += x * x;
      const db = 10 * Math.log10(sum / buf.length + 1e-10);
      lineLevels.push(db); if (lineLevels.length > 40) lineLevels.shift();      // last ~8 s
      if (lineLevels.length < 10) return;
      const floor = [...lineLevels].sort((a, b) => a - b)[Math.floor(lineLevels.length * 0.2)];   // quiet moments
      const noisy = floor > -42;                         // traffic / crowd keeps even the gaps loud
      if (noisy !== lineNoisy) {
        lineNoisy = noisy;
        if (noisy) event("🔊 Noisy line (traffic?): waiting a little longer before replying");
      }
      setPill("pill-line", `Line: ${noisy ? "noisy" : "clear"} (${Math.round(floor)} dB)`, !noisy);
    }, 200);
  } catch (_) {}
}
function stopLineMeter() {
  clearInterval(lineTimer); lineTimer = null; lineLevels = []; lineNoisy = false;
  try { lineStream && lineStream.getTracks().forEach(t => t.stop()); } catch (_) {}
  try { lineCtx && lineCtx.close(); } catch (_) {}
  lineStream = lineCtx = null;
}
const UNFINISHED = new Set(["near", "opposite", "next", "to", "behind", "beside", "and", "the", "a", "an", "at", "in", "on",
  "of", "from", "with", "is", "are", "was", "am", "my", "our", "so", "then", "um", "uh", "ah", "er", "like", "but",
  "pakkathula", "kitta", "pakkam", "ke", "ki", "ka", "paas", "saamne", "aur", "matrum", "appuram", "apram"]);          // silence after the last word that means "the caller has finished"
const FATAL_MIC = { "not-allowed": "🎙️ Microphone blocked: allow it in the address bar (🔒 icon), then press Speak",
  "service-not-allowed": "🎙️ Microphone blocked: allow it in the address bar (🔒 icon), then press Speak",
  "audio-capture": "🎙️ No microphone found, or another app is using it. Close that app, then press Speak",
  "network": "🎙️ Chrome speech needs internet. Check the connection, then press Speak" };
function restartListening() {                 // hands-free: Chrome ends after each pause; reopen without flicker
  if (!(active && !busy && !speaking && !demoRunning && $("autolisten").checked && !stoppedByUser && !micDead)) return;
  autoRestart = true; setMicLabel();
  setTimeout(() => { if (!autoRestart) return; autoRestart = false; if (!stoppedByUser && !speaking && !busy) listen(true); else setMicLabel(); }, 300);
}
function listen(auto = false) {
  if (!active) return;                               // call ended: never reopen the mic
  if (listening || busy || speaking) return;
  if (!auto) { micDead = ""; quickEnds = 0; }            // a press of Speak always tries again
  if (micDead) return;
  if (CFG.sarvam) return recordForSarvam();
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { event("No browser speech engine — type instead"); return; }
  // continuous: a caller who pauses mid-sentence ("bus stop... near the old market") is NOT cut off.
  // We decide the caller has finished: PAUSE_MS of silence after the last word, then send everything.
  const me = new SR(); recog = me; me.lang = browserLang(); me.interimResults = true; me.continuous = true;
  let finalText = "", pauseTimer = null; lastInterim = "";
  me.onresult = (e) => {
    if (recog !== me) return;
    if (speaking) {                                      // our own voice, not the caller
      const t = [...e.results].map(r => r[0].transcript).join(" ").trim();
      if (t && Date.now() - _dlEchoT > 800) { _dlEchoT = Date.now(); dlog("HEARD_WHILE_AI", { text: t }); }
      return;
    }
    let interim = "", finals = [];
    for (const r of e.results) {
      if (r.isFinal) { finals.push(r[0].transcript.trim()); lastConf = r[0].confidence || null; }   // Chrome reports 0 when it has no estimate
      else interim += r[0].transcript;
    }
    finalText = finals.join(" ");
    lastInterim = interim;
    if (finalText !== _dlLastFinal) { dlog("STT_FINAL", { text: finalText, conf: lastConf, alts: [...e.results].filter(r => r.isFinal).slice(-1).flatMap(r => [...r].slice(1, 3).map(a => a.transcript)) }); _dlLastFinal = finalText; }
    if (interim.trim() && interim !== _dlLastInterim) { dlog("STT_INTERIM", { text: interim }); }
    _dlLastInterim = interim;
    heardSoFar = (finalText + " " + interim).trim();
    armSilence();                                        // still talking: no "are you there?"
    clearTimeout(pauseTimer);
    // finished words + a pause = done; words still forming get a little longer
    const tail = (finalText + " " + interim).trim().toLowerCase().split(/\s+/).pop() || "";
    const unfinished = UNFINISHED.has(tail);             // "we are near ..." -> the caller is still thinking
    const _wait = PAUSE_MS + (interim.trim() ? 900 : 0) + (unfinished ? 1800 : 0) + (lineNoisy ? 600 : 0);
    pauseTimer = setTimeout(() => { if (recog === me) { dlog("PAUSE_ENDS_TURN", { waited_ms: _wait, last_word: tail, unfinished, noisy: !!lineNoisy }); try { me.stop(); } catch (_) {} } },
      PAUSE_MS + (interim.trim() ? 900 : 0) + (unfinished ? 1800 : 0) + (lineNoisy ? 600 : 0));
    $("transcript").textContent = finalText || interim;
    livePeek(finalText || interim);
  };
  me.onend = () => {
    if (recog !== me) return;                           // an older mic session: never touch the current one
    clearTimeout(pauseTimer);
    setListening(false);
    heardSoFar = "";
    // send everything heard, including words Chrome had not finalised yet when it stopped
    const heard = (finalText + " " + lastInterim).replace(/\s+/g, " ").trim();
    dlog("MIC_END", { heard, final: finalText, unfinalised: lastInterim, open_ms: Date.now() - startedAt });
    _dlLastFinal = ""; _dlLastInterim = "";
    if (heard && isEcho(heard)) { dlog("ECHO_DROPPED", { heard, ai_said: lastSaid }); event("🔁 Ignored SayWhere's own voice coming back through the mic (use headphones)"); restartListening(); return; }
    if (heard) { emptyListens = 0; quickEnds = 0; send(heard); return; }
    if (micDead) return;
    if (Date.now() - startedAt < 1000 && ++quickEnds >= 3) {          // the mic keeps dying at once: stop the loop
      micDead = "quick"; event("🎙️ The mic keeps stopping straight away. Is another app using it? Close it, then press Speak");
      setMicLabel(); return;
    }
    if (++emptyListens === 2) event("🎙️ Hearing nothing. Is another app (meeting / dictation) using the mic? Close it, or type below.");
    restartListening();                                  // heard nothing: keep listening
  };
  me.onerror = (e) => {
    dlog("MIC_ERROR", { error: e.error, current: recog === me });
    if (recog !== me) return;
    if (FATAL_MIC[e.error]) {                            // retrying can't fix these: say so once, stop the loop
      if (micDead !== e.error) event(FATAL_MIC[e.error]);
      micDead = e.error; setListening(false); return;
    }
    if (e.error !== "no-speech" && e.error !== "aborted") event("🎙️ Speech error: " + e.error);
  };
  stoppedByUser = false;
  try { me.start(); startedAt = Date.now(); setListening(true); armSilence(); if (!auto) event("🎙️ Listening…"); }
  catch (e) { event("🎙️ Could not start mic: " + e.message); }
}
let sarvamRecTimer = null;
async function recordForSarvam() {
  // Sarvam path: echo + noise cleaned, but NO auto-gain: auto-gain turns a far bystander up to the caller's
  // loudness the moment the caller stops (voice test 28 Nov), and Sarvam copes with quieter callers fine
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { ...MIC_CLEAN, autoGainControl: false } });
  mediaRec = new MediaRecorder(stream); chunks = [];
  const me = mediaRec;
  let canceledBySilence = false;
  me.ondataavailable = e => chunks.push(e.data);
  me.onstop = async () => {
    clearTimeout(sarvamRecTimer);
    clearTimeout(silenceTimer);
    stream.getTracks().forEach(t => t.stop()); setListening(false);
    if (canceledBySilence || !active || discardRec) { discardRec = false; return; }   // "are you there?" took over
    const fd = new FormData(); fd.append("audio", new Blob(chunks, { type: "audio/webm" }), "a.webm"); fd.append("lang", sttLang()); fd.append("sid", SESSION || "");
    const r = await fetch("/api/stt", { method: "POST", body: fd });
    if (r.ok) {
      const j = await r.json();
      // Auto stays Auto: Sarvam detects the language on every turn. (28 Nov: locking the dropdown to the first
      // language heard made the NEXT call's English / Hindi come out in Tamil letters)
      dlog("SARVAM_HEARD", { text: j.text, lang: j.lang });
      if (j.text && j.text.trim()) send(j.text); else restartListening();
    }
    else { CFG.sarvam = false; event("Sarvam unavailable — switched to browser speech"); listen(); }
  };
  me.start(); setListening(true); armSilence(11000);
  // End the turn on a PAUSE, not a fixed clock: the old 7-second window cut callers off mid-sentence
  // ("Electronic City. So I saw" ...). Speech = louder than the line's own noise floor.
  const recStart = Date.now(); recHeardSound = false; discardRec = false;
  // A yes/no answer ("aama", "correct") needs less waiting than a description
  const yesNo = !!(lastTurn && (lastTurn.state === "confirm" || /awake and breathing|Correct\?$/.test(lastTurn.say_en || "")));
  const pauseMs = (yesNo ? 1400 : SARVAM_PAUSE_MS) + (lineNoisy ? 600 : 0);
  let ctx = null, an = null, buf = null, spoke = false, lastVoice = Date.now(), lastCaller = Date.now(),
      peak = 0, farVoice = 0, maxGap = 0, hist = [], floor = 0.004, firstVoice = 0, lastCallerMs = 0;
  try {
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    an = ctx.createAnalyser(); an.fftSize = 1024; buf = new Float32Array(an.fftSize);
    ctx.createMediaStreamSource(stream).connect(an);
  } catch (_) { an = null; }
  const stopRec = (why) => { if (mediaRec === me && me.state === "recording") {
      dlog("SARVAM_REC_END", { why, ms: Date.now() - recStart, pause_used_ms: pauseMs, caller_peak: +peak.toFixed(3),
                               noise_floor: +floor.toFixed(4), far_voice_ms: farVoice * 100, longest_pause_ms: maxGap, first_voice_ms: firstVoice, last_caller_ms: lastCallerMs });
      if (farVoice >= 15) event("🗣️ Other voices in the background — only the caller's words are used for the pin; the read-back confirms it");
      me.stop(); } };
  const tick = () => {
    if (mediaRec !== me || me.state !== "recording") { try { ctx && ctx.close(); } catch (_) {} return; }
    const now = Date.now();
    if (an) {
      an.getFloatTimeDomainData(buf);
      let sum = 0; for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
      const rms = Math.sqrt(sum / buf.length);
      // Noise floor = the quiet level of the last 1.5 s, so a fan / traffic that never stops becomes "silence"
      // (13:02 call: steady room noise kept a one-word "aama" recording open for 14 s)
      hist.push(rms); if (hist.length > 15) hist.shift();
      floor = Math.max(0.004, [...hist].sort((a, b) => a - b)[Math.floor(hist.length * 0.2)]);
      const sound = rms > Math.max(0.006, floor * 2.5);   // auto-gain is off: laptop mics peaked ~0.05 (13:36 log)
      if (sound) recHeardSound = true;
      // The caller is near the mic and loudest. Their loudness does NOT fade over time, so background noise can
      // never pass for the caller. Quieter sound (bystander / TV / caller trailing off) holds the turn open at most
      // 4 s past the caller's last clear words.
      // 28 Nov 20:42: a caller whose first words were loud (peak 0.25) and the rest softer was cut off before the
      // house number: 12% of the peak still counts as the caller, and quieter speech holds the turn up to 8 s
      const callerLevel = sound && (!spoke || rms > peak * 0.12);
      if (callerLevel) {
        if (spoke) maxGap = Math.max(maxGap, now - lastCaller);
        if (!spoke) firstVoice = now - recStart;
        spoke = true; lastVoice = lastCaller = now; lastCallerMs = now - recStart; peak = Math.max(peak, rms); armSilence();
      } else if (sound) { farVoice++; if (spoke && now - lastCaller < 8000) lastVoice = now; }
      if (spoke && now - lastVoice > pauseMs) return stopRec(yesNo ? "pause-short" : "pause");
    } else if (now - recStart > 9000) return stopRec("no-analyser-9s");
    if (now - recStart > 30000) return stopRec("max-30s");                                 // one long breath at most
    sarvamRecTimer = setTimeout(tick, 100);
  };
  sarvamRecTimer = setTimeout(tick, 100);
}
let stoppedByUser = false;
let heardSoFar = "";                                     // what the mic has heard in the current round
function stopListening() {
  autoRestart = false;                                   // also cancels a hands-free restart that is about to happen
  // the caller pressed Stop mid-sentence: send what was heard (the session is detached below, so its
  // own end-of-speech handler will no longer do it)
  if (stoppedByUser && (listening || heardSoFar)) dlog("STOP_PRESSED", { heard_so_far: heardSoFar });
  if (stoppedByUser && active && heardSoFar.trim() && !speaking && !busy) {
    const h = heardSoFar.trim(); heardSoFar = "";
    setTimeout(() => send(h), 0);
  }
  heardSoFar = "";
  clearTimeout(sarvamRecTimer);
  const prev = recog; recog = null;                      // detach so async onend doesn't trigger restartListening while speaking
  try { prev && prev.stop(); } catch (_) {}
  try { mediaRec && mediaRec.state === "recording" && mediaRec.stop(); } catch (_) {}
  setListening(false);
}
function setListening(on) { listening = on; setMicLabel(); }
function setMicLabel() {
  const on = !speaking && (listening || autoRestart);    // between hands-free rounds the button stays steady
  $("btn-mic").classList.toggle("listening", on);
  $("btn-mic").textContent = speaking ? "✋ Interrupt" : on ? "■ Stop" : micDead ? "🎙️ Speak (mic off)" : "🎙️ Speak";
}
function armSilence(ms = 8000) {
  clearTimeout(silenceTimer);
  silenceTimer = setTimeout(async () => {
    if (!active || !listening || nudged || speaking || busy) return;
    if (mediaRec && mediaRec.state === "recording" && recHeardSound) { armSilence(); return; }   // caller is talking, quietly
    dlog("NUDGE", { reason: "silence " + ms + " ms" });
    nudged = true; discardRec = true; stopListening();
    if (lastTurn && lastTurn.state === "confirm") {          // a yes/no is pending: ask the same question again
      const pre = { en: "Are you there? ", ta: "இருக்கீங்களா? ", hi: "क्या आप वहाँ हैं? " }[lastTurn.lang] || "Are you there? ";
      const msg = pre + lastTurn.say, en = "Are you there? " + (lastTurn.say_en || lastTurn.say);
      addMsg("ai", msg); dlog("AI_SAYS_NUDGE", { text: msg }); await speak(msg, lastTurn.lang, en); listen(); return;
    }
    const nl = (lastTurn && lastTurn.lang) || langKey();      // the caller's language, not the city's (21:43: Tamil to an English caller)
    const msg = { en: "Are you there? Say anything you can see.", ta: "இருக்கீங்களா? ஏதாவது தெரியுதா சொல்லுங்க.", hi: "क्या आप वहाँ हैं? जो दिख रहा है बताइए।" }[nl] || "Are you there? Say anything you can see.";
    addMsg("ai", msg); dlog("AI_SAYS_NUDGE", { text: msg }); await speak(msg, nl, "Are you there? Say anything you can see."); listen();
  }, ms);
}

// ---------- speech out
function interrupt() {                     // caller talks over the AI: stop speaking at once and listen
  try { speechSynthesis.cancel(); } catch (_) {}
  try { curAudio && curAudio.pause(); } catch (_) {}
  speaking = false; setMicLabel();
  event("✋ Caller interrupted the AI");
  stoppedByUser = false; listen();
}
let speakSeq = 0;
async function speak(text, lang, textEn) {
  const mySeq = ++speakSeq;                          // only the newest line may play (13:37: two voices at once)
  try { speechSynthesis.cancel(); } catch (_) {}
  try { curAudio && curAudio.pause(); } catch (_) {}
  speaking = true; setMicLabel(); lastSaid = text + " " + (textEn || "");
  try { await speakInner(text, lang, textEn, mySeq); await new Promise(r => setTimeout(r, 350)); }   // room echo dies down
  finally { if (mySeq === speakSeq) { speaking = false; setMicLabel(); } }
}
let curUtter = null, voiceWarned = {};
function pickVoice(lang) {             // exact locale → same language → nothing
  const want = { ta: "ta-IN", hi: "hi-IN" }[lang] || "en-IN", base = want.slice(0, 2);
  const vs = speechSynthesis.getVoices();
  const pref = a => a.sort((x, y) => (/Google/.test(y.name) - /Google/.test(x.name)));
  return vs.find(v => v.lang === want) || pref(vs.filter(v => v.lang.startsWith(base)))[0]
      || (base === "en" ? vs.find(v => v.default) || vs[0] : null);
}
async function speakInner(text, lang, textEn, mySeq) {
  if (!text || !active) return;
  if (CFG.sarvam || CFG.edge_tts) {
    try {
      const r = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, lang, sid: SESSION || "" }) });
      if (r.ok) {
        const j = await r.json();
        if (!active || (mySeq !== undefined && mySeq !== speakSeq)) { dlog("TTS_DROPPED", { text: text.slice(0, 60) }); return; }   // a newer line took over / call ended
        try { curAudio && curAudio.pause(); } catch (_) {}
        return playAudio(`data:${j.mime || "audio/wav"};base64,${j.audio}`);
      }
    } catch (_) {}
  }
  if (!window.speechSynthesis) return;
  if (!speechSynthesis.getVoices().length)          // Chrome loads voices late on first use
    await new Promise(r => { speechSynthesis.onvoiceschanged = r; setTimeout(r, 1500); });
  let v = pickVoice(lang), say = text;
  if (!v && lang !== "en") {                         // e.g. no Tamil voice on this PC: speak the English line
    v = pickVoice("en"); say = textEn || text;
    if (!voiceWarned[lang]) { voiceWarned[lang] = 1; event(`🔇 No ${lang === "ta" ? "Tamil" : "Hindi"} voice on this computer — speaking English. Add a Sarvam key for real ${lang === "ta" ? "Tamil" : "Hindi"} speech.`); }
  }
  if (!v) { event("🔇 No speech voice on this computer — reply shown as text only"); return; }
  return new Promise(res => {
    const u = new SpeechSynthesisUtterance(say);
    curUtter = u;                                    // keep a reference: Chrome drops onend for garbage-collected utterances
    u.voice = v; u.lang = v.lang; u.rate = 1.05;
    dlog("TTS", { engine: "browser", voice: v ? v.name : "none", lang });
    let done = false; const fin = () => { if (!done) { done = true; clearInterval(keep); res(); } };
    u.onend = fin; u.onerror = (e) => { if (e.error !== "interrupted" && e.error !== "canceled") event("🔇 Speech error: " + e.error); fin(); };
    // Chrome often never fires onend (esp. the first Google-voice line): finish on an estimate of the speaking time
    u.onstart = () => { clearTimeout(noStart); setTimeout(fin, 900 + say.length * 75); };
    if (speechSynthesis.speaking || speechSynthesis.pending) speechSynthesis.cancel();
    setTimeout(() => speechSynthesis.speak(u), 60);  // Chrome swallows speak() issued right after cancel()
    const keep = setInterval(() => { if (speechSynthesis.paused) speechSynthesis.resume(); }, 5000);  // Chrome stalls on long lines
    const noStart = setTimeout(fin, 8000);           // engine never started (network voice down): don't block the call
  });
}
function playAudio(src) {
  return new Promise(res => {
    let done = false;
    const fin = () => { if (!done) { done = true; clearTimeout(guard); res(); } };
    const a = new Audio(src); curAudio = a;
    const guard = setTimeout(fin, 15000);                // never leave `speaking = true` if audio stalls
    a.onended = fin; a.onerror = fin; a.onpause = fin;
    a.play().catch(fin);
  });
}

// ---------- demo replays (go through the real engine)
let demoRunning = false;
let demoId = 0;
async function runDemo(i) {
  const me = ++demoId;                               // clicking another demo stops the one still running
  if (active) endCall();
  demoRunning = true; await startCall(); stopListening();
  for (const line of DEMOS[i]) {
    await sleep(500); if (me !== demoId) return;
    const words = line.split(" ");                    // replay the words one by one so the live guess shows, like real speech
    for (let k = 1; k <= words.length; k++) { $("transcript").textContent = words.slice(0, k).join(" "); livePeek(words.slice(0, k).join(" ")); await sleep(140); }
    const r = await send(line); if (r && r.done) break;
  }
  demoRunning = false;
}
const sleep = ms => new Promise(r => setTimeout(r, ms));

// ---------- ui helpers
function addMsg(who, text) {
  const hint = $("chat").querySelector(".hint"); if (hint) hint.remove();
  const d = document.createElement("div"); d.className = "msg " + (who === "ai" ? "ai" : "caller");
  d.innerHTML = `<small>${who === "ai" ? "SayWhere" : "Caller"}</small>${esc(text)}`;
  $("chat").appendChild(d); $("chat").scrollTop = 1e9;
}
function event(text) {
  const t = T0 ? ((performance.now() - T0) / 1000).toFixed(1) + "s" : "";
  $("events").insertAdjacentHTML("beforeend", `<div><span class="t">${t}</span>${esc(text)}</div>`);
}
function esc(s) { return String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }
init();
