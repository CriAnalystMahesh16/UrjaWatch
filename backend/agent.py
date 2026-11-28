"""Gemini AI diagnosis agent with compact JSON context, Pydantic validation, retry, and fallback."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from pydantic import ValidationError

from .config import Settings, settings as default_settings
from .models import DiagnosisOutput

logger = logging.getLogger("urjawatch.agent")


@dataclass(frozen=True)
class DiagnosisResult:
    """Result returned by diagnose_anomaly including source, latency, and token accounting."""

    output: DiagnosisOutput
    source: str  # "gemini" | "rule_fallback"
    model_used: Optional[str]
    input_tokens: int
    output_tokens: int
    total_tokens: int
    latency_ms: float
    attempts: int
    fallback_reason: Optional[str] = None


def build_compact_context(
    site_meta: Dict[str, Any],
    recent_readings: List[Dict[str, Any]],
    anomaly_meta: Dict[str, Any],
) -> Dict[str, Any]:
    """Assemble a compact token-efficient JSON payload of last 30 readings, alarms, and weather."""
    tail = recent_readings[-30:]
    compact_readings = [
        {
            "t": str(r.get("sim_time", ""))[-14:-6] if len(str(r.get("sim_time", ""))) >= 14 else str(r.get("sim_time", "")),
            "exp": round(float(r.get("expected_kw", 0.0)), 1),
            "act": round(float(r.get("actual_kw", 0.0)), 1),
            "irr": round(float(r.get("irradiance_wm2", 0.0)), 0),
            "t_mod": round(float(r.get("module_temp_c", 0.0)), 1),
            "res_pct": round(float(r.get("residual_pct", 0.0)) * 100.0, 1),
        }
        for r in tail
    ]

    alarm_counts: Dict[str, int] = {}
    for r in tail:
        for code in r.get("alarms", []):
            alarm_counts[code] = alarm_counts.get(code, 0) + 1

    active_alarms: Dict[str, int] = {}
    for r in tail[-3:]:
        for code in r.get("alarms", []):
            active_alarms[code] = active_alarms.get(code, 0) + 1

    latest = tail[-1] if tail else {}
    irr_now = float(latest.get("irradiance_wm2", 0.0))
    weather_cond = "clear_sky" if irr_now >= 500 else ("partly_cloudy" if irr_now >= 200 else "low_irradiance")

    return {
        "site": {
            "id": site_meta.get("id"),
            "type": site_meta.get("site_type"),
            "capacity_kw": site_meta.get("capacity_kw"),
            "tariff_inr": site_meta.get("tariff_inr"),
        },
        "anomaly": {
            "start_time": anomaly_meta.get("start_time"),
            "avg_deficit_pct": round(float(anomaly_meta.get("avg_residual_pct", 0.0)) * 100.0, 1),
            "avg_deficit_kw": round(float(anomaly_meta.get("avg_residual_kw", 0.0)), 2),
            "iforest_score": anomaly_meta.get("iforest_score"),
            "trigger": anomaly_meta.get("trigger_reason"),
        },
        "weather": {
            "irradiance_wm2": irr_now,
            "ambient_temp_c": latest.get("ambient_temp_c"),
            "module_temp_c": latest.get("module_temp_c"),
            "condition": weather_cond,
        },
        "alarms": active_alarms,
        "alarm_history_30m": alarm_counts,
        "readings_last_30": compact_readings,
    }


def rule_based_diagnosis(context: Dict[str, Any]) -> DiagnosisOutput:
    """Deterministic fallback diagnosis driven by alarm codes, residual profile, and temperature."""
    alarms = set(context.get("alarms", {}).keys())
    anomaly = context.get("anomaly", {})
    weather = context.get("weather", {})
    site = context.get("site", {})

    deficit_pct = float(anomaly.get("avg_deficit_pct", 0.0))
    site_type = str(site.get("type", ""))
    t_amb = float(weather.get("ambient_temp_c") or 28.0)
    t_mod = float(weather.get("module_temp_c") or 40.0)
    irr = float(weather.get("irradiance_wm2") or 500.0)
    expected_mod_temp = t_amb + 0.028 * irr
    temp_excess = t_mod - expected_mod_temp

    # 1. Explicit alarm checks across all 5 fault classes first
    if "INV_DC_OVER_VOLTAGE" in alarms or "INV_TRIP_GRID_LOSS" in alarms:
        return DiagnosisOutput(
            cause="Inverter DC-link over-voltage / grid-sync trip causing complete generation loss",
            confidence=0.94,
            fix_steps=[
                "Inspect inverter fault register and verify DC bus voltage & AC grid phase synchronization.",
                "Check DC isolator, surge protection device (SPD), and AC breaker status before reset.",
                "Execute controlled inverter soft-restart and verify ramp-up to expected kW curve.",
            ],
            priority="P1",
            summary_en=(
                f"Critical inverter trip detected ({deficit_pct:.1f}% output loss). "
                "Immediate breaker, DC bus, and grid-sync inspection required."
            ),
            summary_hi=(
                f"इन्वर्टर ट्रिप की गंभीर खराबी मिली है ({deficit_pct:.1f}% उत्पादन नुकसान)। "
                "तुरंत डीसी बस वोल्टेज, ब्रेकर और ग्रिड सिंक की जांच कर इन्वर्टर रीसेट करें।"
            ),
        )

    if "OCPP_HEARTBEAT_TIMEOUT" in alarms or "DISPENSER_OFFLINE" in alarms:
        return DiagnosisOutput(
            cause="EV fast-charger dispenser bank offline due to OCPP communication/power module fault",
            confidence=0.92,
            fix_steps=[
                "Verify OCPP backend heartbeat, 4G/Ethernet gateway connectivity, and charger HMI status.",
                "Cycle AC input MCB for affected DC fast-charger dispensers and clear contactor interlock.",
                "Run test charging handshake and confirm dispenser capacity restores to baseline.",
            ],
            priority="P1" if deficit_pct >= 55.0 else "P2",
            summary_en=(
                f"EV charging hub capacity dropped by {deficit_pct:.1f}% with OCPP dispenser timeout. "
                "Restart offline dispensers and verify network gateway."
            ),
            summary_hi=(
                f"ईवी चार्जिंग हब की क्षमता में {deficit_pct:.1f}% की गिरावट और OCPP कनेक्शन त्रुटि मिली है। "
                "ऑफलाइन डिस्पेंसर और नेटवर्क गेटवे को रीस्टार्ट कर जांचें।"
            ),
        )

    if "BESS_CELL_TEMP_HIGH" in alarms or "BESS_IR_DEGRADATION" in alarms:
        return DiagnosisOutput(
            cause="BESS battery rack thermal derating and elevated cell internal resistance reducing dispatch",
            confidence=0.91,
            fix_steps=[
                "Inspect BESS HVAC / liquid cooling loop, airflow filters, and rack cell temperature spread.",
                "Verify BMS state-of-health (SOH), cell voltage balance, and DC contactor thermal sensors.",
                "Apply temporary charge/discharge C-rate limit until pack temperature normalizes.",
            ],
            priority="P2",
            summary_en=(
                f"Battery thermal derating detected (+{max(0.0, temp_excess):.1f}°C above baseline, "
                f"{deficit_pct:.1f}% deficit). Inspect BESS cooling and BMS cell delta."
            ),
            summary_hi=(
                f"बैटरी पैक में अधिक तापमान और क्षमता क्षरण ({deficit_pct:.1f}% कमी) पाया गया है। "
                "BESS कूलिंग सिस्टम और BMS सेल बैलेंस की तुरंत जांच करें।"
            ),
        )

    if "STRING_CURRENT_IMBALANCE" in alarms or "MPPT_2_LOW_CURRENT" in alarms:
        return DiagnosisOutput(
            cause="PV string current imbalance or open string fuse on MPPT combiner channel",
            confidence=0.90,
            fix_steps=[
                "Check DC combiner box string fuses and measure open-circuit voltage (Voc) per string.",
                "Inspect MC4 connectors and homerun DC cabling for thermal hotspots or loose terminations.",
                "Replace blown string fuse / reseat connector and confirm MPPT current balance.",
            ],
            priority="P2",
            summary_en=(
                f"PV string fault detected causing {deficit_pct:.1f}% generation shortfall. "
                "Inspect combiner fuses, MC4 joints, and MPPT current."
            ),
            summary_hi=(
                f"सोलर स्ट्रिंग में करंट असंतुलन के कारण {deficit_pct:.1f}% बिजली उत्पादन कम हुआ है। "
                "कंबाइनर बॉक्स फ्यूज, MC4 कनेक्टर और MPPT चैनल की जांच करें।"
            ),
        )

    if "PR_BELOW_BASELINE_WARN" in alarms:
        return DiagnosisOutput(
            cause="PV module soiling / dust accumulation reducing effective irradiance and performance ratio",
            confidence=0.88,
            fix_steps=[
                "Dispatch cleaning crew for dry/wet PV array washing and inspect bird-droppings or shading.",
                "Compare reference pyranometer irradiance against clean control string output.",
                "Verify Performance Ratio returns above 84% after module cleaning cycle.",
            ],
            priority="P3" if deficit_pct < 28.0 else "P2",
            summary_en=(
                f"Sustained {deficit_pct:.1f}% performance ratio drop consistent with module soiling. "
                "Schedule surface cleaning and re-verify output."
            ),
            summary_hi=(
                f"सोलर पैनलों पर धूल जमने (सोइलिंग) से उत्पादन में {deficit_pct:.1f}% की लगातार कमी है। "
                "पैनलों की सफाई कराएं और आउटपुट की दोबारा जांच करें।"
            ),
        )

    # 2. Telemetry-signature heuristics when alarms are absent
    if deficit_pct >= 80.0:
        return DiagnosisOutput(
            cause="Inverter trip or AC/DC disconnect outage causing near-total generation loss",
            confidence=0.87,
            fix_steps=[
                "Inspect inverter fault register and verify DC bus voltage & AC grid phase synchronization.",
                "Check DC isolator, surge protection device (SPD), and AC breaker status before reset.",
                "Execute controlled inverter soft-restart and verify ramp-up to expected kW curve.",
            ],
            priority="P1",
            summary_en=(
                f"Critical inverter outage detected ({deficit_pct:.1f}% output loss). "
                "Immediate breaker and grid-sync inspection required."
            ),
            summary_hi=(
                f"इन्वर्टर ट्रिप की गंभीर खराबी मिली है ({deficit_pct:.1f}% उत्पादन नुकसान)। "
                "तुरंत ब्रेकर और ग्रिड सिंक की जांच कर इन्वर्टर रीसेट करें।"
            ),
        )

    if site_type == "ev_hub" and deficit_pct >= 45.0:
        return DiagnosisOutput(
            cause="EV fast-charger dispenser bank offline reducing hub dispatch capacity",
            confidence=0.84,
            fix_steps=[
                "Verify OCPP backend heartbeat, 4G/Ethernet gateway connectivity, and charger HMI status.",
                "Cycle AC input MCB for affected DC fast-charger dispensers and clear contactor interlock.",
                "Run test charging handshake and confirm dispenser capacity restores to baseline.",
            ],
            priority="P1" if deficit_pct >= 55.0 else "P2",
            summary_en=(
                f"EV charging hub capacity dropped by {deficit_pct:.1f}%. "
                "Restart offline dispensers and verify network gateway."
            ),
            summary_hi=(
                f"ईवी चार्जिंग हब की क्षमता में {deficit_pct:.1f}% की गिरावट मिली है। "
                "ऑफलाइन डिस्पेंसर और नेटवर्क गेटवे को रीस्टार्ट कर जांचें।"
            ),
        )

    if temp_excess >= 6.0:
        return DiagnosisOutput(
            cause="BESS battery rack thermal derating reducing available power dispatch",
            confidence=0.83,
            fix_steps=[
                "Inspect BESS HVAC / liquid cooling loop, airflow filters, and rack cell temperature spread.",
                "Verify BMS state-of-health (SOH), cell voltage balance, and DC contactor thermal sensors.",
                "Apply temporary charge/discharge C-rate limit until pack temperature normalizes.",
            ],
            priority="P2",
            summary_en=(
                f"Thermal derating detected (+{max(0.0, temp_excess):.1f}°C above baseline, "
                f"{deficit_pct:.1f}% deficit). Inspect cooling and BMS cell delta."
            ),
            summary_hi=(
                f"बैटरी पैक में अधिक तापमान और क्षमता क्षरण ({deficit_pct:.1f}% कमी) पाया गया है। "
                "कूलिंग सिस्टम और BMS सेल बैलेंस की तुरंत जांच करें।"
            ),
        )

    if 32.0 <= deficit_pct < 60.0:
        return DiagnosisOutput(
            cause="PV string current imbalance or open string fuse on MPPT combiner channel",
            confidence=0.82,
            fix_steps=[
                "Check DC combiner box string fuses and measure open-circuit voltage (Voc) per string.",
                "Inspect MC4 connectors and homerun DC cabling for thermal hotspots or loose terminations.",
                "Replace blown string fuse / reseat connector and confirm MPPT current balance.",
            ],
            priority="P2",
            summary_en=(
                f"Probable PV string fault causing {deficit_pct:.1f}% generation shortfall. "
                "Inspect combiner fuses, MC4 joints, and MPPT current."
            ),
            summary_hi=(
                f"सोलर स्ट्रिंग में करंट असंतुलन के कारण {deficit_pct:.1f}% बिजली उत्पादन कम हुआ है। "
                "कंबाइनर बॉक्स फ्यूज, MC4 कनेक्टर और MPPT चैनल की जांच करें।"
            ),
        )

    return DiagnosisOutput(
        cause="PV module soiling / dust accumulation reducing effective irradiance and performance ratio",
        confidence=0.80,
        fix_steps=[
            "Dispatch cleaning crew for dry/wet PV array washing and inspect bird-droppings or shading.",
            "Compare reference pyranometer irradiance against clean control string output.",
            "Verify Performance Ratio returns above 84% after module cleaning cycle.",
        ],
        priority="P3" if deficit_pct < 28.0 else "P2",
        summary_en=(
            f"Sustained {deficit_pct:.1f}% performance ratio drop consistent with module soiling. "
            "Schedule surface cleaning and re-verify output."
        ),
        summary_hi=(
            f"सोलर पैनलों पर धूल जमने (सोइलिंग) से उत्पादन में {deficit_pct:.1f}% की लगातार कमी है। "
            "पैनलों की सफाई कराएं और आउटपुट की दोबारा जांच करें।"
        ),
    )


def _extract_usage(response: Any) -> tuple[int, int, int]:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return 0, 0, 0
    inp = int(getattr(usage, "prompt_token_count", 0) or 0)
    out = int(getattr(usage, "candidates_token_count", 0) or 0)
    tot = int(getattr(usage, "total_token_count", 0) or (inp + out))
    return inp, out, tot


def diagnose_anomaly(
    site_meta: Dict[str, Any],
    recent_readings: List[Dict[str, Any]],
    anomaly_meta: Dict[str, Any],
    cfg: Settings | None = None,
) -> DiagnosisResult:
    """Diagnose an anomaly using Gemini (with 1 retry) or deterministic rule-based fallback."""
    active_cfg = cfg or default_settings
    context = build_compact_context(site_meta, recent_readings, anomaly_meta)
    start_ts = time.perf_counter()

    if not active_cfg.gemini_enabled:
        output = rule_based_diagnosis(context)
        latency_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
        return DiagnosisResult(
            output=output,
            source="rule_fallback",
            model_used=None,
            input_tokens=0,
            output_tokens=0,
            total_tokens=0,
            latency_ms=latency_ms,
            attempts=0,
            fallback_reason="missing_gemini_api_key_or_model",
        )

    prompt = (
        "You are UrjaWatch, a senior renewable energy O&M diagnostic AI for solar PV, BESS, and EV chargers.\n"
        "Analyze the compact JSON telemetry (last 30 1-minute readings, alarms, weather, anomaly metrics) "
        "and return ONLY valid JSON matching the DiagnosisOutput schema:\n"
        "- cause: concise technical root cause\n"
        "- confidence: float 0.0 to 1.0\n"
        "- fix_steps: 2 to 6 actionable field technician steps\n"
        "- priority: P1 (critical >50% loss or offline), P2 (major 25-50% loss or thermal risk), P3 (minor/soiling)\n"
        "- summary_en: 1-2 sentence English operator summary\n"
        "- summary_hi: 1-2 sentence Hindi (Devanagari) technician summary\n\n"
        f"TELEMETRY_CONTEXT_JSON:\n{json.dumps(context, separators=(',', ':'))}"
    )

    last_error = ""
    total_in = 0
    total_out = 0
    total_tok = 0

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=active_cfg.gemini_api_key)
    except Exception as exc:  # pragma: no cover - defensive import/client fallback
        output = rule_based_diagnosis(context)
        latency_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
        return DiagnosisResult(
            output=output,
            source="rule_fallback",
            model_used=active_cfg.gemini_model,
            input_tokens=0,
            output_tokens=0,
            total_tokens=0,
            latency_ms=latency_ms,
            attempts=1,
            fallback_reason=f"client_init_error: {exc}",
        )

    for attempt in range(1, 3):
        try:
            response = client.models.generate_content(
                model=active_cfg.gemini_model,
                contents=prompt if attempt == 1 else f"{prompt}\nPrevious error: {last_error}. Return valid JSON only.",
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=DiagnosisOutput,
                    temperature=0.2,
                ),
            )
            in_t, out_t, tot_t = _extract_usage(response)
            total_in += in_t
            total_out += out_t
            total_tok += tot_t

            raw_text = (getattr(response, "text", None) or "").strip()
            parsed = DiagnosisOutput.model_validate_json(raw_text)
            latency_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
            return DiagnosisResult(
                output=parsed,
                source="gemini",
                model_used=active_cfg.gemini_model,
                input_tokens=total_in,
                output_tokens=total_out,
                total_tokens=total_tok,
                latency_ms=latency_ms,
                attempts=attempt,
            )
        except (ValidationError, Exception) as exc:
            last_error = str(exc)
            logger.warning("Gemini diagnosis attempt %d failed: %s", attempt, last_error)

    output = rule_based_diagnosis(context)
    latency_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
    return DiagnosisResult(
        output=output,
        source="rule_fallback",
        model_used=active_cfg.gemini_model,
        input_tokens=total_in,
        output_tokens=total_out,
        total_tokens=total_tok,
        latency_ms=latency_ms,
        attempts=2,
        fallback_reason=last_error or "gemini_failed_after_retry",
    )
