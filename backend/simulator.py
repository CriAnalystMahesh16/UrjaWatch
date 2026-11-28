"""Clear-sky telemetry simulator for 4 distributed energy sites with fault injection."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from .models import FaultType, SiteId

IST = timezone(timedelta(hours=5, minutes=30))


@dataclass
class SiteProfile:
    id: str
    name: str
    site_type: str
    location: str
    capacity_kw: float
    tariff_inr: float
    technician_name: str
    technician_phone: str
    phase_offset_min: float = 0.0


DEFAULT_SITES: tuple[SiteProfile, ...] = (
    SiteProfile(
        id=SiteId.ROOFTOP_SOLAR.value,
        name="Demo Rooftop Solar (Site A)",
        site_type="rooftop_solar",
        location="Sim Zone A",
        capacity_kw=120.0,
        tariff_inr=7.8,
        technician_name="Tech-01 (Demo)",
        technician_phone="+91-00000-00101",
        phase_offset_min=0.0,
    ),
    SiteProfile(
        id=SiteId.SOLAR_PLANT.value,
        name="Demo Utility Solar Plant (Site B)",
        site_type="solar_plant",
        location="Sim Zone B",
        capacity_kw=1000.0,
        tariff_inr=4.25,
        technician_name="Tech-02 (Demo)",
        technician_phone="+91-00000-00102",
        phase_offset_min=8.0,
    ),
    SiteProfile(
        id=SiteId.EV_HUB.value,
        name="Demo Fast EV Hub (Site C)",
        site_type="ev_hub",
        location="Sim Zone C",
        capacity_kw=300.0,
        tariff_inr=14.5,
        technician_name="Tech-03 (Demo)",
        technician_phone="+91-00000-00103",
        phase_offset_min=15.0,
    ),
    SiteProfile(
        id=SiteId.MICROGRID.value,
        name="Demo Solar+BESS Microgrid (Site D)",
        site_type="microgrid",
        location="Sim Zone D",
        capacity_kw=250.0,
        tariff_inr=9.2,
        technician_name="Tech-04 (Demo)",
        technician_phone="+91-00000-00104",
        phase_offset_min=22.0,
    ),
)


@dataclass
class SimulatedReading:
    site_id: str
    sim_time: datetime
    irradiance_wm2: float
    ambient_temp_c: float
    module_temp_c: float
    expected_kw: float
    actual_kw: float
    residual_kw: float
    residual_pct: float
    performance_ratio: float
    alarms: List[str] = field(default_factory=list)
    injected_fault: Optional[str] = None


def clear_sky_irradiance(hour_of_day: float, phase_offset_min: float = 0.0) -> float:
    """Compute clear-sky global horizontal irradiance (W/m^2) between 06:00 and 18:30."""
    shifted = hour_of_day + phase_offset_min / 60.0
    if shifted <= 6.0 or shifted >= 18.5:
        return 0.0
    solar_angle = math.pi * (shifted - 6.0) / 12.5
    base = 960.0 * (math.sin(solar_angle) ** 1.18)
    return max(0.0, round(base, 2))


def ambient_temperature(hour_of_day: float, site_type: str) -> float:
    """Compute ambient temperature curve (°C) peaking mid-afternoon."""
    peak_shift = 2.0 if site_type == "microgrid" else 0.0
    temp = 24.5 + peak_shift + 9.0 * math.sin(math.pi * max(0.0, min(1.0, (hour_of_day - 6.0) / 14.0)))
    return round(temp, 2)


def compute_expected_kw(
    site_type: str,
    irradiance_wm2: float,
    ambient_temp_c: float,
    capacity_kw: float,
    rng: random.Random | None = None,
) -> tuple[float, float]:
    """Expected kW = f(irradiance, temp, capacity) with clear-sky thermal derating + small noise.

    Returns (expected_kw, nominal_module_temp_c).
    """
    noise_factor = 1.0 + (rng.gauss(0.0, 0.008) if rng is not None else 0.0)
    module_temp_c = ambient_temp_c + (0.028 * irradiance_wm2)
    pv_thermal = max(0.75, min(1.04, 1.0 - 0.004 * max(0.0, module_temp_c - 25.0)))

    if site_type in ("rooftop_solar", "solar_plant"):
        pr_base = 0.86 if site_type == "rooftop_solar" else 0.88
        raw_kw = capacity_kw * (irradiance_wm2 / 1000.0) * pr_base * pv_thermal
    elif site_type == "ev_hub":
        # EV hub demand + solar canopy feed scales with daytime irradiance and charger thermal derate
        charger_thermal = max(0.84, 1.0 - 0.005 * max(0.0, ambient_temp_c - 31.0))
        demand_curve = 0.36 + 0.56 * (irradiance_wm2 / 1000.0)
        raw_kw = capacity_kw * demand_curve * charger_thermal
    else:
        # Solar + BESS microgrid dispatch: PV generation + scheduled battery inverter support
        pv_share = 0.68 * capacity_kw * (irradiance_wm2 / 1000.0) * 0.87 * pv_thermal
        bess_support = 0.24 * capacity_kw * (0.85 + 0.15 * (1.0 - min(1.0, irradiance_wm2 / 1000.0)))
        bess_thermal = max(0.85, 1.0 - 0.004 * max(0.0, ambient_temp_c - 30.0))
        raw_kw = pv_share + bess_support * bess_thermal

    expected_kw = max(0.0, round(raw_kw * noise_factor, 2))
    return expected_kw, round(module_temp_c, 2)


FAULT_SIGNATURES: Dict[str, tuple[tuple[float, float], List[str], float]] = {
    FaultType.INVERTER_TRIP.value: (
        (0.0, 0.05),
        ["INV_DC_OVER_VOLTAGE", "INV_TRIP_GRID_LOSS"],
        -3.0,
    ),
    FaultType.STRING_FAULT.value: (
        (0.54, 0.66),
        ["STRING_CURRENT_IMBALANCE", "MPPT_2_LOW_CURRENT"],
        1.5,
    ),
    FaultType.SOILING.value: (
        (0.71, 0.79),
        ["PR_BELOW_BASELINE_WARN"],
        2.0,
    ),
    FaultType.CHARGER_OFFLINE.value: (
        (0.32, 0.50),
        ["OCPP_HEARTBEAT_TIMEOUT", "DISPENSER_OFFLINE"],
        -1.0,
    ),
    FaultType.BATTERY_DEGRADATION.value: (
        (0.60, 0.72),
        ["BESS_CELL_TEMP_HIGH", "BESS_IR_DEGRADATION"],
        9.5,
    ),
}


class FleetSimulator:
    """Simulates 1-minute telemetry ticks across all 4 UrjaWatch sites."""

    def __init__(
        self,
        seed: int = 42,
        start_time: Optional[datetime] = None,
        daylight_window: bool = True,
    ) -> None:
        self._rng = random.Random(seed)
        self.sites: Dict[str, SiteProfile] = {s.id: s for s in DEFAULT_SITES}
        self.active_faults: Dict[str, Optional[str]] = {s_id: None for s_id in self.sites}
        self._recovery_ramp: Dict[str, int] = {s_id: 0 for s_id in self.sites}
        self.daylight_window = daylight_window
        now_ist = datetime.now(IST).replace(hour=9, minute=30, second=0, microsecond=0)
        self.sim_time: datetime = start_time or now_ist
        self.tick_count: int = 0

    def inject_fault(self, site_id: str, fault_type: str) -> None:
        """Activate a fault on the given site starting on the next telemetry tick."""
        if site_id not in self.sites:
            raise KeyError(f"Unknown site: {site_id}")
        if fault_type not in FAULT_SIGNATURES:
            raise ValueError(f"Unsupported fault type: {fault_type}")
        self.active_faults[site_id] = fault_type
        self._recovery_ramp[site_id] = 0

    def clear_fault(self, site_id: str) -> None:
        """Clear active fault and smoothly recover site output."""
        if site_id not in self.sites:
            raise KeyError(f"Unknown site: {site_id}")
        self.active_faults[site_id] = None
        self._recovery_ramp[site_id] = 2

    def step(self) -> List[SimulatedReading]:
        """Advance simulated clock by 1 minute and emit one reading per site."""
        self.tick_count += 1
        self.sim_time = self.sim_time + timedelta(minutes=1)
        if self.daylight_window and (self.sim_time.hour > 16 or (self.sim_time.hour == 16 and self.sim_time.minute >= 30)):
            # Keep live demo inside clear-sky daylight window (08:30-16:30 IST)
            self.sim_time = self.sim_time + timedelta(days=1)
            self.sim_time = self.sim_time.replace(hour=8, minute=30)

        hour_float = self.sim_time.hour + self.sim_time.minute / 60.0
        readings: List[SimulatedReading] = []

        for site_id, profile in self.sites.items():
            irr = clear_sky_irradiance(hour_float, profile.phase_offset_min)
            irr = max(80.0, irr + self._rng.gauss(0.0, 6.0))
            t_amb = ambient_temperature(hour_float, profile.site_type) + self._rng.gauss(0.0, 0.2)
            expected_kw, nominal_mod_temp = compute_expected_kw(
                profile.site_type,
                irr,
                t_amb,
                profile.capacity_kw,
                rng=self._rng,
            )

            fault = self.active_faults[site_id]
            alarms: List[str] = []
            module_temp = nominal_mod_temp

            if fault is not None:
                (low_m, high_m), sig_alarms, temp_delta = FAULT_SIGNATURES[fault]
                mult = self._rng.uniform(low_m, high_m)
                actual_kw = max(0.0, round(expected_kw * mult, 2))
                alarms = list(sig_alarms)
                module_temp = round(nominal_mod_temp + temp_delta + self._rng.gauss(0.0, 0.3), 2)
            elif self._recovery_ramp[site_id] > 0:
                ramp_mult = 0.94 if self._recovery_ramp[site_id] == 2 else 0.98
                self._recovery_ramp[site_id] -= 1
                actual_kw = max(0.0, round(expected_kw * ramp_mult, 2))
            else:
                healthy_noise = 1.0 + self._rng.gauss(0.0, 0.014)
                actual_kw = max(0.0, round(expected_kw * min(1.03, max(0.95, healthy_noise)), 2))

            residual_kw = round(expected_kw - actual_kw, 2)
            residual_pct = round(residual_kw / max(expected_kw, 1.0), 4)
            pr = round(actual_kw / max(expected_kw, 1.0), 4)

            readings.append(
                SimulatedReading(
                    site_id=site_id,
                    sim_time=self.sim_time,
                    irradiance_wm2=round(irr, 2),
                    ambient_temp_c=round(t_amb, 2),
                    module_temp_c=round(module_temp, 2),
                    expected_kw=expected_kw,
                    actual_kw=actual_kw,
                    residual_kw=residual_kw,
                    residual_pct=residual_pct,
                    performance_ratio=pr,
                    alarms=alarms,
                    injected_fault=fault,
                )
            )

        return readings
