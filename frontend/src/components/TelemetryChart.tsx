import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Sun, Thermometer } from 'lucide-react';
import { SiteData } from '../types';

interface Props {
  site: SiteData | undefined;
  isDark: boolean;
}

function formatSimTime(iso: string): string {
  try {
    const match = iso.match(/T(\d{2}:\d{2})/);
    return match ? match[1] : iso.slice(11, 16);
  } catch {
    return iso;
  }
}

export function TelemetryChart({ site, isDark }: Props) {
  if (!site || site.history.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/90 p-6 h-80 flex items-center justify-center text-sm text-slate-500 dark:text-slate-400">
        Waiting for live telemetry stream...
      </div>
    );
  }

  const chartData = site.history.map((r) => ({
    time: formatSimTime(r.sim_time),
    expected: r.expected_kw,
    actual: r.actual_kw,
    deficit: Math.max(0, r.residual_kw),
    irradiance: r.irradiance_wm2,
    temp: r.module_temp_c,
    iforest: r.iforest_score ?? 0,
  }));

  const latest = site.latest;
  const isFaulted = site.status === 'fault';
  const strokeActual = isFaulted ? '#f43f5e' : '#10b981';
  const fillActual = isFaulted ? 'url(#actualFaultGrad)' : 'url(#actualOkGrad)';
  const gridStroke = isDark ? '#1e293b' : '#e2e8f0';
  const axisTick = isDark ? '#94a3b8' : '#475569';

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/90 p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h2 className="text-base font-semibold text-slate-900 dark:text-white">
              Actual vs Expected Output — {site.name}
            </h2>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                site.status === 'fault'
                  ? 'bg-rose-500/15 text-rose-600 dark:text-rose-400 border border-rose-500/30'
                  : site.status === 'recovering'
                  ? 'bg-amber-500/15 text-amber-600 dark:text-amber-400 border border-amber-500/30'
                  : 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 border border-emerald-500/30'
              }`}
            >
              {site.status === 'fault' ? 'Fault Active' : site.status === 'recovering' ? 'Recovering' : 'Nominal'}
            </span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            {site.location} · Rated {site.capacity_kw} kW · Tariff ₹{site.tariff_inr}/kWh · 1-min telemetry @ 60×
          </p>
        </div>

        {latest && (
          <div className="flex flex-wrap items-center gap-3 text-xs tabular-nums">
            <div className="flex items-center gap-1.5 rounded-lg bg-slate-100 dark:bg-slate-800/80 px-2.5 py-1.5 text-slate-700 dark:text-slate-300">
              <Sun className="h-3.5 w-3.5 text-amber-500" />
              <span>{latest.irradiance_wm2.toFixed(0)} W/m²</span>
            </div>
            <div className="flex items-center gap-1.5 rounded-lg bg-slate-100 dark:bg-slate-800/80 px-2.5 py-1.5 text-slate-700 dark:text-slate-300">
              <Thermometer className="h-3.5 w-3.5 text-orange-500" />
              <span>{latest.module_temp_c.toFixed(1)}°C mod</span>
            </div>
            <div className="rounded-lg bg-slate-100 dark:bg-slate-800/80 px-2.5 py-1.5 font-mono text-slate-700 dark:text-slate-200">
              PR {(latest.performance_ratio * 100).toFixed(1)}%
            </div>
          </div>
        )}
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="actualOkGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#10b981" stopOpacity={0.32} />
                <stop offset="95%" stopColor="#10b981" stopOpacity={0.02} />
              </linearGradient>
              <linearGradient id="actualFaultGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#f43f5e" stopOpacity={0.35} />
                <stop offset="95%" stopColor="#f43f5e" stopOpacity={0.03} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} vertical={false} />
            <XAxis
              dataKey="time"
              stroke={axisTick}
              tick={{ fontSize: 11, fill: axisTick }}
              minTickGap={24}
            />
            <YAxis
              stroke={axisTick}
              tick={{ fontSize: 11, fill: axisTick }}
              tickFormatter={(v) => `${v} kW`}
              width={58}
            />
            <Tooltip
              contentStyle={{
                backgroundColor: isDark ? '#0f172a' : '#ffffff',
                borderColor: isDark ? '#334155' : '#cbd5e1',
                borderRadius: '0.75rem',
                fontSize: '12px',
                color: isDark ? '#f8fafc' : '#0f172a',
              }}
              formatter={(value: number, name: string) => {
                if (name === 'expected') return [`${value.toFixed(1)} kW`, 'Expected'];
                if (name === 'actual') return [`${value.toFixed(1)} kW`, 'Actual'];
                return [value, name];
              }}
            />
            <Line
              type="monotone"
              dataKey="expected"
              name="expected"
              stroke={isDark ? '#38bdf8' : '#0284c7'}
              strokeWidth={2}
              strokeDasharray="5 4"
              dot={false}
              isAnimationActive={false}
            />
            <Area
              type="monotone"
              dataKey="actual"
              name="actual"
              stroke={strokeActual}
              strokeWidth={2.5}
              fill={fillActual}
              dot={false}
              isAnimationActive={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500 dark:text-slate-400">
        <div className="flex items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 border-t-2 border-dashed border-sky-500 inline-block" />
            Expected Clear-Sky Curve (kW)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span
              className={`h-2.5 w-2.5 rounded-full inline-block ${
                isFaulted ? 'bg-rose-500' : 'bg-emerald-500'
              }`}
            />
            Actual Output (kW)
          </span>
        </div>
        {latest?.alarms && latest.alarms.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {latest.alarms.map((alarm) => (
              <span
                key={alarm}
                className="rounded bg-rose-500/15 px-2 py-0.5 font-mono text-[11px] font-medium text-rose-600 dark:text-rose-300 border border-rose-500/30"
              >
                {alarm}
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
