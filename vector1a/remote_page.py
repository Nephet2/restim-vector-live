"""Self-contained tablet remote served by the Director API at GET /remote.

No external assets: it has to work on a LAN with no internet, and as an
"Add to Home Screen" web app on iPad and Android.  Every server-supplied string
(preset names, labels) is written with textContent, never as HTML.
"""

REMOTE_MANIFEST = """{
  "name": "Vector Remote",
  "short_name": "Vector",
  "start_url": "/remote",
  "display": "standalone",
  "orientation": "any",
  "background_color": "#0e1116",
  "theme_color": "#0e1116"
}"""

REMOTE_PAGE_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, user-scalable=no">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="Vector">
<meta name="theme-color" content="#0e1116">
<link rel="manifest" href="/remote/manifest.webmanifest">
<title>Vector Remote</title>
<style>
  :root {
    --bg: #0e1116; --panel: #171b22; --panel2: #1f242d; --line: #2b313c;
    --text: #e8ebf0; --muted: #8b93a1; --accent: #6aa9ff; --ok: #3ecf8e;
    --warn: #f2b84b; --stop: #e5484d; --stop-dark: #b3272c;
    --r: 14px; --gap: 12px;
  }
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  html, body { margin: 0; background: var(--bg); color: var(--text);
    font: 16px/1.35 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    -webkit-user-select: none; user-select: none; overscroll-behavior: none; }
  body { padding: calc(env(safe-area-inset-top) + 12px) calc(env(safe-area-inset-right) + 14px)
                  calc(env(safe-area-inset-bottom) + 20px) calc(env(safe-area-inset-left) + 14px); }
  header { display: flex; align-items: center; gap: 10px; margin-bottom: var(--gap); }
  header h1 { font-size: 18px; margin: 0; font-weight: 650; letter-spacing: .2px; }
  .dot { width: 10px; height: 10px; border-radius: 50%; background: var(--muted); flex: none; }
  .dot.run { background: var(--ok); box-shadow: 0 0 0 4px #3ecf8e22; }
  .dot.off { background: var(--stop); }
  #status { color: var(--muted); font-size: 14px; flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  #pinBtn, #modeBtn { background: none; border: 1px solid var(--line); color: var(--muted); border-radius: 10px; padding: 6px 10px; font-size: 13px; min-height: 36px; }
  #modeBtn.cockpit-on { border-color: var(--accent); color: #cfe2ff; background: #1b2b44; }
  body.cockpit .full-only { display: none !important; }
  .cockpit-card { margin: 0 0 var(--gap); }
  .cond-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 10px; }
  .cond-badge { display: inline-block; padding: 4px 10px; border-radius: 999px; font-size: 13px; font-weight: 700;
    background: #334155; color: #f8fafc; letter-spacing: .3px; }
  .cond-meta { font-size: 13.5px; color: var(--muted); }
  .cond-meta b { color: var(--text); font-weight: 600; }
  #condCanvas { width: 100%; height: 54px; display: block; background: #0b1220; border: 1px solid var(--line);
    border-radius: 10px; margin-bottom: 10px; }
  .cockpit-actions { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 8px; }
  .cockpit-actions button { min-height: 48px; font-size: 15px; font-weight: 650; }
  .cockpit-actions button.soft { border-color: #38bdf866; }
  .cockpit-actions button.strong { border-color: #f59e0b66; }
  #banner { display: none; background: #3a2a0b; color: var(--warn); border: 1px solid #6b4d12;
    border-radius: var(--r); padding: 10px 14px; margin-bottom: var(--gap); font-size: 14px; }
  #banner.show { display: block; }
  button { font: inherit; color: var(--text); background: var(--panel2); border: 1px solid var(--line);
    border-radius: 12px; min-height: 52px; padding: 0 14px; touch-action: manipulation; }
  button:active { transform: scale(.98); filter: brightness(1.2); }
  button:disabled { opacity: .35; }
  button.on { border-color: var(--accent); background: #1b2b44; color: #cfe2ff; }
  #stop { width: 100%; min-height: 92px; font-size: 26px; font-weight: 800; letter-spacing: 1.5px;
    background: linear-gradient(180deg, var(--stop), var(--stop-dark)); border: 0; color: #fff;
    box-shadow: 0 6px 18px #e5484d33; margin-bottom: var(--gap); }
  /* Cards stack in columns at their own height (no row stretching, no dead space). */
  .grid { column-width: 300px; column-gap: var(--gap); }
  .grid > .card { break-inside: avoid; -webkit-column-break-inside: avoid; display: block; width: 100%;
    margin: 0 0 var(--gap); }
  .card.events-card { margin: 0 0 var(--gap); }
  .events-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
    padding: 10px 12px; background: var(--panel2); border: 1px solid var(--line); border-radius: 12px; margin-bottom: 12px; }
  .events-bar .meta { flex: 1; min-width: 180px; }
  .events-bar .meta b { display: block; font-size: 14px; color: var(--text); }
  .events-bar .meta span { font-size: 13px; color: var(--muted); }
  .events-bar .meta .live { color: var(--ok); font-weight: 600; }
  .events-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; }
  .events-head h2 { margin: 0; }
  .events-head .cancel-btn { min-height: 36px; padding: 0 12px; font-size: 13px; }
  .chips.events-grid { grid-template-columns: repeat(auto-fill, minmax(146px, 1fr)); gap: 8px; }
  .chips.events-grid button { min-height: 52px; padding: 8px 10px; font-size: 14px; }
  #libraryDrawer { margin-top: 10px; border-top: 1px solid rgba(127,127,127,.25); padding-top: 8px; }
  #libraryDrawer > summary { cursor: pointer; font-weight: 600; padding: 8px 0; min-height: 32px; }
  #libraryDrawer .lib-group { margin-top: 8px; }
  #libraryDrawer .lib-group .name { margin-bottom: 6px; }
  /* Status lines keep a steady height so a mode change never shifts cards between columns. */
  #prostateStatus, #shapingStatus { min-height: 2.7em; }
  .warnText { color: var(--warn); }
  .card { background: var(--panel); border: 1px solid var(--line); border-radius: var(--r); padding: 14px; }
  .card h2 { font-size: 12px; text-transform: uppercase; letter-spacing: 1.1px; color: var(--muted);
    margin: 0 0 10px; font-weight: 600; }
  .row { display: flex; gap: 8px; }
  .row > * { flex: 1; }
  .level { margin-bottom: 14px; }
  .level:last-child { margin-bottom: 0; }
  .level .top { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px; }
  .level .val { font-size: 22px; font-weight: 700; font-variant-numeric: tabular-nums; }
  .level .row button { min-height: 48px; font-size: 20px; font-weight: 600; }
  input[type=range] { width: 100%; height: 36px; margin: 4px 0 8px; accent-color: var(--accent); }
  .group { margin-bottom: 14px; }
  .group:last-child { margin-bottom: 0; }
  .group .name { display: flex; justify-content: space-between; align-items: baseline;
    font-size: 13px; color: var(--muted); margin: 0 0 6px; }
  .group .name b { color: var(--text); font-weight: 600; }
  .chips { display: grid; gap: 6px; grid-template-columns: repeat(auto-fill, minmax(92px, 1fr)); }
  .chips.wide { grid-template-columns: repeat(auto-fill, minmax(132px, 1fr)); }
  .chips button { min-height: 46px; padding: 6px 8px; font-size: 14px; line-height: 1.2; }
  .chips button.on { background: var(--accent); border-color: var(--accent); color: #08111f; font-weight: 700; }
  .chips button.on::before { content: "\2713  "; }
  .chips button.pending { border-color: var(--accent); border-style: dashed; }
  .chips button.empty { opacity: .32; border-style: dashed; }
  .chips button.empty:active { transform: none; filter: none; }
  .note4 { font-size: 12.5px; color: var(--warn); background: #2a210f; border: 1px solid #4a3a16;
    border-radius: 10px; padding: 7px 10px; margin: -2px 0 12px; }
  .legend { font-size: 12px; color: var(--muted); margin: 10px 2px 0; }
  .gain { display: grid; grid-template-columns: 1fr auto; align-items: center; gap: 8px; margin-bottom: 10px; }
  .gain:last-child { margin-bottom: 0; }
  .gain .row button { min-width: 56px; font-size: 20px; }
  .gain .lab { white-space: nowrap; }
  .gain .lab b { font-variant-numeric: tabular-nums; }
  .small { font-size: 13px; color: var(--muted); }
  #toast { position: fixed; left: 50%; bottom: calc(env(safe-area-inset-bottom) + 18px); transform: translateX(-50%);
    background: #000c; border: 1px solid var(--line); padding: 10px 16px; border-radius: 12px; font-size: 14px;
    opacity: 0; transition: opacity .2s; pointer-events: none; max-width: 90vw; text-align: center; }
  #toast.show { opacity: 1; }
  #pinView { position: fixed; inset: 0; background: var(--bg); display: none; align-items: center; justify-content: center; z-index: 5; }
  #pinView.show { display: flex; }
  #pinView .box { width: min(360px, 90vw); text-align: center; }
  #pinView input { width: 100%; font-size: 34px; text-align: center; letter-spacing: 12px; padding: 12px;
    background: var(--panel2); color: var(--text); border: 1px solid var(--line); border-radius: 14px; margin: 14px 0; }
  #pinView button { width: 100%; }
  body.locked .lockable { opacity: .35; pointer-events: none; }
