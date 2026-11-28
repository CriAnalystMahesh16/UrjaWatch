# UrjaWatch Benchmark Report

- **Fault Episodes Injected:** 50 (randomized across 4 sites × 5 fault types)
- **Diagnosis Engine Mode:** Deterministic Rule Fallback (`GEMINI_API_KEY` not set)
- **Configurable Emission Factor:** `0.71` kg CO₂/kWh (`EMISSION_FACTOR`)
- **Detection Policy:** `>15%` residual OR Isolation Forest outlier for `3` consecutive ticks

## Summary Metrics

| Metric | Value | Notes |
| --- | --- | --- |
| **Detection Delay (Mean / P95)** | **3.00 / 3 ticks** | 1 tick = 1 sim min (3.00s at 60× demo speed) |
| **Recall** | **100.0%** (50/50) | True positives / total injected faults |
| **Precision** | **100.0%** (FP=0 over 1136 healthy site-ticks) | Zero-noise false alarm resistance |
| **Diagnosis Accuracy** | **100.0%** (50/50) | Ground-truth fault class match |
| **Loss-Estimate Error (MAPE)** | **2.70%** | Ticket `loss_kwh` vs true simulated kWh loss |
| **Fault → Ticket Time (Mean / P95)** | **0.105s / 0.210s** | In-process synchronous step latency |
| **AI Diagnosis Latency (Mean)** | **0.05 ms** | Includes prompt build + validation |
| **Fix Verification Rate** | **100.0%** (50/50) | Confirmed via 3 consecutive healthy recovery ticks |
| **Avg Tokens / Diagnosis** | **0.0 in / 0.0 out (0.0 total)** | From logged `usage_metadata` |
| **AI Cost / Diagnosis** | **USD 0.000000** | Computed at configurable USD 0.075/1M in, USD 0.3/1M out |

## Methodology

1. Each of the 50 trials runs a healthy baseline window (4–7 ticks) to test false-positive precision, followed by injecting one of `inverter_trip`, `string_fault`, `soiling`, `charger_offline`, or `battery_degradation` on a randomly chosen site (`rooftop_solar`, `solar_plant`, `ev_hub`, `microgrid`).
2. Ground-truth lost energy (`true_loss_kwh`) integrates `max(0, expected_kw - actual_kw) / 60` from the exact injection tick until recovery clears the fault.
3. Because the detector back-dates `start_time` to the first tick of the consecutive fault streak, `impact.py` captures initial fault-window loss accurately with minimal MAPE.
4. Token usage and cost reflect actual logged token counts per diagnosis; when `GEMINI_API_KEY` and `GEMINI_MODEL` are unset, the deterministic fallback logs `0` API tokens (`USD 0.000000`).
