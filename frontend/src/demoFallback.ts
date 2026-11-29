import {
  AlertItem,
  DashboardSnapshot,
  FaultType,
  PipelineEvent,
  SiteData,
  SiteId,
  TelemetryReading,
  Ticket,
} from './types';

interface SimSiteMeta {
  id: SiteId;
  name: string;
  site_type: string;
  location: string;
  capacity_kw: number;
  tariff_inr: number;
  technician_name: string;
  technician_phone: string;
  phase_offset_min: number;
}

const DEMO_SITES: SimSiteMeta[] = [
  {
    id: 'rooftop_solar',
    name: 'Demo Rooftop Solar (Site A)',
    site_type: 'rooftop_solar',
    location: 'Sim Zone A',
    capacity_kw: 120,
    tariff_inr: 7.8,
    technician_name: 'Tech-01 (Demo)',
    technician_phone: '+91-00000-00101',
    phase_offset_min: 0,
  },
  {
    id: 'solar_plant',
    name: 'Demo Utility Solar Plant (Site B)',
    site_type: 'solar_plant',
    location: 'Sim Zone B',
    capacity_kw: 1000,
    tariff_inr: 4.25,
    technician_name: 'Tech-02 (Demo)',
    technician_phone: '+91-00000-00102',
    phase_offset_min: 8,
  },
  {
    id: 'ev_hub',
    name: 'Demo Fast EV Hub (Site C)',
    site_type: 'ev_hub',
    location: 'Sim Zone C',
    capacity_kw: 300,
    tariff_inr: 14.5,
    technician_name: 'Tech-03 (Demo)',
    technician_phone: '+91-00000-00103',
    phase_offset_min: 15,
  },
  {
    id: 'microgrid',
    name: 'Demo Solar+BESS Microgrid (Site D)',
    site_type: 'microgrid',
    location: 'Sim Zone D',
    capacity_kw: 250,
    tariff_inr: 9.2,
    technician_name: 'Tech-04 (Demo)',
    technician_phone: '+91-00000-00104',
    phase_offset_min: 22,
  },
];

const FAULT_PROFILES: Record<
  FaultType,
  { minMult: number; maxMult: number; alarms: string[]; tempDelta: number }
> = {
  inverter_trip: {
    minMult: 0.0,
    maxMult: 0.05,
    alarms: ['INV_DC_OVER_VOLTAGE', 'INV_TRIP_GRID_LOSS'],
    tempDelta: -3.0,
  },
  string_fault: {
    minMult: 0.54,
    maxMult: 0.66,
    alarms: ['STRING_CURRENT_IMBALANCE', 'MPPT_2_LOW_CURRENT'],
    tempDelta: 1.5,
  },
  soiling: {
    minMult: 0.71,
    maxMult: 0.79,
    alarms: ['PR_BELOW_BASELINE_WARN'],
    tempDelta: 2.0,
  },
  charger_offline: {
    minMult: 0.32,
    maxMult: 0.5,
    alarms: ['OCPP_HEARTBEAT_TIMEOUT', 'DISPENSER_OFFLINE'],
    tempDelta: -1.0,
  },
  battery_degradation: {
    minMult: 0.6,
    maxMult: 0.72,
    alarms: ['BESS_CELL_TEMP_HIGH', 'BESS_IR_DEGRADATION'],
    tempDelta: 9.5,
  },
};

const EMISSION_FACTOR = 0.71;

function clearSkyIrradiance(hourFloat: number, phaseOffsetMin: number): number {
  const shifted = hourFloat + phaseOffsetMin / 60;
  if (shifted <= 6 || shifted >= 18.5) return 0;
  const angle = (Math.PI * (shifted - 6)) / 12.5;
  return Math.max(80, Math.round(960 * Math.pow(Math.sin(angle), 1.18) * 100) / 100);
}

function ambientTemp(hourFloat: number, siteType: string): number {
  const shift = siteType === 'microgrid' ? 2 : 0;
  const clamped = Math.max(0, Math.min(1, (hourFloat - 6) / 14));
  return Math.round((24.5 + shift + 9 * Math.sin(Math.PI * clamped)) * 100) / 100;
}

