import { PipelineEvent } from '../types';

interface Props {
  events: PipelineEvent[];
}

const STEP_BADGES: Record<string, string> = {
  fault_injected: 'bg-purple-500/15 text-purple-700 dark:text-purple-300',
  anomaly_detected: 'bg-rose-500/15 text-rose-700 dark:text-rose-300',
  gemini_diagnosis: 'bg-indigo-500/15 text-indigo-700 dark:text-indigo-300',
  impact_quantified: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
  ticket_created: 'bg-sky-500/15 text-sky-700 dark:text-sky-300',
  alert_sent: 'bg-teal-500/15 text-teal-700 dark:text-teal-300',
  recovery_triggered: 'bg-yellow-500/15 text-yellow-700 dark:text-yellow-300',
  fix_verified: 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300',
  telemetry_tick: 'bg-slate-500/15 text-slate-600 dark:text-slate-400',
};

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    });
  } catch {
    return iso;
  }
}

export function EventTimeline({ events }: Props) {
  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/90 shadow-sm overflow-hidden">
      <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
          Live Pipeline Timeline
        </h2>
        <span className="text-[11px] text-slate-500 dark:text-slate-400">
          Timestamps + latency + token accounting
        </span>
      </div>

      {events.length === 0 ? (
        <div className="p-8 text-center text-xs text-slate-500 dark:text-slate-400">
          Pipeline telemetry events will stream here...
        </div>
      ) : (
        <div className="divide-y divide-slate-200 dark:divide-slate-800 max-h-80 overflow-y-auto">
          {events.map((ev, idx) => (
            <div key={ev.id ?? `${ev.wall_time}-${idx}`} className="px-4 py-2.5 text-xs flex items-start gap-3">
              <span className="font-mono text-[11px] text-slate-400 dark:text-slate-500 tabular-nums shrink-0 pt-0.5">
                {formatTime(ev.wall_time)}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                      STEP_BADGES[ev.step] || 'bg-slate-500/15 text-slate-600 dark:text-slate-300'
                    }`}
                  >
                    {ev.step}
                  </span>
                  <span className="font-mono text-[11px] text-slate-500 dark:text-slate-400">
                    {ev.site_id}
                  </span>
                  {ev.ticket_id && (
                    <span className="font-mono text-[11px] font-semibold text-slate-700 dark:text-slate-200">
                      {ev.ticket_id}
                    </span>
                  )}
                  {ev.latency_ms > 0 && (
                    <span className="font-mono text-[10px] text-slate-500 dark:text-slate-400 tabular-nums">
                      {ev.latency_ms.toFixed(1)}ms
                    </span>
                  )}
                  {ev.total_tokens > 0 && (
                    <span className="rounded bg-indigo-500/10 px-1.5 py-0.5 font-mono text-[10px] text-indigo-600 dark:text-indigo-300 tabular-nums">
                      {ev.total_tokens} tok
                    </span>
                  )}
                </div>
                <p className="mt-1 text-slate-700 dark:text-slate-300 leading-snug break-words">
                  {ev.message}
                </p>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
