"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")
load_dotenv(Path(__file__).resolve().parent / ".env")


def _get_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Runtime settings read from environment variables."""

    gemini_api_key: str
    gemini_model: str
    emission_factor: float
    ai_input_cost_per_1m: float
    ai_output_cost_per_1m: float
    sim_speed_multiplier: int
    tick_interval_seconds: float
    detection_threshold_pct: float
    detection_consecutive_ticks: int
    recovery_consecutive_ticks: int
    database_url: str

    @property
    def gemini_enabled(self) -> bool:
        """Return True only when both API key and model env vars are configured."""
        return bool(self.gemini_api_key and self.gemini_model)


def load_settings() -> Settings:
    """Build a fresh Settings instance from the current environment."""
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "").strip(),
        emission_factor=max(0.0, _get_float("EMISSION_FACTOR", 0.71)),
        ai_input_cost_per_1m=max(0.0, _get_float("AI_INPUT_COST_PER_1M", 0.075)),
        ai_output_cost_per_1m=max(0.0, _get_float("AI_OUTPUT_COST_PER_1M", 0.30)),
        sim_speed_multiplier=max(1, _get_int("SIM_SPEED_MULTIPLIER", 60)),
        tick_interval_seconds=max(0.1, _get_float("TICK_INTERVAL_SECONDS", 1.0)),
        detection_threshold_pct=min(0.9, max(0.05, _get_float("DETECTION_THRESHOLD_PCT", 0.15))),
        detection_consecutive_ticks=max(1, _get_int("DETECTION_CONSECUTIVE_TICKS", 3)),
        recovery_consecutive_ticks=max(1, _get_int("RECOVERY_CONSECUTIVE_TICKS", 3)),
        database_url=os.getenv("DATABASE_URL", "sqlite:///./urjawatch.db").strip()
        or "sqlite:///./urjawatch.db",
    )


settings = load_settings()