function buildRuleDiagnosis(fault: FaultType, deficitPct: number, tempExcess: number) {
  if (fault === 'inverter_trip') {
    return {
      cause: 'Inverter DC-link over-voltage / grid-sync trip causing complete generation loss',
      confidence: 0.94,
      priority: 'P1' as const,
      fix_steps: [
        'Inspect inverter fault register and verify DC bus voltage & AC grid phase synchronization.',
        'Check DC isolator, surge protection device (SPD), and AC breaker status before reset.',
        'Execute controlled inverter soft-restart and verify ramp-up to expected kW curve.',
      ],
      summary_en: `Critical inverter trip detected (${deficitPct.toFixed(1)}% output loss). Immediate breaker, DC bus, and grid-sync inspection required.`,
      summary_hi: `इन्वर्टर ट्रिप की गंभीर खराबी मिली है (${deficitPct.toFixed(1)}% उत्पादन नुकसान)। तुरंत डीसी बस वोल्टेज, ब्रेकर और ग्रिड सिंक की जांच कर इन्वर्टर रीसेट करें।`,
    };
  }
  if (fault === 'charger_offline') {
    return {
      cause: 'EV fast-charger dispenser bank offline due to OCPP communication/power module fault',
      confidence: 0.92,
      priority: deficitPct >= 55 ? ('P1' as const) : ('P2' as const),
      fix_steps: [
        'Verify OCPP backend heartbeat, 4G/Ethernet gateway connectivity, and charger HMI status.',
        'Cycle AC input MCB for affected DC fast-charger dispensers and clear contactor interlock.',
        'Run test charging handshake and confirm dispenser capacity restores to baseline.',
      ],
      summary_en: `EV charging hub capacity dropped by ${deficitPct.toFixed(1)}% with OCPP dispenser timeout. Restart offline dispensers and verify network gateway.`,
      summary_hi: `ईवी चार्जिंग हब की क्षमता में ${deficitPct.toFixed(1)}% की गिरावट और OCPP कनेक्शन त्रुटि मिली है। ऑफलाइन डिस्पेंसर और नेटवर्क गेटवे को रीस्टार्ट कर जांचें।`,
    };
  }
  if (fault === 'battery_degradation') {
    return {
      cause: 'BESS battery rack thermal derating and elevated cell internal resistance reducing dispatch',
      confidence: 0.91,
      priority: 'P2' as const,
      fix_steps: [
        'Inspect BESS HVAC / liquid cooling loop, airflow filters, and rack cell temperature spread.',
        'Verify BMS state-of-health (SOH), cell voltage balance, and DC contactor thermal sensors.',
        'Apply temporary charge/discharge C-rate limit until pack temperature normalizes.',
      ],
      summary_en: `Battery thermal derating detected (+${Math.max(0, tempExcess).toFixed(1)}°C above baseline, ${deficitPct.toFixed(1)}% deficit). Inspect BESS cooling and BMS cell delta.`,
      summary_hi: `बैटरी पैक में अधिक तापमान और क्षमता क्षरण (${deficitPct.toFixed(1)}% कमी) पाया गया है। BESS कूलिंग सिस्टम और BMS सेल बैलेंस की तुरंत जांच करें।`,
    };
  }
  if (fault === 'string_fault') {
    return {
      cause: 'PV string current imbalance or open string fuse on MPPT combiner channel',
      confidence: 0.9,
      priority: 'P2' as const,
      fix_steps: [
        'Check DC combiner box string fuses and measure open-circuit voltage (Voc) per string.',
        'Inspect MC4 connectors and homerun DC cabling for thermal hotspots or loose terminations.',
        'Replace blown string fuse / reseat connector and confirm MPPT current balance.',
      ],
      summary_en: `PV string fault detected causing ${deficitPct.toFixed(1)}% generation shortfall. Inspect combiner fuses, MC4 joints, and MPPT current.`,
      summary_hi: `सोलर स्ट्रिंग में करंट असंतुलन के कारण ${deficitPct.toFixed(1)}% बिजली उत्पादन कम हुआ है। कंबाइनर बॉक्स फ्यूज, MC4 कनेक्टर और MPPT चैनल की जांच करें।`,
    };
  }
  return {
    cause: 'PV module soiling / dust accumulation reducing effective irradiance and performance ratio',
    confidence: 0.88,
    priority: deficitPct < 28 ? ('P3' as const) : ('P2' as const),
    fix_steps: [
      'Dispatch cleaning crew for dry/wet PV array washing and inspect bird-droppings or shading.',
      'Compare reference pyranometer irradiance against clean control string output.',
      'Verify Performance Ratio returns above 84% after module cleaning cycle.',
    ],
    summary_en: `Sustained ${deficitPct.toFixed(1)}% performance ratio drop consistent with module soiling. Schedule surface cleaning and re-verify output.`,
    summary_hi: `सोलर पैनलों पर धूल जमने (सोइलिंग) से उत्पादन में ${deficitPct.toFixed(1)}% की लगातार कमी है। पैनलों की सफाई कराएं और आउटपुट की दोबारा जांच करें।`,
  };
}