</style>
</head>
<body>
<header>
  <span id="dot" class="dot"></span>
  <h1>Vector</h1>
  <span id="status">Connecting…</span>
  <button id="modeBtn" type="button">Full controls</button>
  <button id="pinBtn" type="button">PIN</button>
</header>
<div id="banner"></div>

<button id="stop" type="button">STOP ALL</button>

<section class="card lockable cockpit-card" id="conductorCard">
  <div class="cond-head">
    <span id="condStage" class="cond-badge">Idle</span>
    <span class="cond-meta">Rule: <b id="condRule">—</b></span>
    <span class="cond-meta" id="condNext">Next event: —</span>
  </div>
  <canvas id="condCanvas" height="54"></canvas>
  <div class="cockpit-actions">
    <button id="cockpitSofter" class="soft" type="button">Softer &minus;5%</button>
    <button id="cockpitStronger" class="strong" type="button">Stronger +5%</button>
    <button id="cockpitSkip" type="button">Cancel event</button>
    <button type="button" data-post="/v1/neutral">Neutral</button>
    <button type="button" data-post="/v1/resume">Resume</button>
  </div>
</section>

<section class="card lockable events-card full-only">
  <div class="events-head">
    <h2>Events &amp; Effects</h2>
    <button id="cancelEventsBtn" class="cancel-btn" type="button">Cancel active</button>
  </div>
  <div class="events-bar">
    <div class="meta">
      <b id="tlEventsFile">Timeline .events.yml: none loaded</b>
      <span id="tlEventsDetail">Load a matching .events.yml in Vector to overlay scripted events on the media clock.</span>
    </div>
    <div class="chips" id="tlEventsToggle" style="min-width:168px"></div>
  </div>
  <div class="group">
    <div class="name">Quick effects <b id="activeEffectsVal"></b></div>
    <div class="chips events-grid" id="effects"></div>
  </div>
  <div class="group" id="customEventsGroup">
    <div class="name">Custom events</div>
    <div class="chips events-grid" id="customEvents"></div>
  </div>
  <details id="libraryDrawer">
    <summary>More library events&hellip; <span class="small" id="libraryCount"></span></summary>
    <p class="small" style="margin:4px 0 0">The rest of Vector's event library, at the recipes' own strengths
      (not the gentler curated ones). Manual only: Gwendolyn and the Director never pick these.</p>
    <div id="libraryGroups"></div>
  </details>
  <p class="small" id="effectsNote" style="margin:8px 0 0">Played on top of what is running. Highlighted = active now.</p>
