import { CheckCircle2, Clock } from 'lucide-react';
import { Ticket } from '../types';

interface Props {
  tickets: Ticket[];
  selectedTicketId: string | null;
  onSelectTicket: (ticket: Ticket) => void;
}

function formatWallTime(iso: string | null): string {
  if (!iso) return '—';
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

export function TicketsTable({ tickets, selectedTicketId, onSelectTicket }: Props) {
  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/90 shadow-sm overflow-hidden">
      <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
          Auto-Created O&amp;M Tickets
        </h2>
        <span className="text-xs text-slate-500 dark:text-slate-400 tabular-nums">
          {tickets.length} total
        </span>
      </div>

      {tickets.length === 0 ? (
        <div className="p-8 text-center text-xs text-slate-500 dark:text-slate-400">
          No O&amp;M tickets generated yet. Inject a fault to watch automated detection, AI diagnosis, and ticketing.
        </div>
      ) : (
        <div className="overflow-x-auto max-h-80">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-slate-50 dark:bg-slate-800/95 text-slate-500 dark:text-slate-400 uppercase text-[10px] tracking-wider">
              <tr>
                <th className="px-4 py-2.5 font-semibold">ID</th>
                <th className="px-4 py-2.5 font-semibold">Site</th>
                <th className="px-4 py-2.5 font-semibold">Priority</th>
                <th className="px-4 py-2.5 font-semibold">Status</th>
                <th className="px-4 py-2.5 font-semibold">Loss</th>
                <th className="px-4 py-2.5 font-semibold">Latency</th>
                <th className="px-4 py-2.5 font-semibold">Detected / Verified</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {tickets.map((t) => {
                const selected = t.id === selectedTicketId;
                return (
                  <tr
                    key={t.id}
                    onClick={() => onSelectTicket(t)}
                    className={`cursor-pointer transition-colors ${
                      selected
                        ? 'bg-emerald-500/10 dark:bg-emerald-500/10'
                        : 'hover:bg-slate-50 dark:hover:bg-slate-800/50'
                    }`}
                  >
                    <td className="px-4 py-2.5 font-mono font-semibold text-slate-900 dark:text-white whitespace-nowrap">
                      {t.id}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-slate-800 dark:text-slate-200">{t.site_name}</div>
                      <div className="text-[11px] font-mono text-slate-500 dark:text-slate-400">{t.fault_type}</div>
                    </td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`inline-block rounded px-1.5 py-0.5 font-mono text-[11px] font-semibold ${
                          t.priority === 'P1'
                            ? 'bg-rose-500/15 text-rose-700 dark:text-rose-300'
                            : t.priority === 'P2'
                            ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                            : 'bg-sky-500/15 text-sky-700 dark:text-sky-300'
                        }`}
                      >
                        {t.priority}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      {t.status === 'verified_resolved' ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 dark:text-emerald-400">
                          <CheckCircle2 className="h-3 w-3" /> Verified
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2 py-0.5 text-[11px] font-semibold text-rose-600 dark:text-rose-400">
                          <Clock className="h-3 w-3" /> Open
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 font-mono tabular-nums whitespace-nowrap">
                      <div className="text-slate-900 dark:text-white">{t.loss_kwh.toFixed(2)} kWh</div>
                      <div className="text-[11px] text-rose-600 dark:text-rose-400">₹{t.loss_inr.toFixed(0)}</div>
                    </td>
                    <td className="px-4 py-2.5 font-mono tabular-nums text-slate-700 dark:text-slate-300 whitespace-nowrap">
                      {t.fault_to_ticket_sec.toFixed(2)}s
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11px] tabular-nums text-slate-500 dark:text-slate-400 whitespace-nowrap">
                      <div>Det: {formatWallTime(t.detected_at)}</div>
                      {t.verified_at && (
                        <div className="text-emerald-600 dark:text-emerald-400">
                          Ver: {formatWallTime(t.verified_at)}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