export class ClientDemoEngine {
  private simMinutes = 9 * 60 + 30;
  private tickCount = 0;
  private ticketSeq = 1000;
  private totalGenKwh = 0;
  private totalExpKwh = 0;

  private activeFaults: Record<SiteId, FaultType | null> = {
    rooftop_solar: null,
    solar_plant: null,
    ev_hub: null,
    microgrid: null,
  };
  private recoveryRamp: Record<SiteId, number> = {
    rooftop_solar: 0,
    solar_plant: 0,
    ev_hub: 0,
    microgrid: 0,
  };
  private siteStatus: Record<SiteId, 'healthy' | 'fault' | 'recovering'> = {
    rooftop_solar: 'healthy',
    solar_plant: 'healthy',
    ev_hub: 'healthy',
    microgrid: 'healthy',
  };
  private history: Record<SiteId, TelemetryReading[]> = {
    rooftop_solar: [],
    solar_plant: [],
    ev_hub: [],
    microgrid: [],
  };
  private faultStreak: Record<SiteId, TelemetryReading[]> = {
    rooftop_solar: [],
    solar_plant: [],
    ev_hub: [],
    microgrid: [],
  };
  private healthyStreak: Record<SiteId, number> = {
    rooftop_solar: 0,
    solar_plant: 0,
    ev_hub: 0,
    microgrid: 0,
  };
  private inAnomaly: Record<SiteId, boolean> = {
    rooftop_solar: false,
    solar_plant: false,
    ev_hub: false,
    microgrid: false,
  };
  private faultOnsetMs: Record<string, number> = {};
  private openTicketBySite: Partial<Record<SiteId, string>> = {};
  private tickets: Ticket[] = [];
  private alerts: AlertItem[] = [];
  private events: PipelineEvent[] = [];

  constructor() {
    for (let i = 0; i < 20; i++) {
      this.step();
    }
  }

  private simIso(): string {
    const h = Math.floor(this.simMinutes / 60) % 24;
    const m = this.simMinutes % 60;
    return `2026-11-29T${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:00+05:30`;
  }

  private pushEvent(ev: PipelineEvent) {
    this.events.unshift(ev);
    if (this.events.length > 60) this.events.length = 60;
  }

  injectFault(siteId: SiteId, faultType: FaultType) {
    this.activeFaults[siteId] = faultType;
    this.recoveryRamp[siteId] = 0;
    this.faultOnsetMs[siteId] = Date.now();
    this.pushEvent({
      site_id: siteId,
      ticket_id: null,
      step: 'fault_injected',
      message: `Demo fault '${faultType}' injected on ${siteId}`,
      sim_time: this.simIso(),
      wall_time: new Date().toISOString(),
      latency_ms: 0.4,
      input_tokens: 0,
      output_tokens: 0,
      total_tokens: 0,
      meta: { fault_type: faultType },
    });
  }

  triggerRecovery(siteId: SiteId) {
    this.activeFaults[siteId] = null;
    this.recoveryRamp[siteId] = 2;
    if (this.siteStatus[siteId] === 'fault') {
      this.siteStatus[siteId] = 'recovering';
    }
    this.pushEvent({
      site_id: siteId,
      ticket_id: this.openTicketBySite[siteId] ?? null,
      step: 'recovery_triggered',
      message: `Technician fix applied on ${siteId}; awaiting output verification`,
      sim_time: this.simIso(),
      wall_time: new Date().toISOString(),
      latency_ms: 0.3,
      input_tokens: 0,
      output_tokens: 0,
      total_tokens: 0,
      meta: {},
    });
  }

