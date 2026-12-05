import type { LucideIcon } from 'lucide-react';
import { cn } from '../../lib/utils';

export interface SegmentOption<T extends string> {
  value: T;
  label: string;
  icon?: LucideIcon;
  disabled?: boolean;
}

interface SegmentedControlProps<T extends string> {
  value: T;
  options: SegmentOption<T>[];
  onChange: (value: T) => void;
  size?: 'sm' | 'md';
  className?: string;
  ariaLabel?: string;
}

export function SegmentedControl<T extends string>({
  value,
  options,
  onChange,
  size = 'md',
  className,
  ariaLabel,
}: SegmentedControlProps<T>) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className={cn(
        'inline-flex items-center rounded-segment p-[2px] border border-hairline/60',
        className,
      )}
      style={{ background: 'var(--bg-segment)' }}
    >
      {options.map((opt) => {
        const active = opt.value === value;
        const Icon = opt.icon;
        return (
          <button
            key={opt.value}
            type="button"
            role="tab"
            aria-selected={active}
            disabled={opt.disabled}
            onClick={() => onChange(opt.value)}
            className={cn(
              'relative inline-flex items-center justify-center gap-1.5 font-medium rounded-[8px] transition-all duration-200 ease-apple whitespace-nowrap',
              size === 'sm' ? 'h-6 px-2.5 text-[12px]' : 'h-7 px-3.5 text-[13px]',
              active
                ? 'text-primary shadow-segment'
                : 'text-secondary hover:text-primary',
              opt.disabled && 'opacity-40 cursor-not-allowed',
            )}
            style={active ? { background: 'var(--bg-segment-active)' } : undefined}
          >
            {Icon && <Icon size={size === 'sm' ? 13 : 14} strokeWidth={1.75} />}
            <span>{opt.label}</span>
          </button>
        );
      })}
    </div>
  );
}