</section>

<div class="grid">
  <section class="card lockable full-only">
    <h2>Output</h2>
    <div class="row" style="margin-bottom:8px">
      <button type="button" data-post="/v1/neutral">Neutral</button>
      <button type="button" data-post="/v1/resume">Resume</button>
    </div>
    <div class="row" id="presets">
      <button type="button" data-preset="Baseline">Baseline</button>
      <button type="button" data-preset="A">A</button>
      <button type="button" data-preset="B">B</button>
    </div>
  </section>

  <section class="card lockable">
    <h2>Levels</h2>
    <div class="level" data-level="primary_ceiling">
      <div class="top"><span>Primary ceiling</span><span class="val">–</span></div>
      <input type="range" min="0" max="100" step="1">
      <div class="row"><button type="button" data-step="-5">−5</button><button type="button" data-step="-1">−1</button>
        <button type="button" data-step="1">+1</button><button type="button" data-step="5">+5</button></div>
    </div>
    <div class="level" data-level="base_volume">
      <div class="top"><span>Base volume <span class="small">(prostate / neutral)</span></span><span class="val">–</span></div>
      <input type="range" min="0" max="100" step="1">
      <div class="row"><button type="button" data-step="-5">−5</button><button type="button" data-step="-1">−1</button>
        <button type="button" data-step="1">+1</button><button type="button" data-step="5">+5</button></div>
    </div>
  </section>

  <section class="card lockable">
    <h2>Texture &amp; variation</h2>
    <div class="group"><div class="name">Texture <b data-cur="texture"></b></div><div class="chips" id="texture"></div></div>
    <div class="group"><div class="name">Variation <b data-cur="variation"></b></div><div class="chips" id="variation"></div></div>
  </section>

  <section class="card lockable">
    <h2>Mix &amp; motion</h2>
    <div class="group"><div class="name">Symphony mix <b data-cur="symphony"></b></div><div class="chips wide" id="symphony"></div></div>
    <div class="group"><div class="name">Prostate harmony <b data-cur="harmony"></b></div><div class="chips wide" id="harmony"></div></div>
    <div class="group"><div class="name">Motion mode</div><div class="chips wide" id="motion"></div></div>
    <div class="group"><div class="name">L0 direction</div><div class="chips" id="primaryReverseMix"></div></div>
  </section>

  <section class="card lockable full-only">
    <h2>Pulse feel</h2>
    <div class="group"><div class="name">Pulse speed curve <b id="speedCurveVal"></b></div><div class="chips" id="speedCurve"></div></div>
    <p class="small" style="margin:6px 0 0">On: pulse frequency is read as a slow&rarr;fast speed (0.5 s to 5 ms between bursts). Best with ReStim &ldquo;Use burst gap&rdquo; ticked.</p>
    <div class="group" style="margin-top:14px"><div class="name">Duty cycle</div><div class="chips" id="dutyCycle"></div></div>
    <div class="group"><div class="name">Restless <b id="restlessVal"></b></div><div class="chips wide" id="restless"></div></div>
    <p class="small" style="margin:6px 0 0">Duty cycle keeps the pulse's shape as its speed changes. Restless makes the pulse less even.</p>
  </section>

  <section class="card lockable full-only">
    <h2>Prostate control</h2>
    <div class="group"><div class="name">Prostate mode</div><div class="chips wide" id="prostateMode"></div></div>
    <div class="group"><div class="name">L0 direction (Prostate only)</div><div class="chips" id="prostateReverse"></div></div>
    <p class="small" id="prostateStatus" style="margin:8px 0 0"></p>
  </section>

  <section class="card lockable full-only">
    <h2>Incoming L0 &middot; smoothing &amp; timing</h2>
    <div class="group"><div class="name">Shaping</div><div class="chips wide" id="shaping"></div></div>
    <div class="group"><div class="name">Strength <b id="shapingPercent"></b></div><div class="chips" id="shapingStrength"></div></div>
    <p class="small" id="shapingStatus" style="margin:8px 0 0"></p>
    <div class="group" id="sync" style="margin-top:12px"><div class="name">Timing vs video <b id="syncVal"></b></div>
      <div class="row"><button type="button" data-sync="-100">−100</button><button type="button" data-sync="-20">−20</button>
        <button type="button" data-sync="0">0</button>
        <button type="button" data-sync="20">+20</button><button type="button" data-sync="100">+100</button></div>
      <p class="small" style="margin:6px 0 0">ms, up to ±500. + = strokes later, − = earlier.</p>
    </div>
  </section>

  <section class="card lockable full-only">
    <h2>Top &middot; 4-phase only</h2>
    <div class="note4">Primary Spatial, Top Focus and L0 direction only change a 4-phase (E1&ndash;E4) primary output. On 3-phase they have no effect.</div>
    <div class="group"><div class="name">Primary spatial</div><div class="chips wide" id="primarySpatial"></div></div>
    <div class="group"><div class="name">Top focus</div><div class="chips" id="topFocus"></div></div>
    <div class="group"><div class="name">L0 direction &middot; 4-phase primary</div><div class="chips" id="primaryReverseTop"></div></div>
  </section>

  <section class="card lockable full-only">
    <h2>Bottom &amp; spatial gain</h2>
    <div class="group"><div class="name">Bottom focus</div><div class="chips" id="bottomFocus"></div></div>
    <div class="gain" data-gain="top">
      <span class="lab">Top gain <b>&ndash;</b></span>
      <div class="row"><button type="button" data-act="decrease">&minus;</button><button type="button" data-act="restore">&#8634;</button><button type="button" data-act="increase">+</button></div>
    </div>
    <div class="gain" data-gain="bottom">
      <span class="lab">Bottom gain <b>&ndash;</b></span>
      <div class="row"><button type="button" data-act="decrease">&minus;</button><button type="button" data-act="restore">&#8634;</button><button type="button" data-act="increase">+</button></div>
    </div>
  </section>
