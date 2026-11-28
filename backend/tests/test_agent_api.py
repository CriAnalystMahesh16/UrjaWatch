"""Unit tests for AI agent fallback, Pydantic validation, and engine fault->ticket->recovery loop."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.agent import diagnose_anomaly
from backend.config import Settings
from backend.engine import UrjaWatchEngine
from backend.models import Base


def test_agent_rule_fallback_returns_valid_schema_without_key():
    cfg = Settings(
        gemini_api_key="",
        gemini_model="",
        emission_factor=0.71,
        ai_input_cost_per_1m=0.075,
        ai_output_cost_per_1m=0.30,
        sim_speed_multiplier=60,
        tick_interval_seconds=1.0,
        detection_threshold_pct=0.15,
        detection_consecutive_ticks=3,
        recovery_consecutive_ticks=3,
        database_url="sqlite:///:memory:",
    )
    readings = [
        {
            "sim_time": f"2026-11-28T10:{i:02d}:00+05:30",
            "expected_kw": 100.0,
            "actual_kw": 2.0 if i >= 27 else 99.0,
            "irradiance_wm2": 820.0,
            "ambient_temp_c": 29.0,
            "module_temp_c": 46.0,
            "residual_pct": 0.98 if i >= 27 else 0.01,
            "alarms": ["INV_DC_OVER_VOLTAGE"] if i >= 27 else [],
        }
        for i in range(30)
    ]
    res = diagnose_anomaly(
        site_meta={"id": "rooftop_solar", "site_type": "rooftop_solar", "capacity_kw": 120.0, "tariff_inr": 7.8},
        recent_readings=readings,
        anomaly_meta={"start_time": readings[27]["sim_time"], "avg_residual_pct": 0.98, "avg_residual_kw": 98.0},
        cfg=cfg,
    )
    assert res.source == "rule_fallback"
    assert res.output.priority == "P1"
    assert len(res.output.fix_steps) >= 2
    assert len(res.output.summary_hi) >= 10


def test_full_engine_inject_detect_ticket_recover_loop(tmp_path):
    db_file = tmp_path / "test_urjawatch.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    test_engine = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(bind=test_engine)
    TestSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    cfg = Settings(
        gemini_api_key="",
        gemini_model="",
        emission_factor=0.71,
        ai_input_cost_per_1m=0.075,
        ai_output_cost_per_1m=0.30,
        sim_speed_multiplier=60,
        tick_interval_seconds=1.0,
        detection_threshold_pct=0.15,
        detection_consecutive_ticks=3,
        recovery_consecutive_ticks=3,
        database_url=db_url,
    )
    engine = UrjaWatchEngine(cfg=cfg, session_factory=TestSession, seed=7)
    engine.bootstrap_db()

    for _ in range(5):
        engine.step_once()

    engine.inject_fault("ev_hub", "charger_offline")
    created = []
    for _ in range(4):
        out = engine.step_once()
        created.extend(out["new_tickets"])

    assert len(created) == 1
    assert created[0]["site_id"] == "ev_hub"
    assert created[0]["status"] == "open"
    assert created[0]["loss_kwh"] > 0

    engine.trigger_recovery("ev_hub")
    verified = []
    for _ in range(5):
        out = engine.step_once()
        verified.extend(out["verified_tickets"])

    assert len(verified) == 1
    assert verified[0]["status"] == "verified_resolved"
    assert verified[0]["verified_at"] is not None


def test_input_validation_and_health_route():
    import pytest
    from pydantic import ValidationError

    from backend.main import FRONTEND_DIST, health, serve_spa_root
    from backend.models import InjectRequest

    with pytest.raises(ValidationError):
        InjectRequest(site="unknown_site", type="inverter_trip")
    with pytest.raises(ValidationError):
        InjectRequest(site="rooftop_solar", type="bad_fault")

    h = health()
    assert h["status"] == "ok"
    assert h["emission_factor"] >= 0

    root_resp = serve_spa_root()
    if (FRONTEND_DIST / "index.html").is_file():
        assert hasattr(root_resp, "path")
    else:
        assert root_resp["service"] == "UrjaWatch API"
