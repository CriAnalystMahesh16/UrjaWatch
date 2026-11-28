"""Unit tests for energy, tariff, and configurable CO2 impact calculations."""

import pytest

from backend.impact import calculate_co2_avoided, calculate_impact, calculate_tick_impact, get_emission_factor


def test_calculate_impact_uses_default_emission_factor(monkeypatch):
    monkeypatch.delenv("EMISSION_FACTOR", raising=False)
    # 60 minutes of 60 kW deficit = 60 kWh lost
    expected = [100.0] * 60
    actual = [40.0] * 60
    res = calculate_impact(expected, actual, tick_minutes=1.0, tariff_inr=8.0)

    assert res.loss_kwh == pytest.approx(60.0)
    assert res.loss_inr == pytest.approx(480.0)
    assert res.emission_factor == pytest.approx(0.71)
    assert res.co2_kg == pytest.approx(42.6)
    assert res.emission_factor_configurable is True
    assert res.duration_minutes == pytest.approx(60.0)


def test_emission_factor_env_override(monkeypatch):
    monkeypatch.setenv("EMISSION_FACTOR", "0.82")
    assert get_emission_factor() == pytest.approx(0.82)

    res = calculate_tick_impact(120.0, 60.0, tick_minutes=60.0, tariff_inr=5.0)
    assert res.loss_kwh == pytest.approx(60.0)
    assert res.loss_inr == pytest.approx(300.0)
    assert res.co2_kg == pytest.approx(49.2)


def test_surplus_generation_does_not_create_negative_loss():
    res = calculate_impact([80.0, 80.0], [95.0, 60.0], tick_minutes=30.0, tariff_inr=10.0, emission_factor=0.71)
    # Tick 1: max(0, -15) = 0; Tick 2: 20 kW * 0.5 h = 10 kWh
    assert res.loss_kwh == pytest.approx(10.0)
    assert res.loss_inr == pytest.approx(100.0)
    assert res.co2_kg == pytest.approx(7.1)


def test_co2_avoided_and_input_validation():
    assert calculate_co2_avoided(100.0, emission_factor=0.71) == pytest.approx(71.0)
    with pytest.raises(ValueError):
        calculate_impact([100.0], [80.0, 80.0])
    with pytest.raises(ValueError):
        calculate_impact([], [])
    with pytest.raises(ValueError):
        calculate_impact([100.0], [80.0], tick_minutes=0)
    with pytest.raises(ValueError):
        calculate_impact([100.0], [80.0], emission_factor=-0.1)
