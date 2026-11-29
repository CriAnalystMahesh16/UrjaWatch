# UrjaWatch — Autonomous AI O&M Agent for Distributed Energy Assets

UrjaWatch continuously monitors distributed solar PV, battery storage (BESS), and EV charging sites, detects sustained generation/dispatch anomalies against clear-sky baselines, invokes Gemini (`google-genai`) with structured JSON outputs (plus deterministic rule-based fallback), quantifies energy, financial (₹), and CO₂ loss, auto-dispatches O&M tickets and mock WhatsApp/SMS technician alerts, and verifies recovery once output returns to nominal levels.

## Screenshots

### 1. Live Fleet Control Room & Clear-Sky Telemetry
![UrjaWatch Live Control Room Dashboard](docs/screenshots/dashboard.png)

### 2. AI Fault Diagnosis Card (EN / हिंदी Toggle & Loss Impact)
![UrjaWatch Fault Diagnosis with Hindi Summary and Loss Quantification](docs/screenshots/fault_diagnosis.png)

### 3. Auto-Created O&M Tickets & Mock WhatsApp/SMS Alert Toasts
![UrjaWatch Tickets Table and Mock WhatsApp/SMS Technician Alerts](docs/screenshots/ticket_alert.png)

## Demo & Feature Explainer Videos

- **Full End-to-End Narrated Demo:** [`docs/demo.mp4`](docs/demo.mp4)
- **Feature Explainers (with neural voiceover):**
  1. [Live Fleet Telemetry & Clear-Sky Baseline](docs/videos/01_live_fleet_telemetry.mp4)
  2. [Hybrid Threshold + Isolation Forest Fault Detection](docs/videos/02_hybrid_anomaly_detection.mp4)
  3. [Gemini AI Diagnosis, Rule Fallback & Bilingual EN/हिंदी Card](docs/videos/03_ai_diagnosis_bilingual.mp4)
  4. [Auto-Ticketing, Multi-Fault Dispatch & Mock WhatsApp/SMS Alerts](docs/videos/04_tickets_whatsapp_alerts.mp4)
  5. [Closed-Loop Fix Verification & Automated Recovery](docs/videos/05_fix_verification_loop.mp4)

## Technology Stack

| Layer | Technologies |
| --- | --- |
| **Backend & Streaming** | Python 3.11, FastAPI, Uvicorn, WebSockets (`/ws`), Pydantic v2, `python-dotenv` |
| **Persistence** | SQLAlchemy 2.0 ORM, SQLite (`urjawatch.db`) |
| **AI & Anomaly Detection** | `google-genai` SDK (`GEMINI_API_KEY` + `GEMINI_MODEL`), `scikit-learn` Isolation Forest, NumPy, deterministic rule-based fallback |
| **Frontend UI** | React 18, TypeScript, Vite 6, Tailwind CSS (Dark/Light themes), Recharts, Lucide React |
| **Testing & Benchmarks** | `pytest`, `httpx`, 50-fault automated benchmark harness (`scripts/benchmark.py` → `benchmark.md`) |
| **Demo & Video Automation** | Playwright (Chromium), `edge-tts` neural voice synthesis, `ffmpeg` (H.264 + AAC) |

## Architecture

```mermaid
flowchart LR
    SIM["simulator.py<br/>4 Sites · 1-min ticks @ 60x<br/>Clear-sky f(irr, temp, cap)"] --> DET["detector.py<br/>Consecutive Threshold +<br/>Isolation Forest Residuals"]
    DET -->|AnomalyEvent| AGT["agent.py<br/>google-genai (GEMINI_MODEL)<br/>Pydantic + Retry + Rule Fallback"]
    DET -->|Fault Window| IMP["impact.py<br/>kWh · ₹ Tariff · CO2<br/>Configurable EMISSION_FACTOR"]
    AGT --> ENG["engine.py + SQLite<br/>Auto-Ticket + Token/Time Log"]
    IMP --> ENG
    ENG --> ALT["Mock WhatsApp / SMS Alert<br/>+ Live UI Toast"]
    ENG --> WS["FastAPI + WebSocket /ws<br/>REST /inject · /recover"]
    WS --> UI["React + Vite + Tailwind + Recharts<br/>Control Room (EN / हिंदी)"]
    SIM -->|Output >= 92% x 3 ticks| VER["Fix Verification<br/>Ticket Closed + Alert"]
    DET --> VER
```

## Project Structure