  step(): { dashboard: DashboardSnapshot; new_alerts: AlertItem[]; new_tickets: Ticket[] } {
    this.tickCount += 1;
    this.simMinutes += 1;
    if (this.simMinutes >= 16 * 60 + 30) {
      this.simMinutes = 8 * 60 + 30;
    }

    const hourFloat = this.simMinutes / 60;
    const simStr = this.simIso();
    const wallStr = new Date().toISOString();
    const newAlerts: AlertItem[] = [];
    const newTickets: Ticket[] = [];

    for (const site of DEMO_SITES) {
      const irr = Math.max(80, clearSkyIrradiance(hourFloat, site.phase_offset_min) + (Math.random() - 0.5) * 10);
      const tAmb = ambientTemp(hourFloat, site.site_type) + (Math.random() - 0.5) * 0.4;
      const nomModTemp = tAmb + 0.028 * irr;
      const pvThermal = Math.max(0.75, Math.min(1.04, 1 - 0.004 * Math.max(0, nomModTemp - 25)));

      let rawKw = 0;
      if (site.site_type === 'rooftop_solar' || site.site_type === 'solar_plant') {
        const pr = site.site_type === 'rooftop_solar' ? 0.86 : 0.88;
        rawKw = site.capacity_kw * (irr / 1000) * pr * pvThermal;
      } else if (site.site_type === 'ev_hub') {
        const chargerThermal = Math.max(0.84, 1 - 0.005 * Math.max(0, tAmb - 31));
        rawKw = site.capacity_kw * (0.36 + 0.56 * (irr / 1000)) * chargerThermal;
      } else {
        const pvShare = 0.68 * site.capacity_kw * (irr / 1000) * 0.87 * pvThermal;
        const bessSupport = 0.24 * site.capacity_kw * (0.85 + 0.15 * (1 - Math.min(1, irr / 1000)));
        const bessThermal = Math.max(0.85, 1 - 0.004 * Math.max(0, tAmb - 30));
        rawKw = pvShare + bessSupport * bessThermal;
      }

      const expectedKw = Math.max(0, Math.round(rawKw * (1 + (Math.random() - 0.5) * 0.015) * 100) / 100);
      const fault = this.activeFaults[site.id];
      let actualKw = expectedKw;
      let moduleTemp = nomModTemp;
      let alarms: string[] = [];

      if (fault) {
        const sig = FAULT_PROFILES[fault];
        const mult = sig.minMult + Math.random() * (sig.maxMult - sig.minMult);
        actualKw = Math.max(0, Math.round(expectedKw * mult * 100) / 100);
        alarms = [...sig.alarms];
        moduleTemp = Math.round((nomModTemp + sig.tempDelta) * 100) / 100;
      } else if (this.recoveryRamp[site.id] > 0) {
        const mult = this.recoveryRamp[site.id] === 2 ? 0.94 : 0.98;
        this.recoveryRamp[site.id] -= 1;
        actualKw = Math.round(expectedKw * mult * 100) / 100;
      } else {
        actualKw = Math.round(expectedKw * (0.97 + Math.random() * 0.05) * 100) / 100;
      }

      const residualKw = Math.round((expectedKw - actualKw) * 100) / 100;
      const residualPct = Math.round((residualKw / Math.max(expectedKw, 1)) * 10000) / 10000;
      const pr = Math.round((actualKw / Math.max(expectedKw, 1)) * 10000) / 10000;

      this.totalGenKwh += actualKw / 60;
      this.totalExpKwh += expectedKw / 60;

      const reading: TelemetryReading = {
        site_id: site.id,
        sim_time: simStr,
        wall_time: wallStr,
        irradiance_wm2: Math.round(irr * 10) / 10,
        ambient_temp_c: Math.round(tAmb * 10) / 10,
        module_temp_c: Math.round(moduleTemp * 10) / 10,
        expected_kw: expectedKw,
        actual_kw: actualKw,
        residual_kw: residualKw,
        residual_pct: residualPct,
        performance_ratio: pr,
        alarms,
        injected_fault: fault,
        iforest_score: residualPct >= 0.15 ? -0.18 : 0.14,
      };
      this.history[site.id].push(reading);
      if (this.history[site.id].length > 60) this.history[site.id].shift();

      const openTid = this.openTicketBySite[site.id];
      if (openTid && !(!this.inAnomaly[site.id] && residualPct >= 0.15)) {
        const ticket = this.tickets.find((t) => t.id === openTid);
        if (ticket && ticket.status === 'open') {
          const tickLossKwh = Math.max(0, expectedKw - actualKw) / 60;
          ticket.loss_kwh = Math.round((ticket.loss_kwh + tickLossKwh) * 10000) / 10000;
          ticket.loss_inr = Math.round(ticket.loss_kwh * site.tariff_inr * 100) / 100;
          ticket.co2_kg = Math.round(ticket.loss_kwh * EMISSION_FACTOR * 10000) / 10000;
        }
      }

      const isCandidate = residualPct >= 0.15 && residualKw >= 2;
      if (isCandidate) {
        this.healthyStreak[site.id] = 0;
        if (!this.faultOnsetMs[site.id]) this.faultOnsetMs[site.id] = Date.now();
        this.faultStreak[site.id].push(reading);
        if (!this.inAnomaly[site.id] && this.faultStreak[site.id].length >= 3) {
          this.inAnomaly[site.id] = true;
          this.siteStatus[site.id] = 'fault';
          const streak = this.faultStreak[site.id];
          const avgDeficitPct = (streak.reduce((acc, x) => acc + x.residual_pct, 0) / streak.length) * 100;
          const diag = buildRuleDiagnosis(fault ?? 'soiling', avgDeficitPct, moduleTemp - nomModTemp);
          const streakKwh = streak.reduce((acc, x) => acc + Math.max(0, x.residual_kw) / 60, 0);
          const lossKwh = Math.round(streakKwh * 10000) / 10000;
          const lossInr = Math.round(lossKwh * site.tariff_inr * 100) / 100;
          const co2Kg = Math.round(lossKwh * EMISSION_FACTOR * 10000) / 10000;

          this.ticketSeq += 1;
          const ticketId = `UW-${this.ticketSeq}`;
          const latencySec = Math.max(0.05, Math.round(((Date.now() - this.faultOnsetMs[site.id]) / 1000) * 100) / 100);
          const ticket: Ticket = {
            id: ticketId,
            site_id: site.id,
            site_name: site.name,
            fault_type: fault ?? 'detected_anomaly',
            priority: diag.priority,
            status: 'open',
            cause: diag.cause,
            confidence: diag.confidence,
            fix_steps: diag.fix_steps,
            summary_en: diag.summary_en,
            summary_hi: diag.summary_hi,
            diagnosis_source: 'rule_fallback',
            model_used: null,
            fault_start_sim_time: streak[0].sim_time,
            detected_at: wallStr,
            ticket_created_at: wallStr,
            verified_at: null,
            fault_to_ticket_sec: latencySec,
            loss_kwh: lossKwh,
            loss_inr: lossInr,
            co2_kg: co2Kg,
            emission_factor: EMISSION_FACTOR,
            input_tokens: 0,
            output_tokens: 0,
            total_tokens: 0,
            ai_latency_ms: 0.4,
          };
          this.tickets.unshift(ticket);
          this.openTicketBySite[site.id] = ticketId;
          newTickets.push(ticket);

          const alertMsg = `[UrjaWatch ${diag.priority}] ${ticketId} @ ${site.name}: ${diag.cause}. Est loss ₹${lossInr.toFixed(0)}. Action 1: ${diag.fix_steps[0]}`;
          for (const channel of ['WhatsApp', 'SMS']) {
            const alertItem: AlertItem = {
              ticket_id: ticketId,
              site_id: site.id,
              site_name: site.name,
              channel,
              recipient_name: site.technician_name,
              recipient_phone: site.technician_phone,
              alert_type: 'fault_open',
              message: alertMsg,
              created_at: wallStr,
            };
            this.alerts.unshift(alertItem);
            newAlerts.push(alertItem);
          }

          this.pushEvent({
            site_id: site.id,
            ticket_id: ticketId,
            step: 'ticket_created',
            message: `Ticket ${ticketId} opened (${diag.priority}) in ${latencySec.toFixed(2)}s`,
            sim_time: simStr,
            wall_time: wallStr,
            latency_ms: latencySec * 1000,
            input_tokens: 0,
            output_tokens: 0,
            total_tokens: 0,
            meta: {},
          });
        }
      } else {
        this.faultStreak[site.id] = [];
        if (this.inAnomaly[site.id] && residualPct <= 0.08) {
          this.healthyStreak[site.id] += 1;
          if (this.healthyStreak[site.id] >= 3) {
            this.inAnomaly[site.id] = false;
            this.healthyStreak[site.id] = 0;
            this.siteStatus[site.id] = 'healthy';
            delete this.faultOnsetMs[site.id];
            const tid = this.openTicketBySite[site.id];
            if (tid) {
              delete this.openTicketBySite[site.id];
              const ticket = this.tickets.find((t) => t.id === tid);
              if (ticket) {
                ticket.status = 'verified_resolved';
                ticket.verified_at = wallStr;
                const verifyAlert: AlertItem = {
                  ticket_id: tid,
                  site_id: site.id,
                  site_name: site.name,
                  channel: 'WhatsApp',
                  recipient_name: site.technician_name,
                  recipient_phone: site.technician_phone,
                  alert_type: 'fix_verified',
                  message: `[UrjaWatch RESOLVED] ${tid} @ ${site.name}: Output recovered to ${actualKw.toFixed(1)} kW / ${expectedKw.toFixed(1)} kW expected. Fix verified.`,
                  created_at: wallStr,
                };
                this.alerts.unshift(verifyAlert);
                newAlerts.push(verifyAlert);
                this.pushEvent({
                  site_id: site.id,
                  ticket_id: tid,
                  step: 'fix_verified',
                  message: `Fix verified on ${site.name}; ticket ${tid} closed`,
                  sim_time: simStr,
                  wall_time: wallStr,
                  latency_ms: 0.5,
                  input_tokens: 0,
                  output_tokens: 0,
                  total_tokens: 0,
                  meta: {},
                });
              }
            }
          }
        }
      }
    }

    if (this.tickCount % 15 === 1) {
      this.pushEvent({
        site_id: 'fleet',
        ticket_id: null,
        step: 'telemetry_tick',
        message: `Sim tick #${this.tickCount} processed 4 sites`,
        sim_time: simStr,
        wall_time: wallStr,
        latency_ms: 1.2,
        input_tokens: 0,
        output_tokens: 0,
        total_tokens: 0,
        meta: {},
      });
    }

    return {
      dashboard: this.snapshot(),
      new_alerts: newAlerts,
      new_tickets: newTickets,
    };
  }

