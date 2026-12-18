# Step-by-Step Setup Guide

This guide walks through setting up the full stack from scratch:

**MultiFunPlayer** → **Vector 1A** → **Primary & Prostate ReStim** → **Gwendolyn Direct (optional)**

> [!CAUTION]
> Always complete your first setup and connection tests with **stimulation hardware disconnected** and ReStim's graphical display visible. Set safe output limits in ReStim and Vector before connecting any physical hardware.

---

## Port Map at a Glance

Everything runs locally on `127.0.0.1` (`localhost`). Each connection uses its own port:

| Component | Role | Host | Default Port |
|---|---|---|---|
| **MultiFunPlayer → Vector** | Incoming T-Code (`L0`) motion stream | `127.0.0.1` | `12345` |
| **Vector → Primary ReStim** | Primary ReStim WebSocket (`/tcode`) | `127.0.0.1` | `12346` |
| **Vector → Prostate ReStim** | Second ReStim WebSocket (`/tcode`) | `127.0.0.1` | `12350` |
| **Gwendolyn Direct → Vector** | Optional local Director API | `127.0.0.1` | `11436` |

```mermaid
flowchart LR
    MFP["MultiFunPlayer<br/>offset: -2000 ms"] -->|"TCP / UDP / WS :12345"| V["Vector 1A"]
    V -->|"WebSocket :12346/tcode"| R1["Primary ReStim<br/>(Instance 1)"]
    V -->|"WebSocket :12350/tcode"| R2["Prostate ReStim<br/>(Instance 2)"]
    GW["Gwendolyn Direct<br/>(Optional AI Director)"] <-->|"HTTP :11436"| V
```

---

## Step 1: Set Up ReStim (Primary + Prostate)

If you are using **both** Primary and Prostate outputs, you must run **two separate ReStim instances**, each listening on its own WebSocket port.

### Primary ReStim (Instance 1)
1. Open your first ReStim instance.
2. Open **Preferences → Network**.
3. Enable the **WebSocket server** and set its port to **`12346`**.
4. Save/apply the setting and leave this instance running.

### Prostate ReStim (Instance 2)
1. Launch a **second** ReStim instance (separate window/shortcut/profile from Primary).
2. Open **Preferences → Network** in this second instance.
3. Enable the **WebSocket server** and change its port to **`12350`**.
   - **Important:** Do not leave both instances on `12346`. Each ReStim instance must have its own unique port, otherwise the second instance cannot bind the port and Vector will fail to connect to Prostate.
4. Save/apply the setting and leave this second instance running.

> [!TIP]
> If you only have a single ReStim setup (Primary only), you can skip Instance 2 and simply leave Prostate disconnected in Vector.

---

## Step 2: Set Up MultiFunPlayer (MFP)

1. Open **MultiFunPlayer**.
2. Add an output (WebSocket, TCP, or UDP) pointing to:
   - **Address:** `127.0.0.1`
   - **Port:** `12345`
3. Set the output **Offset** to **`-2000 ms`** (`-2.00 s`).
   - Vector uses a 2-second look-ahead buffer so phase-shifted Prostate motion and smooth transitions stay synchronized with playback.
4. *(Optional — for SexLikeReal or players without a local funscript file)*:
   - Add output axis **`A1`**, link it to **`L0`**, and give `A1` an offset of **`-60 s`** so Vector (and Gwendolyn) can see upcoming script passages.

---

## Step 3: Connect Everything in Vector 1A

1. Extract the Vector 1A release into a normal writable folder and run **`start-vector1a.bat`**.
2. Open the **Session & Connections** tab:
   - **MultiFunPlayer Input**
     - Bind address: `127.0.0.1`, Port: `12345`
     - Click **Start Listener**.
   - **ReStim Outputs — Primary WS**
     - Host: `127.0.0.1`, Port: `12346`
     - Click **Connect Primary**.
   - **ReStim Outputs — Prostate WS**
     - Host: `127.0.0.1`, Port: `12350`
     - Click **Connect Prostate**.
3. Check the status pills near the top of Vector:
   - **ReStim Primary: Connected**
   - **ReStim Prostate: Connected**
4. Connect MultiFunPlayer to `127.0.0.1:12345` and play a test script (or use Vector's manual preview).
   - Confirm that motion appears live in **both** ReStim graphical displays before attaching any physical hardware.
5. *(Optional)* In the **Automation & Input** tab, tick **Allow LAN Tablet Remote** to open the Conducted Score visualiser and live controls in a phone/tablet browser using the displayed HTTP address and PIN.

---

## Step 4 (Optional): Add Gwendolyn Direct

Vector 1A works completely standalone—Gwendolyn Direct is optional. If you want Gwendolyn to direct your Vector session locally:

### A. Enable the Director API in Vector
1. In Vector, open the **Automation & Input** tab.
2. Enable **Enable local Director API** (default port **`11436`**).
3. *(Optional)* Enable **Allow curated Director custom events** and/or **Auto-level intensity (±15% Gwendolyn band)**.
4. Click **Save Director settings**.

### B. Set Up & Launch Gwendolyn Direct
1. Download or clone [Gwendolyn Direct](https://github.com/Nephet2/gwendolyn-direct) into a normal writable folder.
2. Run **`SETUP_GWENDOLYN.bat`** once (creates `.venv` and your local config files).
3. Start your local LLM backend (e.g., **`START_MODEL.bat`** for llama.cpp, or KoboldCpp/Ollama — see `docs/MODEL_SERVER_SETUP.md` in the Gwendolyn repo).
4. *(Optional voice)* Run **`SETUP_KOKORO.bat`** once, then **`START_KOKORO.bat`** (or use Text-Only mode without voice).
5. Run **`CHECK_SETUP.bat`** to confirm both the Model server and Vector Director API checks pass.
6. Run **`START_GWENDOLYN_VECTOR.bat`** (or **`START_GWENDOLYN_VECTOR_CONSOLE.bat`** to keep a console window open for troubleshooting).

---

## Troubleshooting

### Prostate ReStim won't connect to Vector
Check these four things in order:
1. **Two instances running?** Prostate requires a second ReStim instance running alongside Primary.
2. **WebSocket server enabled?** In the Prostate ReStim window, check **Preferences → Network** and confirm the WebSocket server is enabled.
3. **Port set to `12350`?** Confirm the Prostate ReStim instance is set to port **`12350`** (not `12346`, which is already used by Primary) and matches Vector's **Prostate WS** port (`12350`).
4. **Click Connect after ReStim is open:** Start both ReStim instances first, then click **Connect Primary** and **Connect Prostate** in Vector.

### MultiFunPlayer isn't driving Vector
- Confirm Vector's **MultiFunPlayer Input** listener is started on `127.0.0.1:12345`.
- Confirm MultiFunPlayer is connected to `127.0.0.1:12345` with a **`-2000 ms`** offset.
- Check Vector's **Session & Connections** status line to verify incoming `L0` packets are arriving.

### Gwendolyn Direct can't reach Vector
- Confirm Vector is running and **Enable local Director API** is checked and saved on port **`11436`** (*Automation & Input* tab).
- Run `CHECK_SETUP.bat` in Gwendolyn to see which endpoint failed.