```text
UrjaWatch/
├── backend/
│   ├── agent.py          # Gemini diagnosis + Pydantic validation + 1 retry + rule fallback
│   ├── config.py         # Env configuration (.env)
│   ├── detector.py       # Hybrid consecutive threshold + Isolation Forest detector
│   ├── engine.py         # Full O&M loop + SQLite logging + verification
│   ├── impact.py         # kWh, ₹ tariff, and configurable CO2 loss calculator
│   ├── main.py           # FastAPI REST + WebSocket server + SPA static serving
│   ├── models.py         # SQLAlchemy ORM & Pydantic request/output schemas
│   ├── simulator.py      # 4-site clear-sky simulator + 5 fault injectors
│   ├── requirements.txt
│   └── tests/            # Unit tests (detector, impact, agent & loop)
├── frontend/             # React + TypeScript + Vite + Tailwind + Recharts UI
├── scripts/
│   ├── benchmark.py      # 50-fault benchmark suite -> benchmark.md
│   ├── make_explainers.py# Generates voiced feature videos + demo.mp4 + screenshots
│   └── record_demo.py    # Standalone Playwright HD demo recorder
├── docs/
│   ├── benchmark.md
│   ├── demo.mp4          # Narrated end-to-end demo video
│   ├── videos/           # 5 voiced per-feature explainer videos
│   └── screenshots/      # dashboard.png, fault_diagnosis.png, ticket_alert.png
├── Dockerfile            # Multi-stage production container (Frontend build + FastAPI)
├── railway.toml          # Railway deployment config
├── render.yaml           # Render deployment blueprint
├── .env.example
├── Makefile
├── run.sh
└── run.ps1
```

## Setup & One-Command Start

1. Copy `.env.example` to `.env` (optional: set `GEMINI_API_KEY` and `GEMINI_MODEL` to enable live Gemini diagnosis; leaves rule-based fallback active if unset).
2. Create Python 3.11 environment and install dependencies:
   ```bash
   uv venv .venv --python 3.11
   uv pip install --python .venv/Scripts/python.exe -r backend/requirements.txt
   cd frontend && npm install && cd ..
   ```
3. Start backend + frontend:
   - **Linux/macOS/Git Bash:** `make dev` or `bash run.sh`
   - **Windows PowerShell:** `./run.ps1`
4. Open `http://127.0.0.1:5173`.

## Live Demo & Production Deployment

- **Live Firebase Hosting URL:** https://urjawatch-demo-2026.web.app (`firebase.json` + `.firebaserc`, running the interactive client-side `Static Demo Mode` fallback on the free Spark plan when no remote Python API is attached via `VITE_API_BASE`)
- **Redeploy to Firebase Hosting:**
  ```bash
  cd frontend && npm run build && cd ..
  npx -y firebase-tools@latest deploy --only hosting
  ```

UrjaWatch also ships with a multi-stage [`Dockerfile`](Dockerfile) that builds `frontend/dist` and serves both the React SPA and FastAPI/WebSocket backend from a single process:

- **Single-process local production server:**
  ```bash
  cd frontend && npm run build && cd ..
  .venv/Scripts/python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
  ```
- **Docker:**
  ```bash
  docker build -t urjawatch .
  docker run -p 8000:8000 --env-file .env urjawatch
  ```
- **Cloud PaaS (Railway / Render):** Both [`railway.toml`](railway.toml) and [`render.yaml`](render.yaml) are included for direct deployment from GitHub.

## Tests & Benchmark

```bash
# Run unit tests
.venv/Scripts/python.exe -m pytest backend/tests -v

# Run 50-fault benchmark and regenerate benchmark.md
.venv/Scripts/python.exe scripts/benchmark.py
```

## 2-Minute Live Demo Script

1. Observe all 4 simulated sites (`Demo Rooftop Solar (Site A)`, `Demo Utility Solar Plant (Site B)`, `Demo Fast EV Hub (Site C)`, `Demo Solar+BESS Microgrid (Site D)`) streaming live 1-minute ticks at 60× speed (1 tick/sec) using synthetic dummy profiles.
2. In the **Inject Fault Demo Panel**, pick `Demo Rooftop Solar (Site A)` → `Inverter Trip` and click **Inject Fault** (or call `POST /inject {"site": "rooftop_solar", "type": "inverter_trip"}`).
3. Within ~3 ticks (~3s), watch the Actual curve diverge from Expected, Isolation Forest + threshold trigger, **Fault→Ticket latency badge** update, **Fault Diagnosis Card** render root cause + fix steps, toggle **EN / हिंदी**, and see the **Mock WhatsApp / SMS** toast fire.
4. Click **Apply Technician Fix & Verify** (or `POST /recover`), wait ~3 ticks for output to recover above 92%, and confirm the ticket status automatically flips to **Verified Resolved** in the Tickets Table and Live Pipeline Timeline.