  snapshot(): DashboardSnapshot {
    const sites: SiteData[] = DEMO_SITES.map((s) => {
      const hist = this.history[s.id];
      return {
        id: s.id,
        name: s.name,
        site_type: s.site_type,
        location: s.location,
        capacity_kw: s.capacity_kw,
        tariff_inr: s.tariff_inr,
        technician_name: s.technician_name,
        technician_phone: s.technician_phone,
        status: this.siteStatus[s.id],
        active_fault_type: this.activeFaults[s.id],
        latest: hist[hist.length - 1] ?? null,
        history: [...hist],
      };
    });

    const openTickets = this.tickets.filter((t) => t.status === 'open');
    const energyLost = Math.round(this.tickets.reduce((a, t) => a + t.loss_kwh, 0) * 100) / 100;
    const revLost = Math.round(this.tickets.reduce((a, t) => a + t.loss_inr, 0) * 100) / 100;
    const co2Avoided = Math.round(this.totalGenKwh * EMISSION_FACTOR * 100) / 100;
    const healthyCount = sites.filter((s) => s.status === 'healthy').length;
    const genRatio = this.totalExpKwh > 0 ? Math.min(100, (this.totalGenKwh / this.totalExpKwh) * 100) : 100;
    const uptime = Math.round((0.4 * (healthyCount / sites.length) * 100 + 0.6 * genRatio) * 10) / 10;
    const lats = this.tickets.map((t) => t.fault_to_ticket_sec);
    const avgLat = lats.length > 0 ? Math.round((lats.reduce((a, b) => a + b, 0) / lats.length) * 100) / 100 : 0;

    return {
      sim_time: this.simIso(),
      tick_count: this.tickCount,
      config: {
        emission_factor: EMISSION_FACTOR,
        emission_factor_configurable: true,
        sim_speed_multiplier: 60,
        gemini_enabled: false,
        gemini_model: 'rule_fallback',
        detection_threshold_pct: 0.15,
        detection_consecutive_ticks: 3,
      },
      kpis: {
        energy_lost_today_kwh: energyLost,
        revenue_lost_today_inr: revLost,
        co2_avoided_kg: co2Avoided,
        open_faults_count: openTickets.length,
        p1_open_count: openTickets.filter((t) => t.priority === 'P1').length,
        fleet_uptime_pct: uptime,
        latest_fault_to_ticket_sec: lats[0] ?? 0,
        avg_fault_to_ticket_sec: avgLat,
        total_tokens_used: 0,
        total_input_tokens: 0,
        total_output_tokens: 0,
      },
      sites,
      tickets: [...this.tickets],
      alerts: this.alerts.slice(0, 30),
      events: [...this.events],
    };
  }
}
