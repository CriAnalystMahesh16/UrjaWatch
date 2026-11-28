import { Activity, AlertTriangle, Leaf, ZapOff } from 'lucide-react';
import { DashboardSnapshot } from '../types';

interface Props {
  data: DashboardSnapshot;
}

export function KpiRow({ data }: Props) {
  const { kpis, config, sites, tickets } = data;
  const healthyCount = sites.filter((s) => s.status === 'healthy').length;

  const cards = [
    {
      label: 'Energy Lost Today',
      value: `${kpis.energy_lost_today_kwh.toFixed(2)} kWh`,
      sub: `₹${kpis.revenue_lost_today_inr.toLocaleString('en-IN', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })} revenue impact`,
      icon: ZapOff,
      tone:
        kpis.energy_lost_today_kwh > 0
          ? 'text-amber-600 dark:text-amber-400 bg-amber-500/10 border-amber-500/20'
          : 'text-slate-600 dark:text-slate-300 bg-slate-500/10 border-slate-500/20',
    },
    {
      label: 'CO₂ Avoided',
      value:
        kpis.co2_avoided_kg >= 1000
          ? `${(kpis.co2_avoided_kg / 1000).toFixed(2)} t`
          : `${kpis.co2_avoided_kg.toFixed(1)} kg`,
      sub: `Factor: ${config.emission_factor} kg/kWh (configurable)`,
      icon: Leaf,
      tone: 'text-emerald-600 dark:text-emerald-400 bg-emerald-500/10 border-emerald-500/20',
    },
    {
      label: 'Open Faults',
      value: String(kpis.open_faults_count),
      sub: `${kpis.p1_open_count} P1 critical · ${tickets.length} total tickets`,
      icon: AlertTriangle,
      tone:
        kpis.open_faults_count > 0
          ? 'text-rose-600 dark:text-rose-400 bg-rose-500/10 border-rose-500/20'
          : 'text-emerald-600 dark:text-emerald-400 bg-emerald-500/10 border-emerald-500/20',
    },
    {
      label: 'Fleet Uptime',
      value: `${kpis.fleet_uptime_pct.toFixed(1)}%`,
      sub: `${healthyCount}/${sites.length} sites nominal`,
      icon: Activity,
      tone: 'text-sky-600 dark:text-sky-400 bg-sky-500/10 border-sky-500/20',
    },
  ];

  return (
    <section aria-label="Key Performance Indicators" className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
      {cards.map((card) => {
        const Icon = card.icon;
        return (
          <div
            key={card.label}
            className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/90 p-4 shadow-sm transition-colors"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  {card.label}
                </p>
                <p className="mt-1.5 text-2xl font-bold tracking-tight tabular-nums text-slate-900 dark:text-white">
                  {card.value}
                </p>
              </div>
              <div className={`rounded-lg border p-2.5 ${card.tone}`}>
                <Icon className="h-5 w-5" aria-hidden="true" />
              </div>
            </div>
            <p className="mt-2.5 text-xs text-slate-600 dark:text-slate-400 tabular-nums">{card.sub}</p>
          </div>
        );
      })}
    </section>
  );
}
