import { useState } from 'react';
import { Bot, CheckCircle2, Cpu, Languages, ShieldAlert, Wrench } from 'lucide-react';
import { Ticket } from '../types';

interface Props {
  ticket: Ticket | null;
  onRecover: (siteId: string) => Promise<void>;
  recoveringSite: string | null;
}

export function FaultDiagnosisCard({ ticket, onRecover, recoveringSite }: Props) {
  const [lang, setLang] = useState<'en' | 'hi'>('en');

  if (!ticket) {
    return (
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/90 p-6 shadow-sm flex flex-col items-center justify-center text-center min-h-[260px]">
        <div className="rounded-full bg-emerald-500/10 p-3 text-emerald-600 dark:text-emerald-400 mb-3">
          <CheckCircle2 className="h-6 w-6" />
        </div>
        <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
          No Active Faults Detected
        </h3>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400 max-w-sm">
          All 4 sites are tracking the clear-sky expected curve. Use the Inject Fault panel to trigger the AI O&amp;M diagnostic pipeline.
        </p>
      </div>
    );
  }

  const isOpen = ticket.status === 'open';
  const priorityStyle =
    ticket.priority === 'P1'
      ? 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30'
      : ticket.priority === 'P2'
      ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30'
      : 'bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/30';

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/90 p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-slate-200 dark:border-slate-800">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-bold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200">
              {ticket.id}
            </span>
            <span className={`text-xs font-semibold px-2 py-0.5 rounded border ${priorityStyle}`}>
              {ticket.priority}
            </span>
            <span
              className={`text-xs font-semibold px-2 py-0.5 rounded-full ${
                isOpen
                  ? 'bg-rose-500/15 text-rose-600 dark:text-rose-400'
                  : 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400'
              }`}
            >
              {isOpen ? 'Open Fault' : 'Verified Resolved'}
            </span>
            <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border border-indigo-500/20">
              {ticket.diagnosis_source === 'gemini' ? (
                <>
                  <Bot className="h-3 w-3" /> Gemini ({ticket.model_used})
                </>
              ) : (
                <>
                  <Cpu className="h-3 w-3" /> Rule Engine Fallback
                </>
              )}
            </span>
          </div>
          <h3 className="mt-2 text-base font-semibold text-slate-900 dark:text-white flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-rose-500 shrink-0" />
            <span>{ticket.cause}</span>
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            {ticket.site_name} · Fault type: <span className="font-mono">{ticket.fault_type}</span>
          </p>
        </div>

        {/* EN / हिंदी Toggle */}
        <div
          className="inline-flex items-center rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-100 dark:bg-slate-800 p-0.5"
          role="group"
          aria-label="Diagnosis Summary Language Toggle"
        >
          <Languages className="h-3.5 w-3.5 text-slate-500 dark:text-slate-400 mx-1.5" />
          <button
            type="button"
            onClick={() => setLang('en')}
            aria-pressed={lang === 'en'}
            className={`px-2.5 py-1 text-xs font-semibold rounded-md transition ${
              lang === 'en'
                ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-sm'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            EN
          </button>
          <button
            type="button"
            onClick={() => setLang('hi')}
            aria-pressed={lang === 'hi'}
            className={`px-2.5 py-1 text-xs font-semibold rounded-md transition ${
              lang === 'hi'
                ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-sm'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            हिंदी
          </button>
        </div>
      </div>

      {/* Summary & Confidence */}
      <div className="mt-4 grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 rounded-lg bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-800 p-3.5">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            {lang === 'en' ? 'AI Diagnosis Summary' : 'एआई निदान सारांश'}
          </p>
          <p className="mt-1.5 text-sm leading-relaxed text-slate-800 dark:text-slate-200">
            {lang === 'en' ? ticket.summary_en : ticket.summary_hi}
          </p>

          <div className="mt-3 flex items-center gap-3">
            <span className="text-xs font-medium text-slate-600 dark:text-slate-400">
              {lang === 'en' ? 'Confidence' : 'विश्वसनीयता'}
            </span>
            <div className="flex-1 h-2 rounded-full bg-slate-200 dark:bg-slate-700 overflow-hidden">
              <div
                className="h-full rounded-full bg-emerald-500"
                style={{ width: `${Math.round(ticket.confidence * 100)}%` }}
              />
            </div>
            <span className="font-mono text-xs font-semibold text-slate-900 dark:text-white tabular-nums">
              {Math.round(ticket.confidence * 100)}%
            </span>
          </div>
        </div>

        {/* Loss Quantification */}
        <div className="rounded-lg bg-amber-500/5 dark:bg-amber-500/10 border border-amber-500/20 p-3.5 space-y-2">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-amber-700 dark:text-amber-400">
            {lang === 'en' ? 'Loss Impact' : 'नुकसान का आकलन'}
          </p>
          <div className="flex justify-between text-xs">
            <span className="text-slate-600 dark:text-slate-400">Energy Lost</span>
            <span className="font-mono font-semibold text-slate-900 dark:text-white tabular-nums">
              {ticket.loss_kwh.toFixed(2)} kWh
            </span>
          </div>
          <div className="flex justify-between text-xs">
            <span className="text-slate-600 dark:text-slate-400">Tariff Loss</span>
            <span className="font-mono font-semibold text-rose-600 dark:text-rose-400 tabular-nums">
              ₹{ticket.loss_inr.toFixed(2)}
            </span>
          </div>
          <div className="flex justify-between text-xs">
            <span className="text-slate-600 dark:text-slate-400">CO₂ Missed</span>
            <span className="font-mono font-semibold text-slate-900 dark:text-white tabular-nums">
              {ticket.co2_kg.toFixed(2)} kg
            </span>
          </div>
          <p className="text-[10px] text-slate-500 dark:text-slate-400 pt-1 border-t border-amber-500/20">
            EF: {ticket.emission_factor} kg CO₂/kWh (configurable)
          </p>
        </div>
      </div>

      {/* Fix Steps */}
      <div className="mt-4">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
          <Wrench className="h-3.5 w-3.5" />
          <span>{lang === 'en' ? 'Recommended Field Fix Steps' : 'तकनीकी सुधार कदम'}</span>
        </h4>
        <ol className="mt-2 space-y-1.5">
          {ticket.fix_steps.map((step, i) => (
            <li
              key={i}
              className="flex items-start gap-2.5 text-xs text-slate-700 dark:text-slate-300 rounded-md bg-slate-50 dark:bg-slate-800/40 px-3 py-2"
            >
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 font-mono text-[11px] font-bold">
                {i + 1}
              </span>
              <span className="pt-0.5 leading-snug">{step}</span>
            </li>
          ))}
        </ol>
      </div>

      {/* Footer Metadata + Recovery Button */}
      <div className="mt-4 pt-3 border-t border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3 text-[11px] text-slate-500 dark:text-slate-400">
        <div className="flex flex-wrap items-center gap-3 font-mono tabular-nums">
          <span>Fault→Ticket: {ticket.fault_to_ticket_sec.toFixed(2)}s</span>
          <span>AI: {ticket.ai_latency_ms.toFixed(1)}ms</span>
          <span>
            Tokens: {ticket.input_tokens}/{ticket.output_tokens} ({ticket.total_tokens})
          </span>
        </div>

        {isOpen && (
          <button
            type="button"
            disabled={recoveringSite === ticket.site_id}
            onClick={() => onRecover(ticket.site_id)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-60 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition"
          >
            <CheckCircle2 className="h-3.5 w-3.5" />
            {recoveringSite === ticket.site_id ? 'Applying Fix...' : 'Apply Technician Fix & Verify'}
          </button>
        )}
      </div>
    </div>
  );
}
