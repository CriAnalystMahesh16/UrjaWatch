"""Unit tests for AnomalyDetector (consecutive threshold breach, Isolation Forest, recovery)."""

from datetime import datetime, timedelta, timezone

import pytest

from backend.detector import AnomalyDetector, DetectionInput


def _make_tick(
    idx: int,
    expected_kw: float,
    actual_kw: float,
    site_id: str = "rooftop_solar",
    module_temp_c: float = 42.0,
) -> DetectionInput:
    t0 = datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc)
    return DetectionInput(
        site_id=site_id,
        sim_time=t0 + timedelta(minutes=idx),
        expected_kw=expected_kw,
        actual_kw=actual_kw,
        capacity_kw=120.0,
        ambient_temp_c=28.0,
        module_temp_c=module_temp_c,
        irradiance_wm2=750.0,
    )


def test_healthy_ticks_do_not_trigger_anomaly():
    detector = AnomalyDetector(threshold_pct=0.15, consecutive_ticks=3, recovery_ticks=3)
    for i in range(25):
        anomaly, recovery, score, candidate = detector.evaluate(_make_tick(i, 100.0, 99.0))
        assert anomaly is None
        assert recovery is None
        assert candidate is False
        assert isinstance(score, float)


def test_transient_dip_below_consecutive_n_does_not_trigger():
    detector = AnomalyDetector(threshold_pct=0.15, consecutive_ticks=3, recovery_ticks=3)
    # 2 bad ticks followed by recovery should NOT fire
    for i in range(5):
        detector.evaluate(_make_tick(i, 100.0, 99.0))
    a1, _, _, c1 = detector.evaluate(_make_tick(5, 100.0, 50.0))
    a2, _, _, c2 = detector.evaluate(_make_tick(6, 100.0, 50.0))
    a3, _, _, c3 = detector.evaluate(_make_tick(7, 100.0, 98.0))
    assert c1 is True and c2 is True and c3 is False
    assert a1 is None and a2 is None and a3 is None


def test_sustained_deficit_triggers_with_exact_start_time_and_recovers():
    detector = AnomalyDetector(threshold_pct=0.15, consecutive_ticks=3, recovery_ticks=3)
    for i in range(5):
        detector.evaluate(_make_tick(i, 100.0, 99.0))

    # Fault starts at idx=5
    a5, _, _, _ = detector.evaluate(_make_tick(5, 100.0, 62.0))
    a6, _, _, _ = detector.evaluate(_make_tick(6, 100.0, 60.0))
    a7, _, score7, _ = detector.evaluate(_make_tick(7, 100.0, 61.0))

    assert a5 is None
    assert a6 is None
    assert a7 is not None
    expected_start = datetime(2026, 11, 28, 10, 5, tzinfo=timezone.utc)
    assert a7.start_time == expected_start
    assert a7.avg_residual_pct >= 0.35
    assert score7 < 0.0  # Isolation Forest scores outlier residuals negatively

    # Subsequent fault tick does not duplicate anomaly event
    a8, _, _, _ = detector.evaluate(_make_tick(8, 100.0, 60.0))
    assert a8 is None

    # Recovery requires 3 consecutive healthy ticks
    _, r9, _, _ = detector.evaluate(_make_tick(9, 100.0, 96.0))
    _, r10, _, _ = detector.evaluate(_make_tick(10, 100.0, 97.0))
    _, r11, _, _ = detector.evaluate(_make_tick(11, 100.0, 99.0))
    assert r9 is None
    assert r10 is None
    assert r11 is not None
    assert r11.consecutive_healthy_ticks == 3


def test_invalid_detector_config_raises():
    with pytest.raises(ValueError):
        AnomalyDetector(threshold_pct=0.0)
    with pytest.raises(ValueError):
        AnomalyDetector(consecutive_ticks=0)
