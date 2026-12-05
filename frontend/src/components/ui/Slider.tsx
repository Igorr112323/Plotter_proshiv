import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { cn } from '../../lib/utils';
import { clamp } from '../../lib/units';

interface SliderProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit?: string;
  digits?: number;
  disabled?: boolean;
  hint?: string;
  signed?: boolean;
  onChange: (value: number) => void;
  onDragStart?: () => void;
  onDragEnd?: () => void;
}

export function Slider({
  label,
  value,
  min,
  max,
  step = 0.1,
  unit = 'мм',
  digits = 2,
  disabled,
  hint,
  signed = false,
  onChange,
  onDragStart,
  onDragEnd,
}: SliderProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const formatValue = (v: number) => (signed && v > 0 ? `+${v.toFixed(digits)}` : v.toFixed(digits));
  const [draft, setDraft] = useState(() => formatValue(value));

  useEffect(() => {
    if (document.activeElement !== inputRef.current) {
      setDraft(formatValue(value));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, digits, signed]);

  const pct = ((value - min) / (max - min)) * 100;
  const rounded = (v: number) => Number((Math.round(clamp(v, min, max) / step) * step).toFixed(4));

  const commitDraft = () => {
    const parsed = parseFloat(draft.replace(',', '.').replace('+', ''));
    if (Number.isFinite(parsed)) {
      const next = rounded(parsed);
      if (next !== value) onChange(next);
      else setDraft(formatValue(value));
    } else {
      setDraft(formatValue(value));
    }
  };

  return (
    <div className={cn('py-1.5', disabled && 'opacity-50')}>
      <div className="flex items-center justify-between gap-2">
        <span className="text-[12.5px] text-primary">{label}</span>
        <div className="inline-flex items-center gap-1 rounded-[6px] border border-hairline bg-app/60 px-1.5 py-[1px] focus-within:border-accent/50">
          <input
            ref={inputRef}
            type="text"
            inputMode="decimal"
            aria-label={`${label}, число`}
            disabled={disabled}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onFocus={(e) => {
              onDragStart?.();
              e.target.select();
            }}
            onBlur={() => {
              commitDraft();
              onDragEnd?.();
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
              if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
                e.preventDefault();
                const dir = e.key === 'ArrowUp' ? 1 : -1;
                onChange(rounded(value + dir * step));
              }
            }}
            className="tnum w-[44px] bg-transparent text-right text-[12px] text-primary focus:outline-none"
          />
          {unit && <span className="text-[11px] text-secondary">{unit}</span>}
        </div>
      </div>
      <input
        type="range"
        className="mac-slider mt-1.5"
        aria-label={label}
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        style={{ '--fill': `${clamp(pct, 0, 100)}%` } as CSSProperties}
        onPointerDown={onDragStart}
        onPointerUp={onDragEnd}
        onKeyDown={(e) => {
          if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End', 'PageUp', 'PageDown'].includes(e.key)) {
            onDragStart?.();
          }
        }}
        onKeyUp={onDragEnd}
        onChange={(e) => onChange(parseFloat(e.target.value))}
      />
      {hint && <p className="mt-0.5 text-[11px] leading-snug text-secondary">{hint}</p>}
    </div>
  );
}
