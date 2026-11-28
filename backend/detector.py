"""Hybrid anomaly detector: consecutive residual threshold + Isolation Forest on residuals."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Deque, Dict, List, Optional

import numpy as np
from sklearn.ensemble import IsolationForest


@dataclass(frozen=True)
class DetectionInput:
    """Single telemetry tick fed into AnomalyDetector."""

    site_id: str
    sim_time: datetime
    expected_kw: float
    actual_kw: float
    capacity_kw: float
    ambient_temp_c: float
    module_temp_c: float
    irradiance_wm2: float
    alarms: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class AnomalyEvent:
    """Emitted once per fault episode when consecutive threshold or Isolation Forest triggers."""

    site_id: str
    start_time: datetime
    detected_at_sim: datetime
    detected_at_wall: datetime
    avg_residual_pct: float
    avg_residual_kw: float
    iforest_score: float
    iforest_flagged: bool
    threshold_flagged: bool
    trigger_reason: str


@dataclass(frozen=True)
class RecoveryEvent:
    """Emitted when an anomalous site recovers back near expected output for M consecutive ticks."""

    site_id: str
    recovered_at_sim: datetime
    recovered_at_wall: datetime
    consecutive_healthy_ticks: int


@dataclass
class _SiteState:
    baseline_samples: Deque[List[float]] = field(default_factory=lambda: deque(maxlen=180))
    residual_history: Deque[float] = field(default_factory=lambda: deque(maxlen=30))
    fault_streak: List[DetectionInput] = field(default_factory=list)
    healthy_streak: int = 0
    in_anomaly: bool = False
    model: Optional[IsolationForest] = None
    ticks_since_fit: int = 0


class AnomalyDetector:
    """Detects sustained underperformance using consecutive threshold breach + Isolation Forest."""

    def __init__(
        self,
        threshold_pct: float = 0.15,
        consecutive_ticks: int = 3,
        recovery_ticks: int = 3,
        min_deficit_kw: float = 2.0,
        recovery_tolerance_pct: float = 0.08,
        seed: int = 42,
    ) -> None:
        if not 0.01 <= threshold_pct <= 0.95:
            raise ValueError("threshold_pct must be between 0.01 and 0.95")
        if consecutive_ticks < 1 or recovery_ticks < 1:
            raise ValueError("consecutive_ticks and recovery_ticks must be >= 1")
        self.threshold_pct = threshold_pct
        self.consecutive_ticks = consecutive_ticks
        self.recovery_ticks = recovery_ticks
        self.min_deficit_kw = min_deficit_kw
        self.recovery_tolerance_pct = recovery_tolerance_pct
        self._rng = np.random.default_rng(seed)
        self._sites: Dict[str, _SiteState] = {}

    def _init_site_state(self) -> _SiteState:
        state = _SiteState()
        # Bootstrap baseline clear-sky residual distribution so Isolation Forest works immediately
        for _ in range(96):
            res_pct = float(self._rng.normal(0.0, 0.016))
            cap_norm = max(-0.04, min(0.04, res_pct * 0.7))
            roll_mean = float(self._rng.normal(0.0, 0.008))
            temp_delta = float(self._rng.normal(15.0, 5.0))
            state.baseline_samples.append([res_pct, cap_norm, roll_mean, temp_delta])
        self._fit_iforest(state)
        return state

    @staticmethod
    def _fit_iforest(state: _SiteState) -> None:
        if len(state.baseline_samples) < 20:
            return
        arr = np.asarray(state.baseline_samples, dtype=np.float64)
        clf = IsolationForest(
            n_estimators=32,
            contamination=0.05,
            random_state=42,
        )
        clf.fit(arr)
        state.model = clf
        state.ticks_since_fit = 0

    def reset_site(self, site_id: str) -> None:
        """Clear site tracking state."""
        self._sites.pop(site_id, None)

    def evaluate(
        self, reading: DetectionInput
    ) -> tuple[Optional[AnomalyEvent], Optional[RecoveryEvent], float, bool]:
        """Process one tick.

        Returns (anomaly_event, recovery_event, iforest_score, is_candidate_tick).
        """
        state = self._sites.get(reading.site_id)
        if state is None:
            state = self._init_site_state()
            self._sites[reading.site_id] = state

        residual_kw = max(0.0, reading.expected_kw - reading.actual_kw)
        signed_res_pct = (reading.expected_kw - reading.actual_kw) / max(reading.expected_kw, 1.0)
        residual_pct = max(0.0, signed_res_pct)

        state.residual_history.append(signed_res_pct)
        rolling_mean = float(np.mean(list(state.residual_history)[-5:]))
        cap_norm = residual_kw / max(reading.capacity_kw, 1.0)
        temp_delta = reading.module_temp_c - reading.ambient_temp_c
        features = np.array([[signed_res_pct, cap_norm, rolling_mean, temp_delta]], dtype=np.float64)

        iforest_score = 0.0
        iforest_flagged = False
        if state.model is not None:
            iforest_score = float(state.model.decision_function(features)[0])
            pred = int(state.model.predict(features)[0])
            iforest_flagged = pred == -1 and residual_pct >= 0.10 and residual_kw >= self.min_deficit_kw

        threshold_flagged = residual_pct >= self.threshold_pct and residual_kw >= self.min_deficit_kw
        is_candidate = threshold_flagged or iforest_flagged

        anomaly_event: Optional[AnomalyEvent] = None
        recovery_event: Optional[RecoveryEvent] = None

        if is_candidate:
            state.healthy_streak = 0
            state.fault_streak.append(reading)
            if not state.in_anomaly and len(state.fault_streak) >= self.consecutive_ticks:
                state.in_anomaly = True
                streak_pcts = [
                    max(0.0, (r.expected_kw - r.actual_kw) / max(r.expected_kw, 1.0))
                    for r in state.fault_streak
                ]
                streak_kws = [max(0.0, r.expected_kw - r.actual_kw) for r in state.fault_streak]
                reasons = []
                if threshold_flagged:
                    reasons.append(f"threshold>{self.threshold_pct * 100:.0f}%x{self.consecutive_ticks}")
                if iforest_flagged:
                    reasons.append("isolation_forest_outlier")
                anomaly_event = AnomalyEvent(
                    site_id=reading.site_id,
                    start_time=state.fault_streak[0].sim_time,
                    detected_at_sim=reading.sim_time,
                    detected_at_wall=datetime.now(timezone.utc),
                    avg_residual_pct=round(float(np.mean(streak_pcts)), 4),
                    avg_residual_kw=round(float(np.mean(streak_kws)), 2),
                    iforest_score=round(iforest_score, 4),
                    iforest_flagged=iforest_flagged,
                    threshold_flagged=threshold_flagged,
                    trigger_reason="+".join(reasons) or "residual_breach",
                )
        else:
            state.fault_streak.clear()
            if state.in_anomaly:
                if residual_pct <= self.recovery_tolerance_pct:
                    state.healthy_streak += 1
                    if state.healthy_streak >= self.recovery_ticks:
                        state.in_anomaly = False
                        recovery_event = RecoveryEvent(
                            site_id=reading.site_id,
                            recovered_at_sim=reading.sim_time,
                            recovered_at_wall=datetime.now(timezone.utc),
                            consecutive_healthy_ticks=state.healthy_streak,
                        )
                        state.healthy_streak = 0
                else:
                    state.healthy_streak = 0
            else:
                # Update healthy Isolation Forest baseline only with verified normal readings
                state.baseline_samples.append([signed_res_pct, cap_norm, rolling_mean, temp_delta])
                state.ticks_since_fit += 1
                if state.ticks_since_fit >= 60:
                    self._fit_iforest(state)

        return anomaly_event, recovery_event, round(iforest_score, 4), is_candidate
