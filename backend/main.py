"""FastAPI backend entrypoint, REST endpoints, and WebSocket live stream for UrjaWatch."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Set

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .engine import UrjaWatchEngine
from .models import InjectRequest, RecoverRequest, init_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("urjawatch.api")


class ConnectionManager:
    """Tracks connected WebSocket dashboard clients and broadcasts JSON payloads."""

    def __init__(self) -> None:
        self.active: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.active.discard(ws)

    async def broadcast(self, payload: Dict[str, Any]) -> None:
        stale = []
        for ws in list(self.active):
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.active.discard(ws)


ws_manager = ConnectionManager()
engine = UrjaWatchEngine(cfg=settings)


async def _simulation_loop(stop_event: asyncio.Event) -> None:
    """Advance simulator by 1-min tick every TICK_INTERVAL_SECONDS (default 1.0s = 60x speed)."""
    # Seed initial 20 ticks immediately so chart opens rich and populated
    for _ in range(20):
        engine.step_once()

    while not stop_event.is_set():
        try:
            payload = await asyncio.to_thread(engine.step_once)
            await ws_manager.broadcast(payload)
        except Exception as exc:
            logger.exception("Simulation tick error: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.tick_interval_seconds)
        except asyncio.TimeoutError:
            pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    engine.bootstrap_db()
    stop_event = asyncio.Event()
    task = asyncio.create_task(_simulation_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="UrjaWatch API",
    version="1.0.0",
    description="AI O&M monitoring agent for distributed solar, battery, and EV-charger sites.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> Dict[str, Any]:
    """Liveness and safe runtime configuration metadata."""
    return {
        "status": "ok",
        "sim_speed_multiplier": settings.sim_speed_multiplier,
        "emission_factor": settings.emission_factor,
        "gemini_enabled": settings.gemini_enabled,
        "gemini_model": settings.gemini_model or None,
    }


@app.get("/api/dashboard")
@app.get("/dashboard")
def get_dashboard() -> Dict[str, Any]:
    """Return full dashboard snapshot: KPIs, sites, charts, tickets, alerts, timeline."""
    return engine.get_dashboard_snapshot()


@app.get("/api/sites/{site_id}/telemetry")
def get_site_telemetry(site_id: str, limit: int = 60) -> Dict[str, Any]:
    """Return recent telemetry readings for one site."""
    if site_id not in engine.simulator.sites:
        raise HTTPException(status_code=404, detail=f"Unknown site '{site_id}'")
    safe_limit = max(1, min(limit, 240))
    history = list(engine._recent_readings.get(site_id, []))[-safe_limit:]
    return {"site_id": site_id, "count": len(history), "readings": history}


@app.post("/inject")
@app.post("/api/inject")
async def inject_fault(req: InjectRequest) -> Dict[str, Any]:
    """Inject a simulated fault on a site on demand."""
    try:
        result = engine.inject_fault(req.site.value, req.type.value)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await ws_manager.broadcast(
        {
            "type": "fault_injected",
            "site": req.site.value,
            "fault_type": req.type.value,
            "event": result["event"],
            "dashboard": engine.get_dashboard_snapshot(),
        }
    )
    return result


@app.post("/recover")
@app.post("/api/recover")
async def recover_site(req: RecoverRequest) -> Dict[str, Any]:
    """Trigger technician fix completion so site output recovers and verifies."""
    try:
        result = engine.trigger_recovery(req.site.value)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    await ws_manager.broadcast(
        {
            "type": "recovery_triggered",
            "site": req.site.value,
            "event": result["event"],
            "dashboard": engine.get_dashboard_snapshot(),
        }
    )
    return result


@app.get("/api/tickets")
def list_tickets() -> Dict[str, Any]:
    """Return recent tickets."""
    snap = engine.get_dashboard_snapshot()
    return {"tickets": snap["tickets"]}


@app.get("/api/alerts")
def list_alerts() -> Dict[str, Any]:
    """Return recent mock WhatsApp/SMS alerts."""
    snap = engine.get_dashboard_snapshot()
    return {"alerts": snap["alerts"]}


@app.get("/api/events")
def list_events() -> Dict[str, Any]:
    """Return pipeline event log with timestamps and token counts."""
    snap = engine.get_dashboard_snapshot()
    return {"events": snap["events"]}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    """Live telemetry, anomaly, ticket, and alert WebSocket stream."""
    await ws_manager.connect(ws)
    try:
        await ws.send_json({"type": "snapshot", "dashboard": engine.get_dashboard_snapshot()})
        while True:
            # Keep socket alive and respond to optional client ping
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_text("pong")
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
    except Exception:
        ws_manager.disconnect(ws)


FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


@app.get("/", include_in_schema=False)
def serve_spa_root():
    """Serve the built React SPA when frontend/dist exists (single-container production deploy)."""
    index_file = FRONTEND_DIST / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return {
        "service": "UrjaWatch API",
        "docs": "/docs",
        "health": "/health",
        "note": "Build frontend (`cd frontend && npm run build`) to serve UI from /.",
    }
