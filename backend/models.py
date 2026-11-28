"""SQLAlchemy ORM tables, database session management, and Pydantic schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Float, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .config import settings


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class SiteId(str, Enum):
    ROOFTOP_SOLAR = "rooftop_solar"
    SOLAR_PLANT = "solar_plant"
    EV_HUB = "ev_hub"
    MICROGRID = "microgrid"


class FaultType(str, Enum):
    INVERTER_TRIP = "inverter_trip"
    STRING_FAULT = "string_fault"
    SOILING = "soiling"
    CHARGER_OFFLINE = "charger_offline"
    BATTERY_DEGRADATION = "battery_degradation"


class Base(DeclarativeBase):
    """Base SQLAlchemy declarative class."""


class SiteRow(Base):
    __tablename__ = "sites"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    site_type: Mapped[str] = mapped_column(String(40))
    location: Mapped[str] = mapped_column(String(120))
    capacity_kw: Mapped[float] = mapped_column(Float)
    tariff_inr: Mapped[float] = mapped_column(Float)
    technician_name: Mapped[str] = mapped_column(String(80))
    technician_phone: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="healthy")
    active_fault_type: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)


class TelemetryRow(Base):
    __tablename__ = "telemetry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[str] = mapped_column(String(40), index=True)
    sim_time: Mapped[str] = mapped_column(String(40))
    wall_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    irradiance_wm2: Mapped[float] = mapped_column(Float)
    ambient_temp_c: Mapped[float] = mapped_column(Float)
    module_temp_c: Mapped[float] = mapped_column(Float)
    expected_kw: Mapped[float] = mapped_column(Float)
    actual_kw: Mapped[float] = mapped_column(Float)
    residual_kw: Mapped[float] = mapped_column(Float)
    residual_pct: Mapped[float] = mapped_column(Float)
    performance_ratio: Mapped[float] = mapped_column(Float)
    alarms_json: Mapped[str] = mapped_column(Text, default="[]")
    injected_fault: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)


class TicketRow(Base):
    __tablename__ = "tickets"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    site_id: Mapped[str] = mapped_column(String(40), index=True)
    site_name: Mapped[str] = mapped_column(String(120))
    fault_type: Mapped[str] = mapped_column(String(48))
    priority: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(32), default="open", index=True)
    cause: Mapped[str] = mapped_column(String(280))
    confidence: Mapped[float] = mapped_column(Float)
    fix_steps_json: Mapped[str] = mapped_column(Text)
    summary_en: Mapped[str] = mapped_column(Text)
    summary_hi: Mapped[str] = mapped_column(Text)
    diagnosis_source: Mapped[str] = mapped_column(String(32))
    model_used: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    fault_start_sim_time: Mapped[str] = mapped_column(String(40))
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ticket_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    fault_to_ticket_sec: Mapped[float] = mapped_column(Float)
    loss_kwh: Mapped[float] = mapped_column(Float, default=0.0)
    loss_inr: Mapped[float] = mapped_column(Float, default=0.0)
    co2_kg: Mapped[float] = mapped_column(Float, default=0.0)
    emission_factor: Mapped[float] = mapped_column(Float, default=0.71)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    ai_latency_ms: Mapped[float] = mapped_column(Float, default=0.0)


class AlertRow(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str] = mapped_column(String(24), index=True)
    site_id: Mapped[str] = mapped_column(String(40))
    channel: Mapped[str] = mapped_column(String(24))
    recipient_name: Mapped[str] = mapped_column(String(80))
    recipient_phone: Mapped[str] = mapped_column(String(32))
    alert_type: Mapped[str] = mapped_column(String(24))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class PipelineEventRow(Base):
    __tablename__ = "pipeline_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[str] = mapped_column(String(40), index=True)
    ticket_id: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    step: Mapped[str] = mapped_column(String(48))
    message: Mapped[str] = mapped_column(Text)
    sim_time: Mapped[str] = mapped_column(String(40))
    wall_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    meta_json: Mapped[str] = mapped_column(Text, default="{}")


def build_engine(database_url: str | None = None):
    url = database_url or settings.database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args, future=True)


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(target_engine=None) -> None:
    """Create database tables if they do not exist."""
    Base.metadata.create_all(bind=target_engine or engine)


def get_db() -> Session:
    """FastAPI dependency yielding a DB session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class InjectRequest(BaseModel):
    """Input payload for fault injection."""

    site: SiteId
    type: FaultType


class RecoverRequest(BaseModel):
    """Input payload for technician recovery verification trigger."""

    site: SiteId


class DiagnosisOutput(BaseModel):
    """Structured AI diagnosis contract validated via Pydantic."""

    cause: str = Field(..., min_length=5, max_length=240)
    confidence: float = Field(..., ge=0.0, le=1.0)
    fix_steps: list[str] = Field(..., min_length=2, max_length=6)
    priority: Literal["P1", "P2", "P3"]
    summary_en: str = Field(..., min_length=10, max_length=500)
    summary_hi: str = Field(..., min_length=10, max_length=600)