</div>
<p class="legend full-only">Highlighted = active. Greyed, dashed = not captured in Vector yet (capture it under Automation &amp; Input).</p>

<div id="pinView"><div class="box">
  <h1 style="font-size:20px;margin:0">Vector Remote</h1>
  <p class="small">Enter the PIN shown in Vector under<br>Automation &amp; Input → Director API.</p>
  <input id="pinInput" inputmode="numeric" pattern="[0-9]*" maxlength="4" autocomplete="off">
  <button id="pinSave" type="button">Connect</button>
  <p id="pinMsg" class="small"></p>
</div></div>
<div id="toast"></div>

<script>
(function () {
  "use strict";
  var KEY = "vectorRemotePin";
  var MODE_KEY = "vectorRemoteMode";
  var pin = "";
  var viewMode = "cockpit";
  try { pin = localStorage.getItem(KEY) || ""; } catch (e) {}
  try { viewMode = localStorage.getItem(MODE_KEY) || "cockpit"; } catch (e) {}
  var state = null, dragging = {}, pollTimer = null, toastTimer = null;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  var PHASE_COLORS = {
    rest: "#334155", calm: "#0d9488", steady: "#3b82f6",
    build: "#f59e0b", peak: "#ef4444", resume: "#a855f7"
  };
  var STAGE_STYLES = {
    overture: ["Overture", "#0f766e", "#f0fdfa"],
    pre_peak_dip: ["Pre-Peak Dip", "#b45309", "#fffbeb"],
    peak_swell: ["Peak Swell", "#dc2626", "#fef2f2"],
    final_peak: ["Final Peak", "#991b1b", "#fef2f2"],
    calm_breather: ["Calm Breather", "#0369a1", "#f0f9ff"],
    steady: ["Steady", "#334155", "#f8fafc"],
    idle: ["Idle", "#475569", "#f8fafc"]
  };

  function applyViewMode(mode) {
    viewMode = mode === "full" ? "full" : "cockpit";
    document.body.classList.toggle("cockpit", viewMode === "cockpit");
    var btn = $("#modeBtn");
    if (btn) {
      btn.textContent = viewMode === "cockpit" ? "Full controls" : "Live Cockpit";
      btn.classList.toggle("cockpit-on", viewMode === "cockpit");
    }
    try { localStorage.setItem(MODE_KEY, viewMode); } catch (e) {}
  }

  function fmtTime(sec) {
    if (typeof sec !== "number" || !isFinite(sec) || sec < 0) return "--:--";
    var t = Math.round(sec), m = Math.floor(t / 60), s = t % 60;
    return m + ":" + (s < 10 ? "0" : "") + s;
  }

  function renderConductor(s) {
    var cond = s.conductor || {};
    var tle = s.timeline_events || {};
    var stageKey = STAGE_STYLES[cond.stage] ? cond.stage : "idle";
    var st = STAGE_STYLES[stageKey];
    var badge = $("#condStage");
    badge.textContent = st[0];
    badge.style.background = st[1];
    badge.style.color = st[2];
    $("#condRule").textContent = cond.active_rule || "\u2014";
    var activeEv = (tle.active && tle.active.length) ? tle.active[0] : null;
    if (activeEv) {
      $("#condNext").textContent = "Active: " + activeEv;
    } else if (tle.next_event_name && typeof tle.next_event_in_seconds === "number") {
      $("#condNext").textContent = "Next: " + tle.next_event_name + " in " + Math.max(0, Math.round(tle.next_event_in_seconds)) + "s";
    } else if (cond.planned_events && cond.planned_events.length) {
      $("#condNext").textContent = cond.planned_events.length + " planned events";
    } else {
      $("#condNext").textContent = "Next event: \u2014";
    }
    var canvas = $("#condCanvas");
    if (!canvas || !canvas.getContext) return;
    var dpr = window.devicePixelRatio || 1;
    var cw = Math.max(160, canvas.clientWidth || 320), ch = 54;
    if (canvas.width !== Math.round(cw * dpr) || canvas.height !== Math.round(ch * dpr)) {
      canvas.width = Math.round(cw * dpr);
      canvas.height = Math.round(ch * dpr);
    }
    var ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cw, ch);
    var segs = cond.segments || [], dur = Number(cond.duration_seconds) || 0;
    if (!segs.length || dur <= 0) {
      ctx.fillStyle = "#64748b";
      ctx.font = "12px -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("Load a .funscript in Vector to show the Conductor ribbon", cw / 2, ch / 2 + 4);
      return;
    }
    var padX = 6, uw = Math.max(10, cw - padX * 2), bandY = ch - 9;
    function tx(sec) { return padX + Math.max(0, Math.min(1, sec / dur)) * uw; }
    segs.forEach(function (g) {
      ctx.fillStyle = PHASE_COLORS[g.p] || "#475569";
      ctx.fillRect(tx(g.s), bandY, Math.max(1, tx(g.e) - tx(g.s)), 7);
    });
    ctx.beginPath();
    segs.forEach(function (g, i) {
      var mx = (tx(g.s) + tx(g.e)) * 0.5;
      var py = 10 + (bandY - 12) * (1 - (0.08 + 0.88 * (g.n || 0)));
      if (i === 0) { ctx.moveTo(tx(g.s), bandY); ctx.lineTo(tx(g.s), py); }
      ctx.lineTo(mx, py);
      if (i === segs.length - 1) { ctx.lineTo(tx(g.e), py); ctx.lineTo(tx(g.e), bandY); }
    });
    ctx.closePath();
    ctx.fillStyle = "rgba(56, 189, 248, 0.16)";
    ctx.fill();
    ctx.beginPath();
    segs.forEach(function (g, i) {
      var mx = (tx(g.s) + tx(g.e)) * 0.5;
      var py = 10 + (bandY - 12) * (1 - (0.08 + 0.88 * (g.n || 0)));
      if (i === 0) ctx.moveTo(tx(g.s), py);
      ctx.lineTo(mx, py);
      if (i === segs.length - 1) ctx.lineTo(tx(g.e), py);
    });
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 1.6;
    ctx.stroke();
    (cond.planned_events || []).forEach(function (ev) {
      var x0 = tx(ev.t), x1 = Math.max(x0 + 3, tx(Math.min(dur, ev.t + (ev.d || 10))));
      var col = PHASE_COLORS[ev.p] || "#e2e8f0";
      ctx.fillStyle = col;
      ctx.fillRect(x0, 3, x1 - x0, 5);
      ctx.beginPath();
      ctx.arc(x0, 5.5, 2.8, 0, Math.PI * 2);
      ctx.fill();
    });
    if (typeof cond.position_seconds === "number" && isFinite(cond.position_seconds)) {
      var px = tx(cond.position_seconds);
      ctx.strokeStyle = "#f8fafc";
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(px, 2); ctx.lineTo(px, ch - 2); ctx.stroke();
      ctx.fillStyle = "#f8fafc";
      ctx.font = "bold 11px -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif";
      ctx.textAlign = px < cw - 44 ? "left" : "right";
      ctx.fillText(fmtTime(cond.position_seconds), px < cw - 44 ? px + 4 : px - 4, 18);
    }
  }

  function toast(msg) {
    var t = $("#toast"); t.textContent = msg; t.classList.add("show");
    clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.classList.remove("show"); }, 2600);
  }
  function showPin(msg) {
    var view = $("#pinView");
    var wasOpen = view.classList.contains("show");
    view.classList.add("show"); $("#pinMsg").textContent = msg || "";
    if (!wasOpen) {
      $("#pinInput").value = ""; setTimeout(function () { $("#pinInput").focus(); }, 50);
    }
  }
  function api(method, path, body) {
    var opts = { method: method, cache: "no-store",
      headers: { "X-Vector-Pin": pin, "X-Vector-Remote": "1" } };
    if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
    return fetch(path, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (r.status === 401) { showPin(j.error || "PIN needed"); throw new Error("pin"); }
        if (r.status === 429) { showPin(j.error || "Too many tries"); throw new Error("lockout"); }
        if (!r.ok || j.ok === false) { toast(j.error || ("Error " + r.status)); throw new Error("http"); }
        return j;
      });
    });
  }
  function post(path, body) {
    return api("POST", path, body || {}).then(function (j) { poll(); return j; }, function () { poll(); });
  }

  var pending = {};
  function chips(id, options, current, path, key) {
    var box = document.getElementById(id);
    var sig = JSON.stringify(options);
    if (box.dataset.sig !== sig) {
      box.textContent = "";
      options.forEach(function (o) {
        var b = document.createElement("button");
        b.type = "button"; b.textContent = o.label; b.dataset.value = o.value;
        if (o.empty) {
          b.classList.add("empty"); b.title = "Not captured in Vector yet";
          b.setAttribute("aria-label", o.label + " (not captured yet)");
        }
        b.addEventListener("click", function () {
          if (o.empty) { toast(o.label + " isn't captured in Vector yet"); return; }
          if (b.classList.contains("on")) return;
          pending[id] = o.value; b.classList.add("pending");
          var body = {}; body[key] = o.value;
          post(path, body);
        });
        box.appendChild(b);
      });
      box.dataset.sig = sig;
    }
    if (pending[id] === current) delete pending[id];
    Array.prototype.forEach.call(box.children, function (b) {
      b.classList.toggle("on", b.dataset.value === current);
      b.classList.toggle("pending", pending[id] === b.dataset.value && b.dataset.value !== current);
    });
    var cur = document.querySelector('[data-cur="' + id + '"]');
    if (cur) {
      var known = options.some(function (o) { return o.value === current; });
      cur.textContent = known ? "" : (current || "");
    }
  }
  function simple(list) { return (list || []).map(function (x) { return { value: x, label: x }; }); }
  function captured(group) {
    return ((group || {}).options || []).map(function (o) { return { value: o.label, label: o.label, empty: !o.saved }; });
  }
  function motionLabels(list) {
    return (list || []).map(function (x, i) { return { value: x, label: (i + 1) + " \u00b7 " + x.replace(" -> ", " \u2192 ") }; });
  }

  function render(s) {
    state = s;
    var running = s.running, label = s.engine_state || "?";
    $("#dot").className = "dot " + (running ? "run" : (label === "Stopped" ? "off" : ""));
    var bits = [label];
    if (s.mfp_receiving) bits.push("MFP receiving");
    if (s.presets && s.presets.active) bits.push("Preset " + s.presets.active);
    $("#status").textContent = bits.join(" · ");

    var remote = s.remote || {};
    var banner = $("#banner");
    if (remote.locked) {
      banner.textContent = "Gwendolyn/Director session active: remote locked. STOP ALL still works.";
      banner.classList.add("show"); document.body.classList.add("locked");
    } else { banner.classList.remove("show"); document.body.classList.remove("locked"); }

    var p = s.presets || {};
    $$("[data-preset]").forEach(function (b) {
      var k = b.dataset.preset, info = k === "Baseline" ? { saved: true, name: "Baseline" } : (p[k] || {});
      b.textContent = k === "Baseline" ? "Baseline" : (k + (info.name && info.name !== k ? " · " + info.name : ""));
      b.disabled = !info.saved; b.classList.toggle("on", p.active === k);
    });

    var lv = s.levels || {};
    $$("[data-level]").forEach(function (box) {
      var key = box.dataset.level, v = lv[key];
      if (typeof v !== "number") return;
      var pct = Math.round(v * 100);
      $(".val", box).textContent = pct + "%";
      if (!dragging[key]) $("input", box).value = pct;
    });

    chips("texture", captured(s.texture), (s.texture || {}).active, "/v1/semantic/texture", "texture");
    chips("variation", captured(s.variation), (s.variation || {}).active, "/v1/semantic/variation", "variation");
    chips("symphony", captured(s.symphony_mix), (s.symphony_mix || {}).active, "/v1/semantic/symphony-mix", "symphony_mix");
    chips("harmony", simple((s.prostate_harmony || {}).options), (s.prostate_harmony || {}).active,
          "/v1/semantic/prostate-harmony", "prostate_harmony");
    var pd = s.primary_l0_direction || {};
    var pdNow = pd.reverse_l0 === undefined ? null : (pd.reverse_l0 ? "reversed" : "normal");
    var pdOpts = [{ value: "normal", label: "Normal" }, { value: "reversed", label: "Reversed" }];
    chips("primaryReverseMix", pdOpts, pdNow, "/v1/primary/l0-direction", "reverse_l0");
    chips("primaryReverseTop", pdOpts, pdNow, "/v1/primary/l0-direction", "reverse_l0");
    var sc = s.pulse_speed_curve || {};
    chips("speedCurve", [{ value: "off", label: "Off" }, { value: "on", label: "On" }],
          sc.enabled === undefined ? null : (sc.enabled ? "on" : "off"), "/v1/pulse/speed-curve", "enabled");
    var tx = s.pulse_texture || {};
    chips("dutyCycle", [{ value: "off", label: "Off" }, { value: "on", label: "On" }],
          tx.duty_cycle === undefined ? null : (tx.duty_cycle ? "on" : "off"), "/v1/pulse/texture", "duty_cycle");
    chips("restless", [{ value: "off", label: "Off" }, { value: "low", label: "Low" },
                       { value: "medium", label: "Medium" }, { value: "high", label: "High" }],
          tx.restless_label === undefined ? null : tx.restless_label, "/v1/pulse/texture", "restless");
    $("#restlessVal").textContent = typeof tx.restless === "number" && tx.restless_label === "custom" ? tx.restless + "%" : "";
    var tlEv = s.timeline_events || {};
    var tlFile = $("#tlEventsFile"), tlDet = $("#tlEventsDetail");
    if (tlEv.loaded) {
      tlFile.textContent = "Timeline events: " + (tlEv.file || "loaded") + " (" + (tlEv.event_count || 0) + " events)";
      var activeTl = tlEv.active || [];
      if (!tlEv.enabled) {
        tlDet.textContent = "Overlay paused (Off)";
        tlDet.className = "warnText";
      } else if (activeTl.length) {
        tlDet.textContent = "Active now: " + activeTl.join(", ");
        tlDet.className = "live";
      } else {
        tlDet.textContent = "Armed — waiting for next scheduled event on media clock";
        tlDet.className = "";
      }
    } else {
      tlFile.textContent = "Timeline .events.yml: none loaded";
      tlDet.textContent = "Load or auto-load a .events.yml in Vector to overlay scripted events.";
      tlDet.className = "";
    }
    chips("tlEventsToggle", [{ value: "off", label: "Off" }, { value: "on", label: "On" }],
          tlEv.enabled === undefined ? null : (tlEv.enabled ? "on" : "off"),
          "/v1/timeline-events", "enabled");

    var fx = s.effects || {};
    var activeFx = fx.active || [];
    var fxLabels = {};
    (fx.options || []).concat(fx.events || []).forEach(function (o) { fxLabels[o.effect] = o.label; });
    (fx.library_groups || []).forEach(function (g) {
      (g.items || []).forEach(function (o) { fxLabels[o.effect] = o.label; });
    });
    var heldFx = fx.held || [];
    var fxName = function (id) { return fxLabels[id] || id; };
    $("#activeEffectsVal").textContent = [
      activeFx.length ? ("Active: " + activeFx.map(fxName).join(", ")) : "",
      heldFx.length ? ("Waiting for the script to move: " + heldFx.map(fxName).join(", ")) : ""
    ].filter(Boolean).join(" \u00b7 ");
    function renderEffectButtons(box, list) {
      var sig = JSON.stringify(list || []);
      if (box.dataset.sig !== sig) {
        box.textContent = "";
        (list || []).forEach(function (o) {
          var b = document.createElement("button");
          b.type = "button";
          b.textContent = o.label + (o.default_seconds ? (" · " + Math.round(o.default_seconds) + "s") : "");
          b.dataset.effect = o.effect;
          b.addEventListener("click", function () {
            api("POST", "/v1/effect", { effect: o.effect }).then(function (j) {
              toast(j && j.held ? o.label + " waits for the script to move (rest period)"
                    : j && j.accepted ? o.label + " started" : ((j && j.error) || o.label + " didn't start"));
              poll();
            }, function () { toast(o.label + " didn't start"); poll(); });
          });
          box.appendChild(b);
        });
        box.dataset.sig = sig;
      }
      Array.prototype.forEach.call(box.children, function (b) {
        b.disabled = fx.enabled === false;
        b.classList.toggle("on", activeFx.indexOf(b.dataset.effect) !== -1);
      });
    }
    renderEffectButtons($("#effects"), fx.options || []);
    var customList = fx.events || [];
    $("#customEventsGroup").style.display = customList.length ? "" : "none";
    renderEffectButtons($("#customEvents"), customList);
    var libGroups = fx.library_groups || [];
    var libBox = $("#libraryGroups");
    var libSig = JSON.stringify(libGroups.map(function (g) { return [g.group, (g.items || []).length]; }));
    if (libBox.dataset.sig !== libSig) {
      libBox.textContent = "";
      libGroups.forEach(function (g) {
        var wrap = document.createElement("div");
        wrap.className = "group lib-group";
        var head = document.createElement("div");
        head.className = "name";
        head.textContent = g.group;
        var box = document.createElement("div");
        box.className = "chips events-grid";
        wrap.appendChild(head);
        wrap.appendChild(box);
        libBox.appendChild(wrap);
      });
      libBox.dataset.sig = libSig;
    }
    var libTotal = 0;
    libGroups.forEach(function (g, i) {
      libTotal += (g.items || []).length;
      var box = libBox.children[i] && libBox.children[i].querySelector(".events-grid");
      if (box) renderEffectButtons(box, g.items || []);
    });
    $("#libraryDrawer").style.display = libTotal ? "" : "none";
    $("#libraryCount").textContent = libTotal ? "(" + libTotal + ")" : "";
    $("#cancelEventsBtn").disabled = fx.enabled === false || !(activeFx.length || heldFx.length);
    var fxNote = $("#effectsNote");
    if (!fxNote.dataset.text) fxNote.dataset.text = fxNote.textContent;
    fxNote.classList.toggle("warnText", fx.enabled === false);
    fxNote.textContent = fx.enabled === false ? "Turn on Director events in Vector to trigger live effects & events."
                                              : fxNote.dataset.text;
    $("#speedCurveVal").textContent = typeof sc.p0_max_hz === "number" ? "ReStim P0 max " + Math.round(sc.p0_max_hz) + " Hz" : "";
    var pc = s.prostate_control || {};
    chips("prostateMode", (pc.options || []).map(function (o) { return { value: o.key, label: o.label.replace(" -> ", " \u2192 ") }; }),
          pc.key, "/v1/prostate/control", "prostate_mode");
    chips("prostateReverse", [{ value: "normal", label: "Normal" }, { value: "reversed", label: "Reversed" }],
          pc.reverse_l0 === undefined ? null : (pc.reverse_l0 ? "reversed" : "normal"), "/v1/prostate/control", "reverse_l0");
    $("#prostateStatus").textContent = pc.status || "";
    var sh = s.l0_shaping || {};
    chips("shaping", (sh.options || []).map(function (o) { return { value: o.key, label: o.label }; }),
          sh.key, "/v1/semantic/l0-shaping", "l0_shaping");
    var presets = sh.strength_presets || {}, currentPreset = null;
    var presetOptions = Object.keys(presets).map(function (k) {
      if (presets[k] === sh.strength_percent) currentPreset = k;
      return { value: k, label: k.charAt(0).toUpperCase() + k.slice(1) + " " + presets[k] + "%" };
    });
    chips("shapingStrength", presetOptions, currentPreset, "/v1/semantic/l0-shaping", "strength");
    $("#shapingPercent").textContent = typeof sh.strength_percent === "number" ? sh.strength_percent + "%" : "";
    $("#shapingStatus").textContent = sh.status || "";
    var sy = s.l0_sync || {};
    $("#syncVal").textContent = typeof sy.trim_ms === "number"
      ? (sy.trim_ms === 0 ? "0 ms" : (sy.trim_ms > 0 ? "+" : "") + sy.trim_ms + " ms \u00b7 " + (sy.trim_ms > 0 ? "later" : "earlier"))
      : "";
    chips("motion", motionLabels((s.motion_mode || {}).options), (s.motion_mode || {}).value, "/v1/motion-mode", "mode");
    chips("primarySpatial", (s.primary_spatial || {}).options || [], (s.primary_spatial || {}).value,
          "/v1/semantic/primary-spatial", "primary_spatial");
    chips("topFocus", simple((s.top_focus || {}).options), (s.top_focus || {}).value, "/v1/semantic/top-focus", "top_focus");
    chips("bottomFocus", simple((s.bottom_focus || {}).options), (s.bottom_focus || {}).value,
          "/v1/semantic/bottom-focus", "bottom_focus");

    ["top", "bottom"].forEach(function (region) {
      var g = (s.spatial_gain || {})[region];
      if (g) $("[data-gain=" + region + "] b").textContent = Math.round(g.target_percent) + "%";
    });
    renderConductor(s);
  }

  function poll() {
    if (!pin) { showPin(); return; }
    return api("GET", "/v1/remote/state").then(function (s) {
      $("#pinView").classList.remove("show"); render(s);
    }, function (e) {
      if (e && e.message === "http") return;
      if (e && (e.message === "pin" || e.message === "lockout")) return;
      $("#dot").className = "dot"; $("#status").textContent = "Can't reach Vector";
    });
  }
  function startPolling() { clearInterval(pollTimer); poll(); pollTimer = setInterval(poll, 1000); }

  $("#stop").addEventListener("click", function () {
    api("POST", "/v1/stop", {}).then(function () { toast("Stopped"); poll(); },
      function () { toast("STOP did not reach Vector — use the PC"); });
  });
  $("#cancelEventsBtn").addEventListener("click", function () {
    api("POST", "/v1/effect/cancel", {}).then(function () { toast("Active events cancelled"); poll(); },
      function () { toast("Could not cancel events"); poll(); });
  });
  $("#cockpitSkip").addEventListener("click", function () {
    api("POST", "/v1/effect/cancel", {}).then(function () { toast("Active event cancelled"); poll(); },
      function () { toast("Could not cancel event"); poll(); });
  });
  $("#cockpitSofter").addEventListener("click", function () {
    var cur = state && state.levels ? Math.round(state.levels.primary_ceiling * 100) : null;
    if (cur !== null) sendLevel("primary_ceiling", cur - 5);
  });
  $("#cockpitStronger").addEventListener("click", function () {
    var cur = state && state.levels ? Math.round(state.levels.primary_ceiling * 100) : null;
    if (cur !== null) sendLevel("primary_ceiling", cur + 5);
  });
  $("#modeBtn").addEventListener("click", function () {
    applyViewMode(viewMode === "cockpit" ? "full" : "cockpit");
    if (state) renderConductor(state);
  });
  applyViewMode(viewMode);
  $$("[data-post]").forEach(function (b) {
    b.addEventListener("click", function () { post(b.dataset.post); });
  });
  $$("[data-preset]").forEach(function (b) {
    b.addEventListener("click", function () { post("/v1/preset", { preset: b.dataset.preset }); });
  });
  function sendLevel(key, pct) {
    var body = {}; body[key] = Math.max(0, Math.min(100, pct)) / 100;
    return api("POST", "/v1/remote/levels", body).then(function (j) {
      if (j.clamped) toast("Raised by at most 10% per step for safety");
      poll();
    }, function () { poll(); });
  }
  $$("[data-level]").forEach(function (box) {
    var key = box.dataset.level, range = $("input", box);
    range.addEventListener("input", function () {
      dragging[key] = true; $(".val", box).textContent = range.value + "%";
    });
    range.addEventListener("change", function () {
      sendLevel(key, Number(range.value)).then(function () { dragging[key] = false; });
    });
    $$("[data-step]", box).forEach(function (b) {
      b.addEventListener("click", function () {
        var cur = state && state.levels ? Math.round(state.levels[key] * 100) : null;
        if (cur === null) return;
        sendLevel(key, cur + Number(b.dataset.step));
      });
    });
  });
  $$("[data-sync]").forEach(function (b) {
    b.addEventListener("click", function () {
      var step = Number(b.dataset.sync);
      api("POST", "/v1/l0/sync-trim", step === 0 ? { trim_ms: 0 } : { delta_ms: step }).then(function (j) {
        if (j && j.clamped) toast("Timing trim is limited to \u00b1500 ms");
        poll();
      }, function () { poll(); });
    });
  });
  $$("[data-gain]").forEach(function (box) {
    $$("[data-act]", box).forEach(function (b) {
      b.addEventListener("click", function () {
        post("/v1/spatial-gain/" + box.dataset.gain, { action: b.dataset.act });
      });
    });
  });

  function savePin() {
    var v = ($("#pinInput").value || "").replace(/\D/g, "");
    if (v.length !== 4) { $("#pinMsg").textContent = "The PIN has 4 digits"; return; }
    pin = v; try { localStorage.setItem(KEY, pin); } catch (e) {}
    $("#pinView").classList.remove("show"); startPolling();
  }
  $("#pinSave").addEventListener("click", savePin);
  $("#pinInput").addEventListener("keydown", function (e) { if (e.key === "Enter") savePin(); });
  $("#pinBtn").addEventListener("click", function () { showPin(); });

  document.addEventListener("visibilitychange", function () {
    if (document.hidden) clearInterval(pollTimer); else startPolling();
  });
  if (pin) startPolling(); else showPin();
})();
</script>
</body>
</html>
"""
