import { AlertTriangle, CheckCircle2, Info, X, XCircle } from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';

const ICONS = {
  info: Info,
  success: CheckCircle2,
  warning: AlertTriangle,
  error: XCircle,
} as const;

const COLORS = {
  info: 'text-accent',
  success: 'text-success',
  warning: 'text-warning',
  error: 'text-danger',
} as const;

export function ToastHost() {
  const toasts = useAppStore((s) => s.toasts);
  const dismiss = useAppStore((s) => s.dismissToast);

  return (
    <div className="pointer-events-none fixed left-1/2 top-[60px] z-[60] flex w-full max-w-[480px] -translate-x-1/2 flex-col items-center gap-2 px-4">
      {toasts.map((toast) => {
        const Icon = ICONS[toast.tone];
        return (
          <div
            key={toast.id}
            role="status"
            className="animate-toast-in glass pointer-events-auto flex w-auto max-w-full items-center gap-2.5 rounded-full border border-hairline py-2 pl-3 pr-2 shadow-popover"
          >
            <Icon size={16} strokeWidth={1.8} className={`${COLORS[toast.tone]} shrink-0`} />
            <span className="text-[12.5px] text-primary">{toast.message}</span>
            <button
              type="button"
              aria-label="Скрыть уведомление"
              onClick={() => dismiss(toast.id)}
              className="ml-1 rounded-full p-1 text-secondary transition-colors hover:bg-[var(--bg-hover)] hover:text-primary"
            >
              <X size={13} strokeWidth={2} />
            </button>
          </div>
        );
      })}
    </div>
  );
}
