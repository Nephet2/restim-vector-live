"""Phase 1 Gwendolyn Stage: 60 FPS hardware-reactive hypnotic spiral + synced keyword overlay.

Served directly from Vector 1A's local HTTP server at `/stage` (works on both Desktop
fullscreen and Quest 3 VR browser when LAN remote is enabled).
"""
from __future__ import annotations

import threading
import time
from typing import Any

_LOCK = threading.RLock()
_STAGE_STATE: dict[str, Any] = {
    "act": "auto",          # auto | act1 | act2 | act3 | act4
    "spiral_style": "hypno", # hypno | vortex | rings
    "speed_mult": 1.0,
    "flash": {
        "id": 0,
        "text": "",
        "category": "warm_up",
        "color": "#f8fafc",
        "ts": 0.0,
        "duration_s": 8.0,
    },
}

CATEGORY_COLORS: dict[str, str] = {
    "civet_denial": "#fb7185",
    "civet_escalate": "#f59e0b",
    "civet_deescalate": "#2dd4bf",
    "vector_event": "#c084fc",
    "heated": "#f472b6",
    "warm_up": "#f8fafc",
}


def set_stage_control(body: dict[str, Any]) -> dict[str, Any]:
    """Update Stage act, spiral style, speed multiplier, or push a live keyword flash."""
    with _LOCK:
        act = str(body.get("act") or "").strip().lower()
        if act in ("auto", "act1", "act2", "act3", "act4"):
            _STAGE_STATE["act"] = act
        style = str(body.get("spiral_style") or "").strip().lower()
        if style in ("hypno", "vortex", "rings"):
            _STAGE_STATE["spiral_style"] = style
        if "speed_mult" in body:
            try:
                _STAGE_STATE["speed_mult"] = max(0.2, min(3.0, float(body["speed_mult"])))
            except (TypeError, ValueError):
                pass
        txt = str(body.get("text") or "").strip()
        if txt:
            cat = str(body.get("category") or "heated").strip().lower()
            col = str(body.get("color") or CATEGORY_COLORS.get(cat, "#f8fafc")).strip()
            try:
                dur = max(1.0, min(20.0, float(body.get("duration_s") or 8.0)))
            except (TypeError, ValueError):
                dur = 8.0
            _STAGE_STATE["flash"] = {
                "id": int(_STAGE_STATE["flash"]["id"]) + 1,
                "text": txt[:80],
                "category": cat,
                "color": col,
                "ts": time.time(),
                "duration_s": dur,
            }
        return {"ok": True, "stage": dict(_STAGE_STATE, flash=dict(_STAGE_STATE["flash"]))}


def _infer_act(vs: dict[str, Any]) -> str:
    pc = vs.get("pressure_control") if isinstance(vs.get("pressure_control"), dict) else {}
    civet_mode = str(pc.get("civet_mode") or "").strip().lower()
    if civet_mode == "denial":
        return "act3"
    if civet_mode == "deescalate":
        return "act4"
    orch = vs.get("orchestra") if isinstance(vs.get("orchestra"), dict) else {}
    stage = str(orch.get("stage") or "").strip().lower()
    if stage in ("overture",):
        return "act1"
    if stage in ("peak_swell", "final_peak", "pre_peak_dip"):
        return "act3"
    if stage in ("calm_breather",):
        return "act4"
    if civet_mode == "escalate":
        return "act2"
    return "act1"


def format_stage_state(vs: dict[str, Any]) -> dict[str, Any]:
    """Build compact live state payload consumed by `/stage` at 2 Hz."""
    vs = vs if isinstance(vs, dict) else {}
    pc = vs.get("pressure_control") if isinstance(vs.get("pressure_control"), dict) else {}
    civet_mode = str(pc.get("civet_mode") or "off").strip().lower()
    sensor = pc.get("sensor") if isinstance(pc.get("sensor"), dict) else {}
    kpa = sensor.get("pressure_kpa") if sensor.get("fresh") else None

    # Estimate live normalized energy (0.0 .. 1.0) from Vector output / volume
    energy = 0.25
    try:
        out = vs.get("output") if isinstance(vs.get("output"), dict) else {}
        vol = out.get("volume", vs.get("volume", 0.35))
        if vol is not None:
            energy = max(0.05, min(1.0, float(vol)))
    except (TypeError, ValueError):
        pass

    events = vs.get("events") if isinstance(vs.get("events"), dict) else {}
    active_ev = str(events.get("active_name") or "").strip()

    with _LOCK:
        act_setting = _STAGE_STATE["act"]
        effective_act = _infer_act(vs) if act_setting == "auto" else act_setting
        return {
            "ok": True,
            "act_setting": act_setting,
            "effective_act": effective_act,
            "spiral_style": _STAGE_STATE["spiral_style"],
            "speed_mult": _STAGE_STATE["speed_mult"],
            "energy": round(energy, 3),
            "running": bool(vs.get("running", False)),
            "civet_mode": civet_mode,
            "civet_kpa": round(float(kpa), 2) if kpa is not None else None,
            "active_event": active_ev,
            "flash": dict(_STAGE_STATE["flash"]),
        }


