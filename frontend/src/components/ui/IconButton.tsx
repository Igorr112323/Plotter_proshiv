import type { ButtonHTMLAttributes } from 'react';
import type { LucideIcon } from 'lucide-react';
import { cn } from '../../lib/utils';

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  icon: LucideIcon;
  label: string;
  active?: boolean;
  size?: 'sm' | 'md';
}

export function IconButton({
  icon: Icon,
  label,
  active,
  size = 'md',
  className,
  ...rest
}: IconButtonProps) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      className={cn(
        'inline-flex items-center justify-center rounded-control text-secondary transition-colors duration-150 ease-apple',
        'hover:bg-[var(--bg-hover)] hover:text-primary active:bg-[var(--bg-active)]',
        'focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/40',
        'disabled:opacity-40 disabled:pointer-events-none',
        size === 'sm' ? 'h-7 w-7' : 'h-8 w-8',
        active && 'text-accent bg-accent-soft',
        className,
      )}
      {...rest}
    >
      <Icon size={size === 'sm' ? 15 : 16.5} strokeWidth={1.7} />
    </button>
  );
}
