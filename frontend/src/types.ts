export type SiteId = 'rooftop_solar' | 'solar_plant' | 'ev_hub' | 'microgrid';

export type FaultType =
  | 'inverter_trip'
  | 'string_fault'
  | 'soiling'
  | 'charger_offline'
  | 'battery_degradation';

export interface TelemetryReading {
  site_id: string;
  sim_time: string;
  wall_time: string;
  irradiance_wm2: number;
  ambient_temp_c: number;
  module_temp_c: number;
  expected_kw: number;
  actual_kw: number;
  residual_kw: number;
  residual_pct: number;
  performance_ratio: number;
  alarms: string[];
  injected_fault: string | null;
  iforest_score?: number;
}

export interface SiteData {
  id: SiteId;
  name: string;
  site_type: string;
  location: string;
  capacity_kw: number;
  tariff_inr: number;
  technician_name: string;
  technician_phone: string;
  status: 'healthy' | 'fault' | 'recovering';
  active_fault_type: string | null;
  latest: TelemetryReading | null;
  history: TelemetryReading[];
}

export interface Ticket {
  id: string;
  site_id: SiteId;
  site_name: string;
  fault_type: string;
  priority: 'P1' | 'P2' | 'P3';
  status: 'open' | 'verified_resolved';
  cause: string;
  confidence: number;
  fix_steps: string[];
  summary_en: string;
  summary_hi: string;
  diagnosis_source: 'gemini' | 'rule_fallback';
  model_used: string | null;
  fault_start_sim_time: string;
  detected_at: string | null;
  ticket_created_at: string | null;
  verified_at: string | null;
  fault_to_ticket_sec: number;
  loss_kwh: number;
  loss_inr: number;
  co2_kg: number;
  emission_factor: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  ai_latency_ms: number;
}

export interface AlertItem {
  id?: number;
  ticket_id: string;
  site_id: string;
  site_name?: string;
  channel: 'WhatsApp' | 'SMS' | string;
  recipient_name: string;
  recipient_phone: string;
  alert_type: 'fault_open' | 'fix_verified' | string;
  message: string;
  created_at: string;
}

export interface PipelineEvent {
  id?: number;
  site_id: string;
  ticket_id: string | null;
  step: string;
  message: string;
  sim_time: string;
  wall_time: string;
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  meta: Record<string, unknown>;
}

export interface DashboardSnapshot {
  sim_time: string;
  tick_count: number;
  config: {
    emission_factor: number;
    emission_factor_configurable: boolean;
    sim_speed_multiplier: number;
    gemini_enabled: boolean;
    gemini_model: string;
    detection_threshold_pct: number;
    detection_consecutive_ticks: number;
  };
  kpis: {
    energy_lost_today_kwh: number;
    revenue_lost_today_inr: number;
    co2_avoided_kg: number;
    open_faults_count: number;
    p1_open_count: number;
    fleet_uptime_pct: number;
    latest_fault_to_ticket_sec: number;
    avg_fault_to_ticket_sec: number;
    total_tokens_used: number;
    total_input_tokens: number;
    total_output_tokens: number;
  };
  sites: SiteData[];
  tickets: Ticket[];
  alerts: AlertItem[];
  events: PipelineEvent[];
}