STAGE_PAGE_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>Gwendolyn Stage — Live Spiral &amp; Captions</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 100%; height: 100%; overflow: hidden;
    background: #050814; color: #e2e8f0;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
    user-select: none;
  }
  canvas#spiral {
    position: fixed; inset: 0; width: 100vw; height: 100vh; display: block;
  }
  #caption-wrap {
    position: fixed; inset: 0;
    display: flex; align-items: center; justify-content: center;
    pointer-events: none; padding: 6vw;
  }
  #caption-text {
    font-family: Impact, "Arial Black", "Segoe UI", sans-serif;
    font-size: clamp(2.2rem, 6.8vw, 6.2rem);
    letter-spacing: 0.06em;
    text-align: center;
    text-transform: uppercase;
    color: #f8fafc;
    text-shadow: 0 0 28px rgba(0,0,0,0.95), 0 4px 12px rgba(0,0,0,0.9), 0 0 42px currentColor;
    opacity: 0;
    transform: scale(0.92);
    transition: opacity 0.45s ease, transform 0.6s ease;
  }
  #caption-text.show {
    opacity: 0.94;
    transform: scale(1.0);
  }
  #caption-text.fade {
    opacity: 0;
    transform: scale(1.04);
    transition: opacity 2.0s ease, transform 2.0s ease;
  }
  #hud {
    position: fixed; left: 50%; bottom: 18px; transform: translateX(-50%);
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
    background: rgba(15, 23, 42, 0.82);
    backdrop-filter: blur(10px);
    border: 1px solid rgba(148, 163, 184, 0.25);
    border-radius: 14px;
    padding: 8px 14px;
    transition: opacity 0.45s ease;
    z-index: 20;
    max-width: 94vw;
  }
  #hud.hidden { opacity: 0; pointer-events: none; }
  .pill {
    font-size: 12px; font-weight: 600; padding: 4px 10px; border-radius: 999px;
    background: rgba(30, 41, 59, 0.95); color: #94a3b8; border: 1px solid rgba(148,163,184,0.2);
  }
  .pill.live { color: #34d399; border-color: rgba(52,211,153,0.4); }
  .pill.denial { color: #fb7185; border-color: rgba(251,113,133,0.5); }
  button, select {
    background: #1e293b; color: #e2e8f0; border: 1px solid #334155;
    border-radius: 8px; padding: 5px 10px; font-size: 12px; font-weight: 600;
    cursor: pointer;
  }
  button:hover, select:hover { background: #334155; }
  button.active { background: #0284c7; border-color: #38bdf8; color: #fff; }
</style>
</head>
<body>
<canvas id="spiral"></canvas>
<div id="caption-wrap"><div id="caption-text"></div></div>

<div id="hud">
  <span id="status-pill" class="pill">Vector: …</span>
  <select id="act-sel" title="Stage Act">
    <option value="auto">Act: Auto (Sync)</option>
    <option value="act1">Act 1: Warm-Up</option>
    <option value="act2">Act 2: Escalation</option>
    <option value="act3">Act 3: Edge &amp; Denial</option>
    <option value="act4">Act 4: Afterglow</option>
  </select>
  <select id="style-sel" title="Spiral Style">
    <option value="hypno">Spiral: Hypno</option>
    <option value="vortex">Spiral: Vortex</option>
    <option value="rings">Spiral: Trance Rings</option>
  </select>
  <button id="btn-auto-kw" title="Ambient test keywords">Demo Keywords: Off</button>
  <button id="btn-flash">Flash Test</button>
  <button id="btn-fs">Fullscreen</button>
</div>

<script>
const canvas = document.getElementById("spiral");
const ctx = canvas.getContext("2d");
const capEl = document.getElementById("caption-text");
const hud = document.getElementById("hud");
const statusPill = document.getElementById("status-pill");
const actSel = document.getElementById("act-sel");
const styleSel = document.getElementById("style-sel");
const btnAutoKw = document.getElementById("btn-auto-kw");

const PALETTES = {
  act1: { a: [56, 189, 248],  b: [99, 102, 241],  bg: [5, 8, 22],   baseSpeed: 0.55 },
  act2: { a: [244, 114, 182], b: [245, 158, 11],  bg: [16, 7, 20],  baseSpeed: 0.95 },
  act3: { a: [251, 113, 133], b: [168, 85, 247],  bg: [20, 4, 18],  baseSpeed: 1.45 },
  act4: { a: [129, 140, 248], b: [45, 212, 191],  bg: [6, 12, 24],  baseSpeed: 0.42 },
};

const DEMO_WORDS = {
  act1: ["EYES ON THE SPIRAL", "SETTLE IN", "FOLLOW MY PACE", "DROP DEEPER"],
  act2: ["FEEL THAT CLIMB", "DEEPER NOW", "DON'T LOOK AWAY", "SINK INTO IT"],
  act3: ["CAUGHT YOU", "DENIED", "HOLD THE WIRE", "NOT YET", "RIGHT ON THE EDGE"],
  act4: ["SOFT LANDING", "EASE BACK", "GOOD BOY", "SETTLE DOWN"],
};

let state = {
  effective_act: "act1",
  act_setting: "auto",
  spiral_style: "hypno",
  speed_mult: 1.0,
  energy: 0.3,
  civet_mode: "off",
  running: false,
};

let curA = [...PALETTES.act1.a], curB = [...PALETTES.act1.b], curBg = [...PALETTES.act1.bg];
let curSpeed = 0.55, curEnergy = 0.3;
let angle = 0;
let lastFlashId = 0;
let hideTimer = null, fadeTimer = null;
let autoKw = false, demoIdx = 0;

function resize() {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.floor(window.innerWidth * dpr);
  canvas.height = Math.floor(window.innerHeight * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
}
window.addEventListener("resize", resize);
resize();

function lerp(a, b, t) { return a + (b - a) * t; }
function lerpArr(cur, tgt, t) { for (let i = 0; i < 3; i++) cur[i] = lerp(cur[i], tgt[i], t); }

function showCaption(text, color, durationS) {
  if (!text) return;
  clearTimeout(fadeTimer);
  clearTimeout(hideTimer);
  capEl.className = "";
  capEl.textContent = text;
  capEl.style.color = color || "#f8fafc";
  void capEl.offsetWidth;
  capEl.className = "show";
  const durMs = Math.max(1500, (durationS || 8.0) * 1000);
  fadeTimer = setTimeout(() => { capEl.className = "fade"; }, Math.max(800, durMs - 2000));
  hideTimer = setTimeout(() => { capEl.className = ""; capEl.textContent = ""; }, durMs);
}

function rgb(arr, alpha) {
  return `rgba(${Math.round(arr[0])},${Math.round(arr[1])},${Math.round(arr[2])},${alpha})`;
}

let lastFrame = performance.now();
function draw(now) {
  const dt = Math.min(0.05, (now - lastFrame) / 1000);
  lastFrame = now;

  const pal = PALETTES[state.effective_act] || PALETTES.act1;
  lerpArr(curA, pal.a, dt * 1.5);
  lerpArr(curB, pal.b, dt * 1.5);
  lerpArr(curBg, pal.bg, dt * 1.5);
  curEnergy = lerp(curEnergy, state.energy || 0.25, dt * 2.5);
  const tgtSpeed = pal.baseSpeed * (0.65 + curEnergy * 1.1) * (state.speed_mult || 1.0);
  curSpeed = lerp(curSpeed, tgtSpeed, dt * 2.0);
  angle += dt * curSpeed * 1.7;

  const w = window.innerWidth, h = window.innerHeight;
  const cx = w / 2, cy = h / 2;
  const maxR = Math.hypot(cx, cy) * 1.08;
  const pulse = 1.0 + Math.sin(now * 0.0022 * (1 + curEnergy)) * (0.04 + curEnergy * 0.05);

  ctx.fillStyle = rgb(curBg, 1.0);
  ctx.fillRect(0, 0, w, h);

  // Radial center glow
  const glow = ctx.createRadialGradient(cx, cy, 4, cx, cy, maxR * 0.72);
  glow.addColorStop(0, rgb(curA, 0.30 + curEnergy * 0.22));
  glow.addColorStop(0.45, rgb(curB, 0.14));
  glow.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, w, h);

  if (state.spiral_style === "rings") {
    const count = 18;
    const phase = (angle * 0.45) % 1;
    for (let i = 0; i < count; i++) {
      const f = ((i + phase) / count);
      const r = Math.pow(f, 1.55) * maxR * pulse;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.lineWidth = Math.max(2, (1 - f) * 16 + 4);
      ctx.strokeStyle = rgb(i % 2 === 0 ? curA : curB, Math.sin(f * Math.PI) * 0.78);
      ctx.stroke();
    }
  } else {
    const arms = state.spiral_style === "vortex" ? 8 : 6;
    const turns = state.spiral_style === "vortex" ? 4.2 : 3.2;
    const steps = 120;
    for (let arm = 0; arm < arms; arm++) {
      const baseTheta = angle + (arm * Math.PI * 2) / arms;
      ctx.beginPath();
      for (let s = 0; s <= steps; s++) {
        const f = s / steps;
        const r = Math.pow(f, 1.35) * maxR * pulse;
        const theta = baseTheta + f * turns * Math.PI * 2;
        const x = cx + Math.cos(theta) * r;
        const y = cy + Math.sin(theta) * r;
        if (s === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.lineWidth = state.spiral_style === "vortex" ? (10 + curEnergy * 10) : (16 + curEnergy * 12);
      ctx.strokeStyle = rgb(arm % 2 === 0 ? curA : curB, 0.52 + curEnergy * 0.25);
      ctx.lineCap = "round";
      ctx.stroke();
    }
  }

  requestAnimationFrame(draw);
}
requestAnimationFrame(draw);

async function pollState() {
  try {
    const res = await fetch("/stage/state", { cache: "no-store" });
    if (!res.ok) return;
    const d = await res.json();
    state = d;
    if (document.activeElement !== actSel) actSel.value = d.act_setting || "auto";
    if (document.activeElement !== styleSel) styleSel.value = d.spiral_style || "hypno";
    const civ = d.civet_mode && d.civet_mode !== "off" ? ` · Civet: ${d.civet_mode}` : "";
    const actLbl = (d.effective_act || "act1").toUpperCase();
    statusPill.textContent = `${actLbl} · Energy ${Math.round((d.energy || 0) * 100)}%${civ}`;
    statusPill.className = "pill " + (d.civet_mode === "denial" ? "denial" : (d.running ? "live" : ""));
    if (d.flash && d.flash.id > lastFlashId && d.flash.text) {
      lastFlashId = d.flash.id;
      showCaption(d.flash.text, d.flash.color, d.flash.duration_s);
    }
  } catch (_e) {}
}
setInterval(pollState, 500);
pollState();

async function postControl(payload) {
  try {
    await fetch("/stage/control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    pollState();
  } catch (_e) {}
}

actSel.addEventListener("change", () => postControl({ act: actSel.value }));
styleSel.addEventListener("change", () => postControl({ spiral_style: styleSel.value }));
document.getElementById("btn-flash").addEventListener("click", () => {
  const pool = DEMO_WORDS[state.effective_act] || DEMO_WORDS.act1;
  const word = pool[demoIdx++ % pool.length];
  postControl({ text: word, category: state.effective_act === "act3" ? "civet_denial" : "heated", duration_s: 8.0 });
});
btnAutoKw.addEventListener("click", () => {
  autoKw = !autoKw;
  btnAutoKw.textContent = `Demo Keywords: ${autoKw ? "On" : "Off"}`;
  btnAutoKw.classList.toggle("active", autoKw);
});
setInterval(() => {
  if (!autoKw) return;
  const pool = DEMO_WORDS[state.effective_act] || DEMO_WORDS.act1;
  const word = pool[demoIdx++ % pool.length];
  showCaption(word, state.effective_act === "act3" ? "#fb7185" : "#f472b6", 6.5);
}, 8000);

document.getElementById("btn-fs").addEventListener("click", () => {
  if (!document.fullscreenElement) document.documentElement.requestFullscreen().catch(() => {});
  else document.exitFullscreen().catch(() => {});
});

let hudTimer = null;
function wakeHud() {
  hud.classList.remove("hidden");
  clearTimeout(hudTimer);
  hudTimer = setTimeout(() => hud.classList.add("hidden"), 3500);
}
window.addEventListener("mousemove", wakeHud);
window.addEventListener("touchstart", wakeHud);
wakeHud();
</script>
</body>
</html>
"""
