import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  BatteryCharging,
  Clock,
  Cpu,
  MessageSquare,
  Moon,
  Play,
  RefreshCw,
  RotateCcw,
  Sun,
  Wifi,
  WifiOff,
  Zap,
} from 'lucide-react';
import { AlertToasts } from './components/AlertToasts';
import { EventTimeline } from './components/EventTimeline';
import { FaultDiagnosisCard } from './components/FaultDiagnosisCard';
import { KpiRow } from './components/KpiRow';
import { TelemetryChart } from './components/TelemetryChart';
import { TicketsTable } from './components/TicketsTable';
import { ClientDemoEngine } from './demoFallback';
import { AlertItem, DashboardSnapshot, FaultType, SiteId, Ticket } from './types';

const API_BASE = ((import.meta as unknown as { env?: Record<string, string> }).env?.VITE_API_BASE || '').replace(/\/$/, '');

const FAULT_OPTIONS: { value: FaultType; label: string; hint: string }[] = [
  { value: 'inverter_trip', label: 'Inverter Trip', hint: '95-100% output loss, DC/grid trip' },
  { value: 'string_fault', label: 'String Fault', hint: '35-45% drop, MPPT current imbalance' },
  { value: 'soiling', label: 'Panel Soiling', hint: '21-29% gradual PR degradation' },
  { value: 'charger_offline', label: 'Charger Offline', hint: '50-68% capacity drop, OCPP timeout' },
  { value: 'battery_degradation', label: 'Battery Degradation', hint: '28-40% BESS derate + thermal rise' },
];

const SITE_ICONS: Record<string, typeof Sun> = {
  rooftop_solar: Sun,
  solar_plant: Zap,
  ev_hub: BatteryCharging,
  microgrid: Cpu,
};

function formatSimClock(iso: string): string {
  const match = iso.match(/T(\d{2}:\d{2})/);
  return match ? `${match[1]} IST` : iso;
}

