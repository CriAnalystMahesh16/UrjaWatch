import { MessageSquare, Smartphone, X } from 'lucide-react';
import { AlertItem } from '../types';

interface Props {
  toasts: (AlertItem & { toastKey: string })[];
  onDismiss: (toastKey: string) => void;
}

export function AlertToasts({ toasts, onDismiss }: Props) {
  if (toasts.length === 0) return null;

  return (
    <div
      aria-live="polite"
      className="fixed bottom-4 right-4 z-50 flex flex-col gap-2.5 max-w-sm w-full pointer-events-none"
    >
      {toasts.map((toast) => {
        const isWhatsApp = toast.channel === 'WhatsApp';
        const isResolved = toast.alert_type === 'fix_verified';
        return (
          <div
            key={toast.toastKey}
            className={`pointer-events-auto rounded-xl border p-3.5 shadow-lg backdrop-blur bg-white/95 dark:bg-slate-900/95 ${
              isResolved
                ? 'border-emerald-500/40'
                : isWhatsApp
                ? 'border-green-500/40'
                : 'border-sky-500/40'
            }`}
          >
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                    isWhatsApp
                      ? 'bg-green-500/15 text-green-700 dark:text-green-400'
                      : 'bg-sky-500/15 text-sky-700 dark:text-sky-400'
                  }`}
                >
                  {isWhatsApp ? (
                    <MessageSquare className="h-3 w-3" />
                  ) : (
                    <Smartphone className="h-3 w-3" />
                  )}
                  Mock {toast.channel}
                </span>
                <span className="text-[11px] font-semibold text-slate-700 dark:text-slate-200">
                  {toast.recipient_name} ({toast.recipient_phone})
                </span>
              </div>
              <button
                type="button"
                onClick={() => onDismiss(toast.toastKey)}
                aria-label="Dismiss alert"
                className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-1.5 text-xs text-slate-700 dark:text-slate-300 leading-snug">
              {toast.message}
            </p>
          </div>
        );
      })}
    </div>
  );
}
