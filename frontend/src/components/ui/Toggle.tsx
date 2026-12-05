import { cn } from '../../lib/utils';

interface ToggleProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label?: string;
  description?: string;
  disabled?: boolean;
  id?: string;
}

export function Toggle({ checked, onChange, label, description, disabled, id }: ToggleProps) {
  const button = (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        'relative inline-flex h-[22px] w-[38px] shrink-0 items-center rounded-full transition-colors duration-200 ease-apple focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/40',
        disabled && 'opacity-45 cursor-not-allowed',
      )}
      style={{ background: checked ? '#34C759' : 'rgba(120,120,128,0.28)' }}
    >
      <span
        className={cn(
          'inline-block h-[18px] w-[18px] transform rounded-full bg-white transition-transform duration-200 ease-apple',
          checked ? 'translate-x-[18px]' : 'translate-x-[2px]',
        )}
        style={{ boxShadow: '0 1px 3px rgba(0,0,0,0.22), 0 0 0 0.5px rgba(0,0,0,0.04)' }}
      />
    </button>
  );

  if (!label) return button;

  return (
    <div className="flex items-center justify-between gap-3 py-1">
      <div className="min-w-0">
        <label
          htmlFor={id}
          onClick={() => !disabled && onChange(!checked)}
          className={cn('block text-[13px] text-primary', !disabled && 'cursor-pointer')}
        >
          {label}
        </label>
        {description && <p className="mt-0.5 text-[11.5px] leading-snug text-secondary">{description}</p>}
      </div>
      {button}
    </div>
  );
}