export default function App() {
  const [dashboard, setDashboard] = useState<DashboardSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [wsState, setWsState] = useState<'connecting' | 'connected' | 'reconnecting' | 'demo'>('connecting');
  const [backendMode, setBackendMode] = useState<'unknown' | 'live' | 'demo'>('unknown');
  const demoEngineRef = useRef<ClientDemoEngine | null>(null);
  const [isDark, setIsDark] = useState(true);

  const [selectedSiteId, setSelectedSiteId] = useState<SiteId>('rooftop_solar');
  const [selectedTicketId, setSelectedTicketId] = useState<string | null>(null);

  const [injectSite, setInjectSite] = useState<SiteId>('rooftop_solar');
  const [injectFaultType, setInjectFaultType] = useState<FaultType>('inverter_trip');
  const [injecting, setInjecting] = useState(false);
  const [recoveringSite, setRecoveringSite] = useState<string | null>(null);
  const [actionBanner, setActionBanner] = useState<string | null>(null);

  const [toasts, setToasts] = useState<(AlertItem & { toastKey: string })[]>([]);
  const seenAlertKeysRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    const root = document.documentElement;
    if (isDark) root.classList.add('dark');
    else root.classList.remove('dark');
  }, [isDark]);

  const pushToasts = useCallback((alerts: AlertItem[]) => {
    if (!alerts || alerts.length === 0) return;
    const fresh: (AlertItem & { toastKey: string })[] = [];
    for (const a of alerts) {
      const dedupeKey = `${a.ticket_id}-${a.channel}-${a.alert_type}-${a.created_at}`;
      if (!seenAlertKeysRef.current.has(dedupeKey)) {
        seenAlertKeysRef.current.add(dedupeKey);
        fresh.push({ ...a, toastKey: dedupeKey });
      }
    }
    if (fresh.length === 0) return;
    setToasts((prev) => [...fresh, ...prev].slice(0, 5));
    for (const item of fresh) {
      window.setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.toastKey !== item.toastKey));
      }, 9000);
    }
  }, []);

  const fetchSnapshot = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/dashboard`);
      const ctype = res.headers.get('content-type') || '';
      if (!res.ok || !ctype.includes('application/json')) {
        throw new Error(`No JSON API (${res.status})`);
      }
      const data: DashboardSnapshot = await res.json();
      setDashboard(data);
      setBackendMode('live');
      setError(null);
    } catch (err) {
      const isHostedStatic =
        window.location.hostname.endsWith('.web.app') ||
        window.location.hostname.endsWith('.firebaseapp.com') ||
        !API_BASE;
      if (isHostedStatic && (window.location.hostname.endsWith('.web.app') || window.location.hostname.endsWith('.firebaseapp.com'))) {
        if (!demoEngineRef.current) {
          demoEngineRef.current = new ClientDemoEngine();
        }
        setDashboard(demoEngineRef.current.snapshot());
        setBackendMode('demo');
        setWsState('demo');
        setError(null);
      } else {
        setError(err instanceof Error ? err.message : 'Failed to connect to UrjaWatch backend');
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchSnapshot();
  }, [fetchSnapshot]);

  useEffect(() => {
    if (backendMode === 'demo') {
      if (!demoEngineRef.current) {
        demoEngineRef.current = new ClientDemoEngine();
      }
      setWsState('demo');
      const timer = window.setInterval(() => {
        if (!demoEngineRef.current) return;
        const out = demoEngineRef.current.step();
        setDashboard(out.dashboard);
        if (out.new_alerts.length > 0) pushToasts(out.new_alerts);
        if (out.new_tickets.length > 0) setSelectedTicketId(out.new_tickets[0].id);
      }, 1000);
      return () => window.clearInterval(timer);
    }
    if (backendMode !== 'live') return;

    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let disposed = false;

    const connect = () => {
      if (disposed) return;
      const wsUrl = API_BASE
        ? `${API_BASE.replace(/^http/, 'ws')}/ws`
        : `${window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${window.location.host}/ws`;
      setWsState('connecting');
      ws = new WebSocket(wsUrl);

      ws.onopen = () => {
        setWsState('connected');
        setError(null);
      };

      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.dashboard) {
            setDashboard(msg.dashboard as DashboardSnapshot);
            setLoading(false);
            setError(null);
          }
          if (Array.isArray(msg.new_alerts) && msg.new_alerts.length > 0) {
            pushToasts(msg.new_alerts as AlertItem[]);
          }
          if (Array.isArray(msg.new_tickets) && msg.new_tickets.length > 0) {
            const newest = msg.new_tickets[0] as Ticket;
            setSelectedTicketId(newest.id);
          }
        } catch {
          // ignore malformed keepalive messages
        }
      };

      ws.onclose = () => {
        if (disposed) return;
        setWsState('reconnecting');
        reconnectTimer = window.setTimeout(connect, 2000);
      };

      ws.onerror = () => {
        ws?.close();
      };
    };

    connect();
    return () => {
      disposed = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [backendMode, pushToasts]);

  const handleInjectFault = async () => {
    setInjecting(true);
    setActionBanner(null);
    try {
      if (backendMode === 'demo' && demoEngineRef.current) {
        demoEngineRef.current.injectFault(injectSite, injectFaultType);
        setDashboard(demoEngineRef.current.snapshot());
      } else {
        const res = await fetch(`${API_BASE}/inject`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ site: injectSite, type: injectFaultType }),
        });
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body.detail || `Failed (${res.status})`);
        }
      }
      setSelectedSiteId(injectSite);
      setActionBanner(
        `Injected "${injectFaultType}" on ${injectSite} — detector confirms after 3 consecutive ticks (~3s).`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Fault injection failed');
    } finally {
      setInjecting(false);
    }
  };

  const handleRecoverSite = async (siteId: string) => {
    setRecoveringSite(siteId);
    setActionBanner(null);
    try {
      if (backendMode === 'demo' && demoEngineRef.current) {
        demoEngineRef.current.triggerRecovery(siteId as SiteId);
        setDashboard(demoEngineRef.current.snapshot());
      } else {
        const res = await fetch(`${API_BASE}/recover`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ site: siteId }),
        });
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body.detail || `Recovery failed (${res.status})`);
        }
      }
      setActionBanner(
        `Technician fix applied on ${siteId} — verifying output recovery over 3 healthy ticks...`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Recovery request failed');
    } finally {
      setRecoveringSite(null);
    }
  };

  const activeSite = useMemo(
    () => dashboard?.sites.find((s) => s.id === selectedSiteId) ?? dashboard?.sites[0],
    [dashboard, selectedSiteId],
  );

  const activeTicket = useMemo(() => {
    if (!dashboard || dashboard.tickets.length === 0) return null;
    if (selectedTicketId) {
      const found = dashboard.tickets.find((t) => t.id === selectedTicketId);
      if (found) return found;
    }
    return dashboard.tickets.find((t) => t.status === 'open') ?? dashboard.tickets[0];
  }, [dashboard, selectedTicketId]);

  if (loading && !dashboard) {
    return (
      <div className="min-h-screen bg-slate-50 dark:bg-slate-950 flex items-center justify-center p-6">
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-8 text-center shadow-sm max-w-sm w-full">
          <RefreshCw className="h-7 w-7 text-emerald-500 animate-spin mx-auto" />
          <h1 className="mt-3 text-base font-semibold text-slate-900 dark:text-white">
            Starting UrjaWatch Control Room
          </h1>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            Connecting to live telemetry WebSocket &amp; SQLite store...
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100 transition-colors">
      {/* Top Navbar */}
      <header className="sticky top-0 z-30 border-b border-slate-200 dark:border-slate-800 bg-white/90 dark:bg-slate-950/90 backdrop-blur">
        <div className="max-w-[1440px] mx-auto px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-emerald-500 to-teal-600 flex items-center justify-center text-white shadow-sm">
              <Zap className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-bold tracking-tight text-slate-900 dark:text-white">
                  UrjaWatch
                </h1>
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-400">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 animate-pulse" />
                  60× Live
                </span>
              </div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Autonomous O&amp;M Agent · Solar, BESS &amp; EV Fleet
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 text-xs">
            {/* Latency Badge */}
            <div
              className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/30 bg-sky-500/10 px-2.5 py-1.5 font-mono text-sky-700 dark:text-sky-300 tabular-nums"
              title="Wall-clock latency from fault onset to auto-created ticket"
            >
              <Clock className="h-3.5 w-3.5" />
              <span>
                Fault→Ticket:{' '}
                <strong>
                  {dashboard ? `${dashboard.kpis.latest_fault_to_ticket_sec.toFixed(2)}s` : '0.00s'}
                </strong>
              </span>
              {dashboard && dashboard.kpis.avg_fault_to_ticket_sec > 0 && (
                <span className="text-[10px] opacity-80">
                  (avg {dashboard.kpis.avg_fault_to_ticket_sec.toFixed(2)}s)
                </span>
              )}
            </div>

            {dashboard && (
              <div className="hidden md:flex items-center gap-2 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-100 dark:bg-slate-900 px-2.5 py-1.5 font-mono text-[11px] text-slate-700 dark:text-slate-300 tabular-nums">
                <span>{formatSimClock(dashboard.sim_time)}</span>
                <span className="text-slate-400">·</span>
                <span>Tick #{dashboard.tick_count}</span>
              </div>
            )}

            <div
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 font-medium border ${
                wsState === 'connected'
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                  : wsState === 'demo'
                  ? 'border-indigo-500/30 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300'
                  : 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300'
              }`}
            >
              {wsState === 'connected' ? (
                <Wifi className="h-3.5 w-3.5" />
              ) : wsState === 'demo' ? (
                <Cpu className="h-3.5 w-3.5" />
              ) : (
                <WifiOff className="h-3.5 w-3.5" />
              )}
              <span>
                {wsState === 'connected'
                  ? 'WS Connected'
                  : wsState === 'demo'
                  ? 'Static Demo Mode'
                  : 'Reconnecting'}
              </span>
            </div>

            <button
              type="button"
              onClick={() => setIsDark((d) => !d)}
              aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
              className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-2 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition"
            >
              {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-[1440px] mx-auto px-4 sm:px-6 py-5 space-y-5">
        {error && (
          <div
            role="alert"
            className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-700 dark:text-rose-300 flex items-center justify-between gap-3"
          >
            <span className="flex items-center gap-2 font-medium">
              <AlertCircle className="h-4 w-4 shrink-0" />
              {error}
            </span>
            <button
              type="button"
              onClick={fetchSnapshot}
              className="rounded-md bg-rose-600 text-white px-2.5 py-1 font-semibold hover:bg-rose-500"
            >
              Retry
            </button>
          </div>
        )}

        {actionBanner && (
          <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/10 px-4 py-2.5 text-xs text-indigo-800 dark:text-indigo-200 flex items-center justify-between">
            <span>{actionBanner}</span>
            <button
              type="button"
              onClick={() => setActionBanner(null)}
              className="text-[11px] font-semibold underline ml-4"
            >
              Dismiss
            </button>
          </div>
        )}

        {dashboard && (
          <>
            <KpiRow data={dashboard} />

            {/* Main 12-col Grid */}
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
              {/* Left 8 cols: Site pills + Chart + Fault Diagnosis Card */}
              <div className="xl:col-span-8 space-y-5">
                {/* Site List with Status Pills */}
                <section aria-label="Fleet Sites" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                  {dashboard.sites.map((site) => {
                    const Icon = SITE_ICONS[site.site_type] || Sun;
                    const isSelected = activeSite?.id === site.id;
                    const pillTone =
                      site.status === 'fault'
                        ? 'bg-rose-500/15 text-rose-700 dark:text-rose-400 border-rose-500/30'
                        : site.status === 'recovering'
                        ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30'
                        : 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 border-emerald-500/30';

                    return (
                      <button
                        key={site.id}
                        type="button"
                        onClick={() => {
                          setSelectedSiteId(site.id);
                          setInjectSite(site.id);
                        }}
                        className={`text-left rounded-xl border p-3.5 transition shadow-sm ${
                          isSelected
                            ? 'border-emerald-500 ring-1 ring-emerald-500/40 bg-white dark:bg-slate-900'
                            : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/75 hover:border-slate-300 dark:hover:border-slate-700'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-900 dark:text-white truncate">
                            <Icon className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
                            <span className="truncate">{site.name}</span>
                          </span>
                        </div>
                        <div className="mt-2 flex items-center justify-between gap-2">
                          <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${pillTone}`}>
                            {site.status === 'fault'
                              ? site.active_fault_type || 'fault'
                              : site.status === 'recovering'
                              ? 'recovering'
                              : 'healthy'}
                          </span>
                          <span className="text-[11px] font-mono text-slate-600 dark:text-slate-300 tabular-nums">
                            {site.latest ? `${site.latest.actual_kw.toFixed(0)}/${site.latest.expected_kw.toFixed(0)} kW` : '—'}
                          </span>
                        </div>
                      </button>
                    );
                  })}
                </section>

                <TelemetryChart site={activeSite} isDark={isDark} />

                <FaultDiagnosisCard
                  ticket={activeTicket}
                  onRecover={handleRecoverSite}
                  recoveringSite={recoveringSite}
                />
              </div>

              {/* Right 4 cols: Inject Fault Demo Panel + Alerts + Live Timeline */}
              <div className="xl:col-span-4 space-y-5">
                {/* Inject Fault Demo Panel */}
                <section
                  aria-label="Inject Fault Demo Panel"
                  className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/90 p-5 shadow-sm"
                >
                  <div className="flex items-center justify-between">
                    <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
                      Inject Fault Demo Panel
                    </h2>
                    <span className="text-[10px] font-mono uppercase px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400">
                      POST /inject
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                    Trigger a real-time fault to watch detection, Gemini/fallback diagnosis, ticket creation, and WhatsApp/SMS alerts.
                  </p>

                  <div className="mt-4 space-y-3">
                    <div>
                      <label
                        htmlFor="inject-site-select"
                        className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
                      >
                        Target Site
                      </label>
                      <select
                        id="inject-site-select"
                        value={injectSite}
                        onChange={(e) => {
                          const val = e.target.value as SiteId;
                          setInjectSite(val);
                          setSelectedSiteId(val);
                        }}
                        className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                      >
                        {dashboard.sites.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name} ({s.capacity_kw} kW)
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <label
                        htmlFor="inject-fault-select"
                        className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
                      >
                        Fault Type
                      </label>
                      <select
                        id="inject-fault-select"
                        value={injectFaultType}
                        onChange={(e) => setInjectFaultType(e.target.value as FaultType)}
                        className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                      >
                        {FAULT_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label} — {opt.hint}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="grid grid-cols-2 gap-2 pt-1">
                      <button
                        type="button"
                        disabled={injecting}
                        onClick={handleInjectFault}
                        className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 disabled:opacity-60 px-3 py-2 text-xs font-semibold text-white shadow-sm transition"
                      >
                        <Play className="h-3.5 w-3.5" />
                        {injecting ? 'Injecting...' : 'Inject Fault'}
                      </button>
                      <button
                        type="button"
                        disabled={recoveringSite === injectSite}
                        onClick={() => handleRecoverSite(injectSite)}
                        className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-emerald-600/40 bg-emerald-500/10 hover:bg-emerald-500/20 disabled:opacity-60 px-3 py-2 text-xs font-semibold text-emerald-700 dark:text-emerald-300 transition"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        {recoveringSite === injectSite ? 'Recovering...' : 'Recover Site'}
                      </button>
                    </div>
                  </div>
                </section>

                {/* Recent Technician Alerts */}
                <section
                  aria-label="Technician Alerts"
                  className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/90 shadow-sm overflow-hidden"
                >
                  <div className="px-5 py-3 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
                    <h2 className="text-sm font-semibold text-slate-900 dark:text-white flex items-center gap-2">
                      <MessageSquare className="h-4 w-4 text-emerald-500" />
                      Mock WhatsApp / SMS Alerts
                    </h2>
                    <span className="text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                      {dashboard.alerts.length}
                    </span>
                  </div>
                  {dashboard.alerts.length === 0 ? (
                    <div className="p-5 text-center text-xs text-slate-500 dark:text-slate-400">
                      No alerts dispatched yet.
                    </div>
                  ) : (
                    <div className="divide-y divide-slate-200 dark:divide-slate-800 max-h-52 overflow-y-auto">
                      {dashboard.alerts.slice(0, 8).map((a, idx) => (
                        <div key={a.id ?? idx} className="px-4 py-2.5 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <span
                              className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                                a.channel === 'WhatsApp'
                                  ? 'bg-green-500/15 text-green-700 dark:text-green-400'
                                  : 'bg-sky-500/15 text-sky-700 dark:text-sky-400'
                              }`}
                            >
                              {a.channel}
                            </span>
                            <span className="font-mono text-[10px] text-slate-500 dark:text-slate-400">
                              {a.recipient_name} · {a.ticket_id}
                            </span>
                          </div>
                          <p className="mt-1 text-slate-700 dark:text-slate-300 leading-snug">
                            {a.message}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </section>

                <EventTimeline events={dashboard.events} />
              </div>
            </div>

            <TicketsTable
              tickets={dashboard.tickets}
              selectedTicketId={activeTicket?.id ?? null}
              onSelectTicket={(t) => {
                setSelectedTicketId(t.id);
                setSelectedSiteId(t.site_id);
              }}
            />
          </>
        )}
      </main>

      <AlertToasts
        toasts={toasts}
        onDismiss={(key) => setToasts((prev) => prev.filter((t) => t.toastKey !== key))}
      />
    </div>
  );
}
