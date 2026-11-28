"""Energy loss, financial tariff, and configurable CO2 impact quantification."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Iterable


def get_emission_factor(override: float | None = None) -> float:
    """Resolve configurable CO2 emission factor (kg CO2 / kWh), defaulting to 0.71."""
    if override is not None:
        if override < 0:
            raise ValueError("emission_factor must be non-negative")
        return float(override)
    raw = os.getenv("EMISSION_FACTOR", "0.71").strip()
    try:
        val = float(raw) if raw else 0.71
    except ValueError:
        val = 0.71
    if val < 0:
        raise ValueError("EMISSION_FACTOR must be non-negative")
    return val


@dataclass(frozen=True)
class ImpactResult:
    """Quantified energy, monetary, and carbon impact for a fault interval."""

    loss_kwh: float
    loss_inr: float
    co2_kg: float
    emission_factor: float
    emission_factor_configurable: bool
    tariff_inr: float
    duration_minutes: float


def calculate_impact(
    expected_kw_series: Iterable[float],
    actual_kw_series: Iterable[float],
    tick_minutes: float = 1.0,
    tariff_inr: float = 7.5,
    emission_factor: float | None = None,
) -> ImpactResult:
    """Integrate positive (expected - actual) power deficits over tick_minutes intervals."""
    if tick_minutes <= 0:
        raise ValueError("tick_minutes must be positive")
    if tariff_inr < 0:
        raise ValueError("tariff_inr must be non-negative")

    expected = list(expected_kw_series)
    actual = list(actual_kw_series)
    if len(expected) != len(actual):
        raise ValueError("expected_kw_series and actual_kw_series must have identical length")
    if not expected:
        raise ValueError("series cannot be empty")

    ef = get_emission_factor(emission_factor)
    hours_per_tick = tick_minutes / 60.0
    loss_kwh = sum(max(0.0, exp - act) * hours_per_tick for exp, act in zip(expected, actual))
    loss_kwh_rounded = round(loss_kwh, 4)
    loss_inr_rounded = round(loss_kwh * tariff_inr, 2)
    co2_kg_rounded = round(loss_kwh * ef, 4)

    return ImpactResult(
        loss_kwh=loss_kwh_rounded,
        loss_inr=loss_inr_rounded,
        co2_kg=co2_kg_rounded,
        emission_factor=ef,
        emission_factor_configurable=True,
        tariff_inr=round(tariff_inr, 2),
        duration_minutes=round(len(expected) * tick_minutes, 2),
    )


def calculate_tick_impact(
    expected_kw: float,
    actual_kw: float,
    tick_minutes: float = 1.0,
    tariff_inr: float = 7.5,
    emission_factor: float | None = None,
) -> ImpactResult:
    """Convenience helper for a single telemetry tick."""
    return calculate_impact(
        [expected_kw],
        [actual_kw],
        tick_minutes=tick_minutes,
        tariff_inr=tariff_inr,
        emission_factor=emission_factor,
    )


def calculate_co2_avoided(actual_kwh: float, emission_factor: float | None = None) -> float:
    """Calculate CO2 avoided (kg) from clean generation delivered."""
    if actual_kwh < 0:
        raise ValueError("actual_kwh must be non-negative")
    ef = get_emission_factor(emission_factor)
    return round(actual_kwh * ef, 4)
