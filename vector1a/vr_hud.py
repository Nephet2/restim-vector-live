"""Built-in Quest 3 / VR Control HUD served directly by Vector 1A at /hud.

Unifies 4 VR-friendly big-button tabs in one browser window:
1. Session & MFP  - MultiFunPlayer Connect (Windows UI Automation), Gwendolyn
                    Dual-Voice / Narration Density / Scenario Arcs, Civet bars,
                    Quick Effects, and Live Voices Transcript.
2. Vector Remote  - Vector's full built-in /remote LAN Tablet embedded inline.
3. Civet Volume   - Live shared CivLOW-CivHIGH Primary + Prostate curve graph
                    and live toggles/steppers.
4. Signal Quality - Live 10 s V0/C0/P0/P3/P1 oscilloscope (pre-ticked).
"""
from __future__ import annotations

import json
import subprocess
import sys
import urllib.request
from typing import Any

GWEN_BRIDGE = "http://127.0.0.1:18789"

_MFP_TARGETS = {
    "heresphere": "MultiFunPlayer.MediaSource.ViewModels.HereSphereMediaSource",
    "deovr": "MultiFunPlayer.MediaSource.ViewModels.DeoVRMediaSource",
    "mpchc": "MultiFunPlayer.MediaSource.ViewModels.MpcMediaSource",
}

_MFP_PS_SCRIPT = r"""
param([string]$TabName)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class WinClick {
    [StructLayout(LayoutKind.Sequential)]
    public struct POINT { public int X; public int Y; }
    [DllImport("user32.dll")] public static extern bool GetCursorPos(out POINT p);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);
    public static void ClickAt(IntPtr hwnd, int x, int y) {
        POINT oldPos;
        GetCursorPos(out oldPos);
        ShowWindow(hwnd, 9);
        SetForegroundWindow(hwnd);
        System.Threading.Thread.Sleep(60);
        SetCursorPos(x, y);
        System.Threading.Thread.Sleep(30);
        mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero);
        System.Threading.Thread.Sleep(35);
        mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero);
        System.Threading.Thread.Sleep(30);
        SetCursorPos(oldPos.X, oldPos.Y);
    }
}
"@
$root = [System.Windows.Automation.AutomationElement]::RootElement
$mfp = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition) |
    Where-Object { $_.Current.Name -like "*MultiFunPlayer*" } | Select-Object -First 1
if (-not $mfp) { Write-Output "ERR:MultiFunPlayer window not found"; exit 1 }
$hwnd = [IntPtr]$mfp.Current.NativeWindowHandle
$msv = $mfp.FindFirst([System.Windows.Automation.TreeScope]::Descendants,
    (New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty, "MediaSourceView")))
$tab = $mfp.FindFirst([System.Windows.Automation.TreeScope]::Descendants,
    (New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, $TabName)))
if (-not $tab -or -not $msv) { Write-Output "ERR:Tab not found in MultiFunPlayer"; exit 1 }
try {
    $tab.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    Start-Sleep -Milliseconds 140
} catch {}
$mr = $msv.Current.BoundingRectangle
$tr = $tab.Current.BoundingRectangle
if ([double]::IsInfinity($mr.X) -or [double]::IsInfinity($tr.Bottom)) {
    Write-Output "ERR:MultiFunPlayer window is hidden or minimized"; exit 1
}
[WinClick]::ClickAt($hwnd, [int]($mr.X + 22), [int]($tr.Bottom + 20))
Write-Output "OK:Clicked Connect"
exit 0
"""


