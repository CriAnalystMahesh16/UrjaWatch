"""Core UrjaWatch orchestration loop: telemetry -> detect -> diagnose -> impact -> ticket -> alert -> verify."""

from __future__ import annotations

import json
import logging
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Deque, Dict, List, Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from .agent import DiagnosisResult, diagnose_anomaly
from .config import Settings, settings as default_settings
from .detector import AnomalyDetector, AnomalyEvent, DetectionInput, RecoveryEvent
from .impact import calculate_co2_avoided, calculate_impact, calculate_tick_impact
from .models import (
    AlertRow,
    PipelineEventRow,
    SessionLocal,
    SiteRow,
    TelemetryRow,
    TicketRow,
    utc_now,
)
from .simulator import DEFAULT_SITES, FleetSimulator, SimulatedReading

logger = logging.getLogger("urjawatch.engine")


class UrjaWatchEngine:
    """Coordinates simulation, anomaly detection, AI diagnosis, tickets, alerts, and fix verification."""

    def __init__(
        self,
        cfg: Settings | None = None,
        session_factory=SessionLocal,
        seed: int = 42,
        daylight_window: bool = True,
    ) -> None:
        self.cfg = cfg or default_settings
        self.session_factory = session_factory
        self.simulator = FleetSimulator(seed=seed, daylight_window=daylight_window)
        self.detector = AnomalyDetector(
            threshold_pct=self.cfg.detection_threshold_pct,
            consecutive_ticks=self.cfg.detection_consecutive_ticks,
            recovery_ticks=self.cfg.recovery_consecutive_ticks,
        )
        self._recent_readings: Dict[str, Deque[Dict[str, Any]]] = {
            s.id: deque(maxlen=90) for s in DEFAULT_SITES
        }
        self._fault_onset_wall: Dict[str, datetime] = {}
        self._open_ticket_by_site: Dict[str, str] = {}
        self._ticket_seq: int = 1000
        self._total_generated_kwh: float = 0.0
        self._total_expected_kwh: float = 0.0
        self._broadcaster: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None

    def set_broadcaster(self, fn: Callable[[Dict[str, Any]], Awaitable[None]]) -> None:
        """Attach async callback used to push live events to connected WebSocket clients."""
        self._broadcaster = fn

    def bootstrap_db(self) -> None:
        """Ensure all 4 fleet sites exist in SQLite and synchronize ticket counter."""
        with self.session_factory() as db:
            for profile in DEFAULT_SITES:
                existing = db.get(SiteRow, profile.id)
                if existing is None:
                    db.add(
                        SiteRow(
                            id=profile.id,
                            name=profile.name,
                            site_type=profile.site_type,
                            location=profile.location,
                            capacity_kw=profile.capacity_kw,
                            tariff_inr=profile.tariff_inr,
                            technician_name=profile.technician_name,
                            technician_phone=profile.technician_phone,
                            status="healthy",
                            active_fault_type=None,
                        )
                    )
                else:
                    existing.name = profile.name
                    existing.site_type = profile.site_type
                    existing.location = profile.location
                    existing.capacity_kw = profile.capacity_kw
                    existing.tariff_inr = profile.tariff_inr
                    existing.technician_name = profile.technician_name
                    existing.technician_phone = profile.technician_phone
                    existing.status = "healthy"
                    existing.active_fault_type = None

            # Close out stale active mapping and compute next ticket number
            tickets = db.scalars(select(TicketRow)).all()
            max_num = 1000
            for t in tickets:
                if t.id.startswith("UW-"):
                    try:
                        max_num = max(max_num, int(t.id.split("-", 1)[1]))
                    except ValueError:
                        pass
                if t.status == "open":
                    self._open_ticket_by_site[t.site_id] = t.id
                    site = db.get(SiteRow, t.site_id)
                    if site:
                        site.status = "fault"
                        site.active_fault_type = t.fault_type
            self._ticket_seq = max_num
            db.commit()

    def _next_ticket_id(self) -> str:
        self._ticket_seq += 1
        return f"UW-{self._ticket_seq}"

    def _log_event(
        self,
        db: Session,
        site_id: str,
        step: str,
        message: str,
        sim_time: str,
        ticket_id: Optional[str] = None,
        latency_ms: float = 0.0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        total_tokens: int = 0,
        meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        wall = utc_now()
        row = PipelineEventRow(
            site_id=site_id,
            ticket_id=ticket_id,
            step=step,
            message=message,
            sim_time=sim_time,
            wall_time=wall,
            latency_ms=round(latency_ms, 2),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            meta_json=json.dumps(meta or {}),
        )
        db.add(row)
        logger.info(
            "[%s] step=%s site=%s ticket=%s latency_ms=%.2f tokens=(in:%d,out:%d,tot:%d) %s",
            wall.isoformat(),
            step,
            site_id,
            ticket_id or "-",
            latency_ms,
            input_tokens,
            output_tokens,
            total_tokens,
            message,
        )
        return {
            "site_id": site_id,
            "ticket_id": ticket_id,
            "step": step,
            "message": message,
            "sim_time": sim_time,
            "wall_time": wall.isoformat(),
            "latency_ms": round(latency_ms, 2),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
            "meta": meta or {},
        }

    def inject_fault(self, site_id: str, fault_type: str) -> Dict[str, Any]:
        """Inject a fault on a site immediately and record the injection timestamp."""
        self.simulator.inject_fault(site_id, fault_type)
        now = utc_now()
        self._fault_onset_wall[site_id] = now
        sim_str = self.simulator.sim_time.isoformat()
        with self.session_factory() as db:
            site = db.get(SiteRow, site_id)
            if site:
                site.active_fault_type = fault_type
            event = self._log_event(
                db,
                site_id=site_id,
                step="fault_injected",
                message=f"Demo fault '{fault_type}' injected on {site_id}",
                sim_time=sim_str,
                meta={"fault_type": fault_type},
            )
            db.commit()
        return {"status": "injected", "site": site_id, "type": fault_type, "event": event}

    def trigger_recovery(self, site_id: str) -> Dict[str, Any]:
        """Simulate technician completing repair so site output recovers and verifies."""
        self.simulator.clear_fault(site_id)
        sim_str = self.simulator.sim_time.isoformat()
        with self.session_factory() as db:
            site = db.get(SiteRow, site_id)
            if site and site.status == "fault":
                site.status = "recovering"
                site.active_fault_type = None
            event = self._log_event(
                db,
                site_id=site_id,
                step="recovery_triggered",
                ticket_id=self._open_ticket_by_site.get(site_id),
                message=f"Technician fix applied on {site_id}; awaiting output verification",
                sim_time=sim_str,
            )
            db.commit()
        return {"status": "recovering", "site": site_id, "event": event}

    def step_once(self) -> Dict[str, Any]:
        """Execute one 1-minute simulated tick across all sites and run the full O&M pipeline."""
        tick_start = time.perf_counter()
        readings: List[SimulatedReading] = self.simulator.step()
        emitted_events: List[Dict[str, Any]] = []
        new_alerts: List[Dict[str, Any]] = []
        new_tickets: List[Dict[str, Any]] = []
        verified_tickets: List[Dict[str, Any]] = []
        tick_payload: List[Dict[str, Any]] = []

        with self.session_factory() as db:
            for r in readings:
                profile = self.simulator.sites[r.site_id]
                sim_str = r.sim_time.isoformat()

                self._total_generated_kwh += r.actual_kw / 60.0
                self._total_expected_kwh += r.expected_kw / 60.0

                reading_dict = {
                    "site_id": r.site_id,
                    "sim_time": sim_str,
                    "wall_time": utc_now().isoformat(),
                    "irradiance_wm2": r.irradiance_wm2,
                    "ambient_temp_c": r.ambient_temp_c,
                    "module_temp_c": r.module_temp_c,
                    "expected_kw": r.expected_kw,
                    "actual_kw": r.actual_kw,
                    "residual_kw": r.residual_kw,
                    "residual_pct": r.residual_pct,
                    "performance_ratio": r.performance_ratio,
                    "alarms": r.alarms,
                    "injected_fault": r.injected_fault,
                }
                self._recent_readings[r.site_id].append(reading_dict)

                db.add(
                    TelemetryRow(
                        site_id=r.site_id,
                        sim_time=sim_str,
                        wall_time=utc_now(),
                        irradiance_wm2=r.irradiance_wm2,
                        ambient_temp_c=r.ambient_temp_c,
                        module_temp_c=r.module_temp_c,
                        expected_kw=r.expected_kw,
                        actual_kw=r.actual_kw,
                        residual_kw=r.residual_kw,
                        residual_pct=r.residual_pct,
                        performance_ratio=r.performance_ratio,
                        alarms_json=json.dumps(r.alarms),
                        injected_fault=r.injected_fault,
                    )
                )

                det_in = DetectionInput(
                    site_id=r.site_id,
                    sim_time=r.sim_time,
                    expected_kw=r.expected_kw,
                    actual_kw=r.actual_kw,
                    capacity_kw=profile.capacity_kw,
                    ambient_temp_c=r.ambient_temp_c,
                    module_temp_c=r.module_temp_c,
                    irradiance_wm2=r.irradiance_wm2,
                    alarms=r.alarms,
                )
                det_t0 = time.perf_counter()
                anomaly_ev, recovery_ev, iforest_score, is_candidate = self.detector.evaluate(det_in)
                det_ms = (time.perf_counter() - det_t0) * 1000.0

                if is_candidate and r.site_id not in self._fault_onset_wall:
                    self._fault_onset_wall[r.site_id] = utc_now()

                reading_dict["iforest_score"] = iforest_score
                tick_payload.append(reading_dict)

                site_row = db.get(SiteRow, r.site_id)

                # Accumulate ongoing loss on open ticket for this site
                open_tid = self._open_ticket_by_site.get(r.site_id)
                if open_tid and anomaly_ev is None:
                    open_ticket = db.get(TicketRow, open_tid)
                    if open_ticket and open_ticket.status == "open":
                        tick_imp = calculate_tick_impact(
                            r.expected_kw,
                            r.actual_kw,
                            tick_minutes=1.0,
                            tariff_inr=profile.tariff_inr,
                            emission_factor=self.cfg.emission_factor,
                        )
                        open_ticket.loss_kwh = round(open_ticket.loss_kwh + tick_imp.loss_kwh, 4)
                        open_ticket.loss_inr = round(open_ticket.loss_inr + tick_imp.loss_inr, 2)
                        open_ticket.co2_kg = round(open_ticket.co2_kg + tick_imp.co2_kg, 4)

                # Handle newly detected anomaly -> Gemini diagnosis -> impact -> ticket -> alert
                if anomaly_ev is not None:
                    if site_row:
                        site_row.status = "fault"
                        site_row.active_fault_type = r.injected_fault or "detected_anomaly"

                    emitted_events.append(
                        self._log_event(
                            db,
                            site_id=r.site_id,
                            step="anomaly_detected",
                            message=(
                                f"Anomaly on {profile.name}: {anomaly_ev.avg_residual_pct * 100:.1f}% "
                                f"deficit ({anomaly_ev.avg_residual_kw:.1f} kW) via {anomaly_ev.trigger_reason}"
                            ),
                            sim_time=sim_str,
                            latency_ms=det_ms,
                            meta={
                                "start_time": anomaly_ev.start_time.isoformat(),
                                "iforest_score": anomaly_ev.iforest_score,
                                "trigger_reason": anomaly_ev.trigger_reason,
                            },
                        )
                    )

                    # Only create a new ticket if site doesn't already have an open ticket
                    if r.site_id not in self._open_ticket_by_site:
                        site_meta = {
                            "id": profile.id,
                            "name": profile.name,
                            "site_type": profile.site_type,
                            "capacity_kw": profile.capacity_kw,
                            "tariff_inr": profile.tariff_inr,
                        }
                        anomaly_meta = {
                            "start_time": anomaly_ev.start_time.isoformat(),
                            "avg_residual_pct": anomaly_ev.avg_residual_pct,
                            "avg_residual_kw": anomaly_ev.avg_residual_kw,
                            "iforest_score": anomaly_ev.iforest_score,
                            "trigger_reason": anomaly_ev.trigger_reason,
                        }
                        diag: DiagnosisResult = diagnose_anomaly(
                            site_meta=site_meta,
                            recent_readings=list(self._recent_readings[r.site_id]),
                            anomaly_meta=anomaly_meta,
                            cfg=self.cfg,
                        )

                        # Impact over streak readings since anomaly start_time
                        streak_readings = [
                            item
                            for item in self._recent_readings[r.site_id]
                            if item["sim_time"] >= anomaly_ev.start_time.isoformat()
                        ]
                        if not streak_readings:
                            streak_readings = [reading_dict]

                        imp_t0 = time.perf_counter()
                        impact = calculate_impact(
                            [x["expected_kw"] for x in streak_readings],
                            [x["actual_kw"] for x in streak_readings],
                            tick_minutes=1.0,
                            tariff_inr=profile.tariff_inr,
                            emission_factor=self.cfg.emission_factor,
                        )
                        imp_ms = (time.perf_counter() - imp_t0) * 1000.0

                        ticket_id = self._next_ticket_id()
                        ticket_created_wall = utc_now()
                        onset_wall = self._fault_onset_wall.get(r.site_id, anomaly_ev.detected_at_wall)
                        fault_to_ticket_sec = round(
                            max(0.01, (ticket_created_wall - onset_wall).total_seconds()),
                            3,
                        )

                        ticket_row = TicketRow(
                            id=ticket_id,
                            site_id=r.site_id,
                            site_name=profile.name,
                            fault_type=r.injected_fault or "detected_anomaly",
                            priority=diag.output.priority,
                            status="open",
                            cause=diag.output.cause,
                            confidence=round(diag.output.confidence, 3),
                            fix_steps_json=json.dumps(diag.output.fix_steps),
                            summary_en=diag.output.summary_en,
                            summary_hi=diag.output.summary_hi,
                            diagnosis_source=diag.source,
                            model_used=diag.model_used,
                            fault_start_sim_time=anomaly_ev.start_time.isoformat(),
                            detected_at=anomaly_ev.detected_at_wall,
                            ticket_created_at=ticket_created_wall,
                            fault_to_ticket_sec=fault_to_ticket_sec,
                            loss_kwh=impact.loss_kwh,
                            loss_inr=impact.loss_inr,
                            co2_kg=impact.co2_kg,
                            emission_factor=impact.emission_factor,
                            input_tokens=diag.input_tokens,
                            output_tokens=diag.output_tokens,
                            total_tokens=diag.total_tokens,
                            ai_latency_ms=diag.latency_ms,
                        )
                        db.add(ticket_row)
                        self._open_ticket_by_site[r.site_id] = ticket_id

                        emitted_events.append(
                            self._log_event(
                                db,
                                site_id=r.site_id,
                                ticket_id=ticket_id,
                                step="gemini_diagnosis",
                                message=(
                                    f"Diagnosed ({diag.source}): {diag.output.cause} "
                                    f"[conf {diag.output.confidence:.0%}, {diag.output.priority}]"
                                ),
                                sim_time=sim_str,
                                latency_ms=diag.latency_ms,
                                input_tokens=diag.input_tokens,
                                output_tokens=diag.output_tokens,
                                total_tokens=diag.total_tokens,
                                meta={"source": diag.source, "model": diag.model_used},
                            )
                        )
                        emitted_events.append(
                            self._log_event(
                                db,
                                site_id=r.site_id,
                                ticket_id=ticket_id,
                                step="impact_quantified",
                                message=(
                                    f"Initial loss: {impact.loss_kwh:.2f} kWh | "
                                    f"₹{impact.loss_inr:.2f} | {impact.co2_kg:.2f} kg CO2 "
                                    f"(EF={impact.emission_factor} kg/kWh)"
                                ),
                                sim_time=sim_str,
                                latency_ms=imp_ms,
                            )
                        )
                        emitted_events.append(
                            self._log_event(
                                db,
                                site_id=r.site_id,
                                ticket_id=ticket_id,
                                step="ticket_created",
                                message=(
                                    f"Ticket {ticket_id} opened ({diag.output.priority}) "
                                    f"in {fault_to_ticket_sec:.2f}s"
                                ),
                                sim_time=sim_str,
                                latency_ms=fault_to_ticket_sec * 1000.0,
                            )
                        )

                        # Mock WhatsApp + SMS technician alert
                        alert_msg = (
                            f"[UrjaWatch {diag.output.priority}] {ticket_id} @ {profile.name}: "
                            f"{diag.output.cause}. Est loss ₹{impact.loss_inr:.0f}. "
                            f"Action 1: {diag.output.fix_steps[0]}"
                        )
                        for channel in ("WhatsApp", "SMS"):
                            alert_row = AlertRow(
                                ticket_id=ticket_id,
                                site_id=r.site_id,
                                channel=channel,
                                recipient_name=profile.technician_name,
                                recipient_phone=profile.technician_phone,
                                alert_type="fault_open",
                                message=alert_msg,
                                created_at=utc_now(),
                            )
                            db.add(alert_row)
                            new_alerts.append(
                                {
                                    "ticket_id": ticket_id,
                                    "site_id": r.site_id,
                                    "site_name": profile.name,
                                    "channel": channel,
                                    "recipient_name": profile.technician_name,
                                    "recipient_phone": profile.technician_phone,
                                    "alert_type": "fault_open",
                                    "message": alert_msg,
                                    "created_at": utc_now().isoformat(),
                                }
                            )

                        emitted_events.append(
                            self._log_event(
                                db,
                                site_id=r.site_id,
                                ticket_id=ticket_id,
                                step="alert_sent",
                                message=(
                                    f"Mock WhatsApp & SMS dispatched to {profile.technician_name} "
                                    f"({profile.technician_phone})"
                                ),
                                sim_time=sim_str,
                            )
                        )
                        new_tickets.append(self._serialize_ticket(ticket_row))

                # Handle recovery verification
                if recovery_ev is not None:
                    self._fault_onset_wall.pop(r.site_id, None)
                    if site_row:
                        site_row.status = "healthy"
                        site_row.active_fault_type = None

                    tid = self._open_ticket_by_site.pop(r.site_id, None)
                    if tid:
                        ticket_row = db.get(TicketRow, tid)
                        if ticket_row and ticket_row.status != "verified_resolved":
                            ticket_row.status = "verified_resolved"
                            ticket_row.verified_at = recovery_ev.recovered_at_wall
                            verify_msg = (
                                f"[UrjaWatch RESOLVED] {tid} @ {profile.name}: Output recovered to "
                                f"{r.actual_kw:.1f} kW / {r.expected_kw:.1f} kW expected. Fix verified."
                            )
                            db.add(
                                AlertRow(
                                    ticket_id=tid,
                                    site_id=r.site_id,
                                    channel="WhatsApp",
                                    recipient_name=profile.technician_name,
                                    recipient_phone=profile.technician_phone,
                                    alert_type="fix_verified",
                                    message=verify_msg,
                                    created_at=utc_now(),
                                )
                            )
                            new_alerts.append(
                                {
                                    "ticket_id": tid,
                                    "site_id": r.site_id,
                                    "site_name": profile.name,
                                    "channel": "WhatsApp",
                                    "recipient_name": profile.technician_name,
                                    "recipient_phone": profile.technician_phone,
                                    "alert_type": "fix_verified",
                                    "message": verify_msg,
                                    "created_at": utc_now().isoformat(),
                                }
                            )
                            emitted_events.append(
                                self._log_event(
                                    db,
                                    site_id=r.site_id,
                                    ticket_id=tid,
                                    step="fix_verified",
                                    message=(
                                        f"Fix verified on {profile.name} after "
                                        f"{recovery_ev.consecutive_healthy_ticks} healthy ticks; "
                                        f"ticket {tid} closed (total loss {ticket_row.loss_kwh:.2f} kWh / "
                                        f"₹{ticket_row.loss_inr:.2f})"
                                    ),
                                    sim_time=sim_str,
                                )
                            )
                            verified_tickets.append(self._serialize_ticket(ticket_row))

            # Log periodic telemetry step summary every tick with wall latency
            tick_ms = (time.perf_counter() - tick_start) * 1000.0
            if self.simulator.tick_count % 15 == 1 or emitted_events:
                self._log_event(
                    db,
                    site_id="fleet",
                    step="telemetry_tick",
                    message=(
                        f"Sim tick #{self.simulator.tick_count} ({self.simulator.sim_time.strftime('%H:%M')} IST) "
                        f"processed 4 sites"
                    ),
                    sim_time=self.simulator.sim_time.isoformat(),
                    latency_ms=tick_ms,
                )

            # Prune very old telemetry rows to keep SQLite brisk during long demos
            if self.simulator.tick_count % 60 == 0:
                cutoff_id = db.scalar(
                    select(TelemetryRow.id).order_by(desc(TelemetryRow.id)).offset(2400).limit(1)
                )
                if cutoff_id is not None:
                    db.query(TelemetryRow).filter(TelemetryRow.id < cutoff_id).delete()

            db.commit()

        snapshot = self.get_dashboard_snapshot()
        return {
            "type": "tick",
            "sim_time": self.simulator.sim_time.isoformat(),
            "tick_count": self.simulator.tick_count,
            "readings": tick_payload,
            "events": emitted_events,
            "new_alerts": new_alerts,
            "new_tickets": new_tickets,
            "verified_tickets": verified_tickets,
            "dashboard": snapshot,
        }

    @staticmethod
    def _serialize_ticket(t: TicketRow) -> Dict[str, Any]:
        return {
            "id": t.id,
            "site_id": t.site_id,
            "site_name": t.site_name,
            "fault_type": t.fault_type,
            "priority": t.priority,
            "status": t.status,
            "cause": t.cause,
            "confidence": t.confidence,
            "fix_steps": json.loads(t.fix_steps_json),
            "summary_en": t.summary_en,
            "summary_hi": t.summary_hi,
            "diagnosis_source": t.diagnosis_source,
            "model_used": t.model_used,
            "fault_start_sim_time": t.fault_start_sim_time,
            "detected_at": t.detected_at.isoformat() if t.detected_at else None,
            "ticket_created_at": t.ticket_created_at.isoformat() if t.ticket_created_at else None,
            "verified_at": t.verified_at.isoformat() if t.verified_at else None,
            "fault_to_ticket_sec": t.fault_to_ticket_sec,
            "loss_kwh": t.loss_kwh,
            "loss_inr": t.loss_inr,
            "co2_kg": t.co2_kg,
            "emission_factor": t.emission_factor,
            "input_tokens": t.input_tokens,
            "output_tokens": t.output_tokens,
            "total_tokens": t.total_tokens,
            "ai_latency_ms": t.ai_latency_ms,
        }

    def get_dashboard_snapshot(self) -> Dict[str, Any]:
        """Build complete dashboard payload from SQLite + in-memory telemetry tail."""
        with self.session_factory() as db:
            sites = db.scalars(select(SiteRow)).all()
            tickets = db.scalars(
                select(TicketRow).order_by(desc(TicketRow.ticket_created_at)).limit(50)
            ).all()
            alerts = db.scalars(select(AlertRow).order_by(desc(AlertRow.created_at)).limit(30)).all()
            events = db.scalars(
                select(PipelineEventRow).order_by(desc(PipelineEventRow.id)).limit(60)
            ).all()

        ticket_list = [self._serialize_ticket(t) for t in tickets]
        open_tickets = [t for t in ticket_list if t["status"] == "open"]

        energy_lost_kwh = round(sum(t["loss_kwh"] for t in ticket_list), 2)
        money_lost_inr = round(sum(t["loss_inr"] for t in ticket_list), 2)
        co2_avoided_kg = round(
            calculate_co2_avoided(self._total_generated_kwh, self.cfg.emission_factor), 2
        )

        # Uptime across sites based on healthy vs fault site statuses and recent readings
        healthy_sites = sum(1 for s in sites if s.status == "healthy")
        if self._total_expected_kwh > 0:
            gen_ratio = min(100.0, (self._total_generated_kwh / self._total_expected_kwh) * 100.0)
            site_ratio = (healthy_sites / max(1, len(sites))) * 100.0
            fleet_uptime_pct = round(0.4 * site_ratio + 0.6 * gen_ratio, 1)
        else:
            fleet_uptime_pct = 100.0

        latencies = [t["fault_to_ticket_sec"] for t in ticket_list if t["fault_to_ticket_sec"] is not None]
        latest_latency_sec = latencies[0] if latencies else 0.0
        avg_latency_sec = round(sum(latencies) / len(latencies), 2) if latencies else 0.0

        total_tokens = sum(t["total_tokens"] for t in ticket_list)
        total_input_tokens = sum(t["input_tokens"] for t in ticket_list)
        total_output_tokens = sum(t["output_tokens"] for t in ticket_list)

        sites_payload = []
        for s in sites:
            tail = list(self._recent_readings.get(s.id, []))
            latest = tail[-1] if tail else None
            sites_payload.append(
                {
                    "id": s.id,
                    "name": s.name,
                    "site_type": s.site_type,
                    "location": s.location,
                    "capacity_kw": s.capacity_kw,
                    "tariff_inr": s.tariff_inr,
                    "technician_name": s.technician_name,
                    "technician_phone": s.technician_phone,
                    "status": s.status,
                    "active_fault_type": s.active_fault_type,
                    "latest": latest,
                    "history": tail[-60:],
                }
            )

        return {
            "sim_time": self.simulator.sim_time.isoformat(),
            "tick_count": self.simulator.tick_count,
            "config": {
                "emission_factor": self.cfg.emission_factor,
                "emission_factor_configurable": True,
                "sim_speed_multiplier": self.cfg.sim_speed_multiplier,
                "gemini_enabled": self.cfg.gemini_enabled,
                "gemini_model": self.cfg.gemini_model or "rule_fallback",
                "detection_threshold_pct": self.cfg.detection_threshold_pct,
                "detection_consecutive_ticks": self.cfg.detection_consecutive_ticks,
            },
            "kpis": {
                "energy_lost_today_kwh": energy_lost_kwh,
                "revenue_lost_today_inr": money_lost_inr,
                "co2_avoided_kg": co2_avoided_kg,
                "open_faults_count": len(open_tickets),
                "p1_open_count": sum(1 for t in open_tickets if t["priority"] == "P1"),
                "fleet_uptime_pct": fleet_uptime_pct,
                "latest_fault_to_ticket_sec": latest_latency_sec,
                "avg_fault_to_ticket_sec": avg_latency_sec,
                "total_tokens_used": total_tokens,
                "total_input_tokens": total_input_tokens,
                "total_output_tokens": total_output_tokens,
            },
            "sites": sites_payload,
            "tickets": ticket_list,
            "alerts": [
                {
                    "id": a.id,
                    "ticket_id": a.ticket_id,
                    "site_id": a.site_id,
                    "channel": a.channel,
                    "recipient_name": a.recipient_name,
                    "recipient_phone": a.recipient_phone,
                    "alert_type": a.alert_type,
                    "message": a.message,
                    "created_at": a.created_at.isoformat(),
                }
                for a in alerts
            ],
            "events": [
                {
                    "id": e.id,
                    "site_id": e.site_id,
                    "ticket_id": e.ticket_id,
                    "step": e.step,
                    "message": e.message,
                    "sim_time": e.sim_time,
                    "wall_time": e.wall_time.isoformat(),
                    "latency_ms": e.latency_ms,
                    "input_tokens": e.input_tokens,
                    "output_tokens": e.output_tokens,
                    "total_tokens": e.total_tokens,
                    "meta": json.loads(e.meta_json or "{}"),
                }
                for e in events
            ],
        }