def mfp_connect(target: str) -> dict[str, Any]:
    key = str(target or "").strip().lower()
    tab_name = _MFP_TARGETS.get(key)
    if not tab_name:
        return {"ok": False, "error": f"Unknown MFP target: {target}"}
    if sys.platform != "win32":
        return {"ok": False, "error": "MFP Connect requires Windows"}
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
             f"& {{ {_MFP_PS_SCRIPT} }} -TabName '{tab_name}'"],
            capture_output=True, text=True, timeout=6,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = (proc.stdout or proc.stderr or "").strip()
        if out.startswith("OK:"):
            return {"ok": True, "target": key, "detail": f"Connected {key}"}
        return {"ok": False, "error": out.replace("ERR:", "").strip() or "MFP connect failed"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _http_json(url: str, payload: dict[str, Any] | None = None, timeout: float = 1.5) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def gwen_state() -> dict[str, Any] | None:
    try:
        return _http_json(f"{GWEN_BRIDGE}/state", timeout=0.6)
    except Exception:
        return None


def gwen_action(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return _http_json(f"{GWEN_BRIDGE}/action", payload, timeout=3.0)
    except Exception as exc:
        return {"ok": False, "error": f"Gwendolyn offline: {exc}"}


def format_hud_state(vector_state: dict[str, Any]) -> dict[str, Any]:
    pc = vector_state.get("pressure_control") or {}
    sensor = pc.get("sensor") or {}
    gs = gwen_state()
    return {
        "ok": True,
        "vector_online": True,
        "gwen_online": gs is not None,
        "vector": {
            "playing": bool(vector_state.get("playing", False)),
            "preset": vector_state.get("active_preset") or "Baseline",
            "symphony_mix": vector_state.get("symphony_mix") or "",
            "variety": bool(vector_state.get("rolling_variety_enabled", False)),
            "civet_kpa": sensor.get("pressure_kpa"),
            "civet_primary_enabled": bool(pc.get("enabled", False)),
            "civet_primary_pct": round(float(pc.get("volume_factor", 1.0)) * 100),
            "civet_prostate_enabled": bool(pc.get("prostate_vol_enabled", False)),
            "civet_prostate_pct": round(float(pc.get("prostate_vol_factor", 1.0)) * 100),
            "pressure_control": pc,
        },
        "gwen": gs or {},
    }


HUD_PAGE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vector + Gwendolyn VR HUD</title>
<style>
  :root {
    --bg: #0b1220; --card: #131f33; --border: #243550;
    --text: #f1f5f9; --muted: #94a3b8;
    --cyan: #38bdf8; --teal: #2dd4bf; --amber: #fbbf24; --rose: #fb7185; --violet: #a78bfa;
  }
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  body {
    margin: 0; padding: 14px; background: var(--bg); color: var(--text);
    font-family: "Segoe UI", system-ui, sans-serif; font-size: 16px;
  }
  .top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; gap: 10px; flex-wrap: wrap; }
  .title { font-size: 22px; font-weight: 700; letter-spacing: 0.3px; }
  .badges { display: flex; gap: 8px; flex-wrap: wrap; }
  .badge { padding: 6px 12px; border-radius: 999px; font-weight: 700; font-size: 14px; background: #1e293b; color: var(--muted); }
  .badge.on { background: #0f3a36; color: var(--teal); border: 1px solid #1f6b63; }
  .badge.off { background: #3b1723; color: var(--rose); border: 1px solid #6b2439; }
  .tabs { display: flex; gap: 10px; margin-bottom: 12px; flex-wrap: wrap; }
  .tab-btn { flex: 1 1 140px; min-height: 50px; font-size: 17px; font-weight: 700; border-radius: 12px; background: #131f33; border: 1px solid var(--border); color: var(--muted); cursor: pointer; }
  .tab-btn.active { background: #0f4c5c; border-color: var(--teal); color: #fff; }
  .panel { display: none; }
  .panel.active { display: block; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 14px; }
  .card h2 { margin: 0 0 10px; font-size: 17px; color: var(--cyan); display: flex; justify-content: space-between; align-items: center; }
  .row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
  button {
    flex: 1 1 auto; min-height: 48px; padding: 10px 14px; border-radius: 10px;
    border: 1px solid #334868; background: #1b2c47; color: var(--text);
    font-size: 16px; font-weight: 600; cursor: pointer; transition: transform 0.06s, background 0.12s;
  }
  button:active { transform: scale(0.97); }
  button.active { background: #0f4c5c; border-color: var(--teal); color: #fff; }
  button.primary { background: #0369a1; border-color: var(--cyan); }
  button.warn { background: #7f1d1d; border-color: var(--rose); }
  button.violet { background: #4c1d95; border-color: var(--violet); }
  .bar-wrap { margin: 8px 0; }
  .bar-label { display: flex; justify-content: space-between; font-size: 14px; color: var(--muted); margin-bottom: 4px; }
  .bar { height: 14px; background: #0b1322; border-radius: 999px; overflow: hidden; border: 1px solid var(--border); }
  .bar-fill { height: 100%; transition: width 0.25s; }
  .fill-pri { background: linear-gradient(90deg, #06b6d4, #2dd4bf); }
  .fill-pro { background: linear-gradient(90deg, #f59e0b, #fef08a); }
  .transcript { background: #0b1322; border: 1px solid var(--border); border-radius: 10px; padding: 10px; max-height: 180px; overflow-y: auto; font-size: 14px; line-height: 1.4; }
  .msg { margin-bottom: 7px; }
  .msg.user { color: var(--cyan); }
  .msg.assistant { color: #e2e8f0; }
  .hint { font-size: 13px; color: var(--muted); margin-top: 6px; }
  .remote-frame { width: 100%; height: calc(100vh - 150px); min-height: 560px; border: 1px solid var(--border); border-radius: 14px; background: #0b1220; }
  canvas.scope { width: 100%; height: 320px; background: #0d1726; border: 1px solid var(--border); border-radius: 12px; display: block; }
  .stepper { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; background: #0d1726; padding: 8px 10px; border-radius: 10px; border: 1px solid var(--border); }
  .stepper span.lbl { font-size: 14px; color: var(--muted); flex: 1; }
  .stepper span.val { font-size: 16px; font-weight: 700; min-width: 64px; text-align: center; }
  .stepper button { flex: 0 0 44px; min-height: 40px; padding: 4px; font-size: 20px; }
  .ax-checks { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; }
  .ax-chip { display: inline-flex; align-items: center; gap: 6px; padding: 8px 12px; border-radius: 10px; background: #131f33; border: 1px solid var(--border); font-weight: 700; font-size: 15px; cursor: pointer; user-select: none; }
  .ax-chip input { width: 20px; height: 20px; accent-color: var(--teal); }
  .swatch { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }
  table.stats { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 14px; }
  table.stats th, table.stats td { padding: 6px 10px; border-bottom: 1px solid var(--border); text-align: left; }
  table.stats th { color: var(--muted); }
  #toast { position: fixed; bottom: 14px; right: 14px; background: #0f3a36; color: #fff; padding: 10px 16px; border-radius: 10px; font-weight: 600; display: none; border: 1px solid var(--teal); z-index: 99; }
</style>
</head>
<body>
  <div class="top">
    <div class="title">Vector + Gwendolyn VR HUD</div>
    <div class="badges">
      <span id="b-vec" class="badge on">Vector: Online</span>
      <span id="b-gwen" class="badge">Gwendolyn: …</span>
      <span id="b-civet" class="badge">Civet: —</span>
    </div>
  </div>

  <div class="tabs">
    <button id="tab-hud" class="tab-btn active" onclick="switchTab('hud')">Session &amp; MFP</button>
    <button id="tab-remote" class="tab-btn" onclick="switchTab('remote')">Vector Remote</button>
    <button id="tab-civet" class="tab-btn" onclick="switchTab('civet')">Civet Volume</button>
    <button id="tab-sig" class="tab-btn" onclick="switchTab('sig')">Signal Quality</button>
  </div>

  <!-- Tab 1: Session & MFP -->
  <div id="panel-hud" class="panel active">
    <div class="grid">
      <div class="card">
        <h2>MultiFunPlayer Connect</h2>
        <div class="row">
          <button class="primary" onclick="mfp('heresphere')">Connect HereSphere</button>
          <button class="primary" onclick="mfp('deovr')">Connect DeoVR</button>
          <button onclick="mfp('mpchc')">Connect MPC-HC</button>
        </div>
        <div class="hint">Selects the media tab in MultiFunPlayer and clicks Connect directly via Windows UI Automation.</div>
      </div>

      <div class="card">
        <h2>Gwendolyn &amp; Dual-Voice</h2>
        <div class="row">
          <button class="primary" onclick="gwen('start_listening')">Start Listening</button>
          <button onclick="gwen('pause_listening')">Pause Mic</button>
          <button class="warn" onclick="gwen('interrupt_speech')">Interrupt</button>
        </div>
        <div class="hint" style="margin-bottom:6px">Dual-Voice Mode (Eleanor + Gwendolyn)</div>
        <div class="row" id="dv-row">
          <button data-dv="Alternate + Bounce" onclick="gwen('dual_voice_mode','Alternate + Bounce')">Alternate + Bounce</button>
          <button data-dv="Eleanor + Chime-in" onclick="gwen('dual_voice_mode','Eleanor + Chime-in')">Eleanor + Chime-in</button>
          <button data-dv="Alternate Only" onclick="gwen('dual_voice_mode','Alternate Only')">Alternate</button>
          <button data-dv="Off" onclick="gwen('dual_voice_mode','Off')">Single</button>
        </div>
        <div class="hint" style="margin-bottom:6px">Narration Density</div>
        <div class="row" id="nd-row">
          <button data-nd="High" onclick="gwen('narration_density','High')">High</button>
          <button data-nd="Present" onclick="gwen('narration_density','Present')">Present</button>
          <button data-nd="Balanced" onclick="gwen('narration_density','Balanced')">Balanced</button>
          <button data-nd="Quiet" onclick="gwen('narration_density','Quiet')">Quiet</button>
          <button data-nd="Off" onclick="gwen('narration_density','Off')">Off</button>
        </div>
        <div class="hint" style="margin-bottom:6px">Dual-Voice Scenario Arcs</div>
        <div class="row" id="sc-row">
          <button data-sc="dual_velvet_iron" class="violet" onclick="gwen('scenario','dual_velvet_iron')">Velvet &amp; Iron</button>
          <button data-sc="dual_velvet_salon" class="violet" onclick="gwen('scenario','dual_velvet_salon')">Velvet Salon</button>
          <button data-sc="dual_trial_composure" class="violet" onclick="gwen('scenario','dual_trial_composure')">Trial of Composure</button>
          <button data-sc="none" onclick="gwen('scenario','none')">Freeform</button>
        </div>
      </div>

      <div class="card">
        <h2>Vector 1A &amp; Civet Curves</h2>
        <div class="bar-wrap">
          <div class="bar-label"><span>Primary Volume (Civet)</span><span id="pri-pct">—</span></div>
          <div class="bar"><div id="pri-bar" class="bar-fill fill-pri" style="width:100%"></div></div>
        </div>
        <div class="bar-wrap">
          <div class="bar-label"><span>Prostate Volume (Civet)</span><span id="pro-pct">—</span></div>
          <div class="bar"><div id="pro-bar" class="bar-fill fill-pro" style="width:75%"></div></div>
        </div>
        <div class="hint" style="margin-bottom:6px">Presets</div>
        <div class="row">
          <button onclick="vec('/v1/preset',{preset:'Baseline'})">Baseline</button>
          <button onclick="vec('/v1/preset',{preset:'A'})">Preset A</button>
          <button onclick="vec('/v1/preset',{preset:'B'})">Preset B</button>
        </div>
        <div class="hint" style="margin-bottom:6px">Quick Effects</div>
        <div class="row">
          <button onclick="vec('/v1/effect',{effect:'caress',duration_seconds:20})">Caress</button>
          <button onclick="vec('/v1/effect',{effect:'heartbeat',duration_seconds:20})">Heartbeat</button>
          <button onclick="vec('/v1/effect',{effect:'breath',duration_seconds:20})">Breath</button>
          <button onclick="vec('/v1/effect',{effect:'mcb_edge',duration_seconds:20})">Edge</button>
          <button class="warn" onclick="vec('/v1/effect/cancel',{})">Cancel</button>
        </div>
      </div>

      <div class="card">
        <h2>Live Voices Transcript</h2>
        <div id="transcript" class="transcript"><div class="hint">Waiting for Gwendolyn session…</div></div>
      </div>
    </div>
  </div>

  <!-- Tab 2: Vector Full Remote -->
  <div id="panel-remote" class="panel">
    <iframe id="remote-iframe" class="remote-frame" title="Vector LAN Tablet Remote"></iframe>
  </div>

  <!-- Tab 3: Civet Volume -->
  <div id="panel-civet" class="panel">
    <div class="grid">
      <div class="card">
        <h2>Civet Restim Volume Controls</h2>
        <div class="row">
          <button id="btn-civ-pri" onclick="toggleCivet('enabled')">Primary Volume: …</button>
          <button id="btn-civ-pro" onclick="toggleCivet('prostate_vol_enabled')">Prostate Curve: …</button>
        </div>
        <div class="stepper"><span class="lbl">CivLOW (kPa)</span><button onclick="stepCivet('vol_civ_low',-0.1)">−</button><span id="cv-low" class="val">—</span><button onclick="stepCivet('vol_civ_low',0.1)">+</button></div>
        <div class="stepper"><span class="lbl">CivHIGH +Δ (kPa above LOW)</span><button onclick="stepCivet('delta',-0.1)">−</button><span id="cv-delta" class="val">—</span><button onclick="stepCivet('delta',0.1)">+</button></div>
        <div class="stepper"><span class="lbl">Primary Min Volume %</span><button onclick="stepCivet('vol_min',-5)">−</button><span id="cv-min" class="val">—</span><button onclick="stepCivet('vol_min',5)">+</button></div>
        <div class="stepper"><span class="lbl">Hold before recovery (s)</span><button onclick="stepCivet('vol_hold',-1)">−</button><span id="cv-hold" class="val">—</span><button onclick="stepCivet('vol_hold',1)">+</button></div>
        <div class="stepper"><span class="lbl">Recovery (s)</span><button onclick="stepCivet('vol_recovery',-0.5)">−</button><span id="cv-rec" class="val">—</span><button onclick="stepCivet('vol_recovery',0.5)">+</button></div>
        <div class="hint" style="margin-bottom:6px">Civet Biofeedback Mode (re-anchors CivLOW to live avg)</div>
        <div class="row" id="cv-mode-row">
          <button data-cm="escalate" onclick="setCivetMode('escalate')">Escalate</button>
          <button data-cm="neutral" onclick="setCivetMode('neutral')">Neutral</button>
          <button data-cm="deescalate" onclick="setCivetMode('deescalate')">De-escalate</button>
          <button data-cm="denial" class="violet" onclick="setCivetMode('denial')">Denial</button>
        </div>
        <div class="row">
          <button id="btn-civ-auto" onclick="toggleCivetAuto('auto_mode')">Auto 20s Mode: OFF</button>
          <button id="btn-civ-arc" onclick="toggleCivetAuto('denial_arc')">Arc: Denial</button>
        </div>
      </div>
      <div class="card">
        <h2>Shared Volume Response Curve <span id="cv-live-tag" style="font-size:14px;color:var(--muted)"></span></h2>
        <canvas id="civet-canvas" class="scope" width="680" height="320"></canvas>
        <div id="cv-readout" class="hint" style="margin-top:8px">Cyan = Primary (pink dot live) · White = Prostate (amber dot live)</div>
      </div>
    </div>
  </div>

  <!-- Tab 4: Signal Quality -->
  <div id="panel-sig" class="panel">
    <div class="card">
      <h2>Signal Quality (10 s live)
        <span style="display:flex;gap:6px">
          <button id="sq-out-pri" class="active" style="min-height:34px;padding:4px 12px;font-size:14px" onclick="setSqOut('primary')">Primary</button>
          <button id="sq-out-pro" style="min-height:34px;padding:4px 12px;font-size:14px" onclick="setSqOut('prostate')">Prostate</button>
        </span>
      </h2>
      <div class="ax-checks">
        <label class="ax-chip"><input type="checkbox" id="ax-V0" checked onchange="drawSig()"><span class="swatch" style="background:#38bdf8"></span>V0 Volume</label>
        <label class="ax-chip"><input type="checkbox" id="ax-C0" checked onchange="drawSig()"><span class="swatch" style="background:#fb923c"></span>C0 Frequency</label>
        <label class="ax-chip"><input type="checkbox" id="ax-P0" checked onchange="drawSig()"><span class="swatch" style="background:#4ade80"></span>P0 Pulse freq</label>
        <label class="ax-chip"><input type="checkbox" id="ax-P3" checked onchange="drawSig()"><span class="swatch" style="background:#f472b6"></span>P3 Pulse rise</label>
        <label class="ax-chip"><input type="checkbox" id="ax-P1" checked onchange="drawSig()"><span class="swatch" style="background:#facc15"></span>P1 Pulse width</label>
      </div>
      <canvas id="sig-canvas" class="scope" width="900" height="320"></canvas>
      <table class="stats">
        <thead><tr><th>Axis</th><th>Latest</th><th>Range (10 s)</th><th>Samples</th></tr></thead>
        <tbody id="sig-tbody"><tr><td colspan="4" class="hint">Waiting for Vector signal…</td></tr></tbody>
      </table>
    </div>
  </div>

  <div id="toast"></div>
<script>
let remoteLoaded = false;
let activeTab = 'hud';
let lastPressure = null;
let sqOutput = 'primary';
let lastSq = null;
const AX_COLORS = { V0:'#38bdf8', C0:'#fb923c', P0:'#4ade80', P3:'#f472b6', P1:'#facc15' };
const AX_NAMES = { V0:'V0 Volume', C0:'C0 Frequency', P0:'P0 Pulse freq', P3:'P3 Pulse rise', P1:'P1 Pulse width' };

function toast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg; t.style.display = 'block';
  clearTimeout(window._tt); window._tt = setTimeout(() => t.style.display = 'none', 2000);
}
async function post(url, body) {
  const r = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  return await r.json();
}
function switchTab(which) {
  activeTab = which;
  for (const id of ['hud','remote','civet','sig']) {
    document.getElementById('tab-'+id).classList.toggle('active', which === id);
    document.getElementById('panel-'+id).classList.toggle('active', which === id);
  }
  if (which === 'remote' && !remoteLoaded) {
    document.getElementById('remote-iframe').src = '/remote';
    remoteLoaded = true;
  }
  if (which === 'civet' && lastPressure) drawCivet(lastPressure);
  if (which === 'sig') pollSig();
}
function setSqOut(out) {
  sqOutput = out;
  document.getElementById('sq-out-pri').classList.toggle('active', out === 'primary');
  document.getElementById('sq-out-pro').classList.toggle('active', out === 'prostate');
  pollSig();
}
async function mfp(target) {
  const res = await post('/hud/mfp', {target});
  toast(res.ok ? (res.detail || `Connected ${target}`) : `MFP: ${res.error}`);
}
async function gwen(action, value=null) {
  const res = await post('/hud/gwen', {action, value});
  toast(res.ok ? `Gwendolyn: ${action}${value ? ' → '+value : ''}` : (res.error || 'Gwendolyn offline'));
  poll();
}
async function vec(path, body) {
  const res = await post('/hud/vector', {path, body});
  toast(res.ok ? 'Vector updated' : `Vector: ${res.error || 'error'}`);
  poll();
}
function evalCurve(curve, t) {
  const pts = (curve && curve.points) || [[0,100],[100,0]];
  const x = Math.max(0, Math.min(100, t * 100));
  if (x <= pts[0][0]) return pts[0][1] / 100;
  for (let i = 1; i < pts.length; i++) {
    if (x <= pts[i][0]) {
      const [x0, y0] = pts[i-1], [x1, y1] = pts[i];
      const u = (x - x0) / Math.max(1e-6, x1 - x0);
      return (y0 + (y1 - y0) * u) / 100;
    }
  }
  return pts[pts.length - 1][1] / 100;
}
function drawCivet(pc) {
  const canvas = document.getElementById('civet-canvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  const s = pc.settings || {};
  const lo = Number(s.vol_civ_low ?? 10), hi = Number(s.vol_civ_high ?? 12);
  const floor = Number(s.vol_min ?? 40);
  const padL = 46, padR = 18, padT = 20, padB = 34;
  const pw = w - padL - padR, ph = h - padT - padB;
  const cx = pct => padL + (pct / 100) * pw;
  const cy = pct => padT + (1 - pct / 100) * ph;

  ctx.strokeStyle = '#243550'; ctx.lineWidth = 1; ctx.fillStyle = '#94a3b8'; ctx.font = '12px Segoe UI';
  for (const g of [0, 25, 50, 75, 100]) {
    const y = cy(g);
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
    ctx.fillText(String(g), 10, y + 4);
  }
  for (let i = 0; i <= 4; i++) {
    const x = cx(i * 25);
    ctx.beginPath(); ctx.moveTo(x, padT); ctx.lineTo(x, h - padB); ctx.stroke();
    ctx.fillText((lo + (hi - lo) * (i / 4)).toFixed(2), x - 14, h - 12);
  }
  if (floor > 0) {
    ctx.save(); ctx.setLineDash([5,4]); ctx.strokeStyle = '#64748b';
    ctx.beginPath(); ctx.moveTo(padL, cy(floor)); ctx.lineTo(w - padR, cy(floor)); ctx.stroke();
    ctx.restore();
  }
  ctx.strokeStyle = '#7ddfcb'; ctx.lineWidth = 2.5; ctx.beginPath();
  for (let i = 0; i <= 100; i++) {
    const yPct = floor + (100 - floor) * evalCurve(s.vol_curve, i / 100);
    if (i === 0) ctx.moveTo(cx(i), cy(yPct)); else ctx.lineTo(cx(i), cy(yPct));
  }
  ctx.stroke();
  ctx.strokeStyle = '#f8fafc'; ctx.lineWidth = 2.5; ctx.beginPath();
  for (let i = 0; i <= 100; i++) {
    const yPct = 100 * evalCurve(s.prostate_vol_curve, i / 100);
    if (i === 0) ctx.moveTo(cx(i), cy(yPct)); else ctx.lineTo(cx(i), cy(yPct));
  }
  ctx.stroke();
  const vl = pc.volume_loop || {};
  if (vl.average_kpa != null) {
    ctx.fillStyle = '#f472b6'; ctx.beginPath();
    ctx.arc(cx((vl.drive || 0) * 100), cy((vl.value || 0) * 100), 6, 0, Math.PI * 2); ctx.fill();
  }
  const pl = pc.prostate_vol_loop || {};
  if (pl.average_kpa != null) {
    ctx.fillStyle = '#fbbf24'; ctx.beginPath();
    ctx.arc(cx((pl.drive || 0) * 100), cy((pl.value || 0) * 100), 6, 0, Math.PI * 2); ctx.fill();
  }
  document.getElementById('cv-low').textContent = lo.toFixed(2);
  document.getElementById('cv-delta').textContent = (hi - lo).toFixed(2);
  document.getElementById('cv-min').textContent = `${Math.round(floor)}%`;
  document.getElementById('cv-hold').textContent = `${Number(s.vol_hold ?? 5).toFixed(1)}s`;
  document.getElementById('cv-rec').textContent = `${Number(s.vol_recovery ?? 2).toFixed(1)}s`;
  const bPri = document.getElementById('btn-civ-pri');
  bPri.textContent = pc.enabled ? 'Primary Volume: ON' : 'Primary Volume: OFF';
  bPri.classList.toggle('active', !!pc.enabled);
  const bPro = document.getElementById('btn-civ-pro');
  bPro.textContent = pc.prostate_vol_enabled ? 'Prostate Curve: ON' : 'Prostate Curve: OFF';
  bPro.classList.toggle('active', !!pc.prostate_vol_enabled);
  const kpa = pc.sensor && pc.sensor.pressure_kpa != null ? `${Number(pc.sensor.pressure_kpa).toFixed(2)} kPa` : '—';
  const cm = pc.civet_mode || 'custom';
  markActive('#cv-mode-row button', 'data-cm', cm);
  const bAuto = document.getElementById('btn-civ-auto');
  if (bAuto) {
    bAuto.textContent = pc.auto_civet_mode ? `Auto 20s: ON (${pc.trend_20s || 'stable'})` : 'Auto 20s Mode: OFF';
    bAuto.classList.toggle('active', !!pc.auto_civet_mode);
  }
  const bArc = document.getElementById('btn-civ-arc');
  if (bArc) {
    bArc.textContent = pc.auto_civet_denial_arc ? 'Arc: Denial' : 'Arc: Escalate';
    bArc.classList.toggle('active', !!pc.auto_civet_denial_arc);
  }
  document.getElementById('cv-live-tag').textContent = `${cm.toUpperCase()} · ${kpa}`;
  document.getElementById('cv-readout').textContent =
    `Primary ${Math.round((pc.volume_factor ?? 1)*100)}% (cyan/pink) · Prostate ${Math.round((pc.prostate_vol_factor ?? 1)*100)}% (white/amber) · Civet ${kpa}`;
}
async function updateCivet(patch) {
  const res = await post('/hud/vector', {path:'/v1/pressure/config', body:patch});
  if (res.ok && res.pressure_control) { lastPressure = res.pressure_control; drawCivet(lastPressure); toast('Civet updated'); }
  else toast(res.error || 'Civet update failed');
}
function toggleCivet(key) {
  if (!lastPressure) return;
  updateCivet({[key]: !lastPressure[key], volume_mode: 'curve'});
}
function stepCivet(key, delta) {
  if (!lastPressure || !lastPressure.settings) return;
  const s = lastPressure.settings;
  if (key === 'delta') {
    const newHi = Math.max(Number(s.vol_civ_low) + 0.1, Number(s.vol_civ_high) + delta);
    updateCivet({vol_civ_high: Number(newHi.toFixed(2))});
  } else if (key === 'vol_civ_low') {
    const span = Number(s.vol_civ_high) - Number(s.vol_civ_low);
    const newLo = Number((Number(s.vol_civ_low) + delta).toFixed(2));
    updateCivet({vol_civ_low: newLo, vol_civ_high: Number((newLo + span).toFixed(2))});
  } else {
    const cur = Number(s[key] ?? 0);
    updateCivet({[key]: Math.max(0, Number((cur + delta).toFixed(2)))});
  }
}
async function setCivetMode(mode) {
  const res = await post('/hud/vector', {path:'/v1/semantic/civet-mode', body:{mode}});
  if (res.ok && res.pressure_control) { lastPressure = res.pressure_control; drawCivet(lastPressure); toast(`Civet mode → ${mode}`); }
  else toast(res.error || 'Civet mode failed');
}
async function toggleCivetAuto(field) {
  if (!lastPressure) return;
  const cur = field === 'auto_mode' ? !!lastPressure.auto_civet_mode : !!lastPressure.auto_civet_denial_arc;
  const res = await post('/hud/vector', {path:'/v1/semantic/civet-mode', body:{[field]: !cur}});
  if (res.ok && res.pressure_control) { lastPressure = res.pressure_control; drawCivet(lastPressure); toast('Auto Civet updated'); }
  else toast(res.error || 'Auto Civet failed');
}
function drawSig() {
  if (!lastSq) return;
  const canvas = document.getElementById('sig-canvas');
  const ctx = canvas.getContext('2d');
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  const padL = 42, padR = 16, padT = 16, padB = 28;
  const pw = w - padL - padR, ph = h - padT - padB;
  const win = Number(lastSq.window_s || 10);
  const sx = dt => padL + ((dt + win) / win) * pw;
  const sy = v => padT + (1 - v / 100) * ph;
  ctx.strokeStyle = '#243550'; ctx.lineWidth = 1; ctx.fillStyle = '#94a3b8'; ctx.font = '12px Segoe UI';
  for (const g of [0, 25, 50, 75, 100]) {
    const y = sy(g);
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
    ctx.fillText(String(g), 8, y + 4);
  }
  for (let t = -win; t <= 0; t += 2) {
    const x = sx(t);
    ctx.beginPath(); ctx.moveTo(x, padT); ctx.lineTo(x, h - padB); ctx.stroke();
    ctx.fillText(t === 0 ? 'Now' : `${t}s`, x - 10, h - 8);
  }
  const rows = [];
  for (const ax of ['V0','C0','P0','P3','P1']) {
    const chk = document.getElementById('ax-'+ax);
    if (!chk || !chk.checked) continue;
    const pts = (lastSq.series && lastSq.series[ax]) || [];
    if (pts.length > 1) {
      ctx.strokeStyle = AX_COLORS[ax]; ctx.lineWidth = 2; ctx.beginPath();
      pts.forEach((p, idx) => {
        const x = sx(p[0]), y = sy(p[1]);
        if (idx === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
      ctx.stroke();
    }
    const st = (lastSq.stats && lastSq.stats[ax]) || {};
    const lat = st.latest != null ? st.latest.toFixed(1) : '—';
    const rng = st.min != null ? `${st.min.toFixed(1)}–${st.max.toFixed(1)}` : '—';
    rows.push(`<tr><td><span class="swatch" style="background:${AX_COLORS[ax]};margin-right:6px"></span>${AX_NAMES[ax]}</td><td><b>${lat}</b></td><td>${rng}</td><td>${st.count || 0}</td></tr>`);
  }
  document.getElementById('sig-tbody').innerHTML = rows.join('') || '<tr><td colspan="4" class="hint">Select an axis above.</td></tr>';
}
async function pollSig() {
  if (activeTab !== 'sig') return;
  try {
    lastSq = await (await fetch(`/hud/signal-quality?output=${sqOutput}`)).json();
    drawSig();
  } catch (e) {}
}
function markActive(selector, attr, val) {
  document.querySelectorAll(selector).forEach(b => b.classList.toggle('active', b.getAttribute(attr) === val));
}
async function poll() {
  try {
    const s = await (await fetch('/hud/state')).json();
    const bg = document.getElementById('b-gwen');
    bg.textContent = s.gwen_online ? `Gwendolyn: ${s.gwen.state || 'Ready'}` : 'Gwendolyn: Offline';
    bg.className = 'badge ' + (s.gwen_online ? 'on' : 'off');
    const bc = document.getElementById('b-civet');
    if (s.vector && s.vector.civet_kpa != null) {
      bc.textContent = `Civet: ${Number(s.vector.civet_kpa).toFixed(2)} kPa`;
      bc.className = 'badge on';
    } else {
      bc.textContent = 'Civet: —'; bc.className = 'badge';
    }
    if (s.vector) {
      const pp = s.vector.civet_primary_pct ?? 100;
      const pr = s.vector.civet_prostate_pct ?? 100;
      document.getElementById('pri-pct').textContent = s.vector.civet_primary_enabled ? `${pp}%` : 'Off';
      document.getElementById('pri-bar').style.width = `${pp}%`;
      document.getElementById('pro-pct').textContent = s.vector.civet_prostate_enabled ? `${pr}%` : 'Off';
      document.getElementById('pro-bar').style.width = `${pr}%`;
      if (s.vector.pressure_control) {
        lastPressure = s.vector.pressure_control;
        if (activeTab === 'civet') drawCivet(lastPressure);
      }
    }
    if (s.gwen_online) {
      markActive('#dv-row button', 'data-dv', s.gwen.dual_voice_mode);
      markActive('#nd-row button', 'data-nd', s.gwen.narration_density);
      markActive('#sc-row button', 'data-sc', s.gwen.scenario);
      const box = document.getElementById('transcript');
      const items = s.gwen.recent || [];
      box.innerHTML = items.length
        ? items.map(m => `<div class="msg ${m.role}"><b>${m.role === 'user' ? 'You' : 'Voice'}:</b> ${m.text.replace(/</g,'&lt;')}</div>`).join('')
        : '<div class="hint">No spoken lines yet.</div>';
      box.scrollTop = box.scrollHeight;
    }
  } catch (e) {}
}
poll();
setInterval(poll, 1200);
setInterval(pollSig, 250);
</script>
</body>
</html>
"""
