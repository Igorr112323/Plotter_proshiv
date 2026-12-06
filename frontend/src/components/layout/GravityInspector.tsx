import { RotateCcw } from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import { useHandwritingStore } from '../../store/useHandwritingStore';
import {
  DEFAULT_GRAVITY,
  fitXHeightMm,
  type BaselineGravityConfig,
  type TableAlignMode,
} from '../../lib/types';
import { Slider } from '../ui/Slider';
import { Toggle } from '../ui/Toggle';
import { formatMm } from '../../lib/units';

/** Live miniature showing how gravity offset & jitter place x-height vs descenders. */
export function BaselinePreview({ compact = false }: { compact?: boolean }) {
  const g = useAppStore((s) => s.settings.gravity);
  const lineY = compact ? 40 : 44;
  const offset = g.enabled ? g.baseline_offset_mm : 1.14;
  const baseY = lineY - offset * 7.5;
  const wave = g.enabled ? g.baseline_jitter_mm * 9 : 0;

  return (
    <div
      data-testid="baseline-preview"
      className="mt-2 overflow-hidden rounded-[10px] border border-hairline bg-white"
    >
      <svg viewBox="0 0 240 64" className="block h-[64px] w-full" aria-hidden="true">
        <line
          x1={8}
          y1={lineY}
          x2={232}
          y2={lineY}
          stroke="#AEAEB2"
          strokeWidth={1}
          strokeDasharray="3 2"
        />
        <text x={230} y={lineY - 4} textAnchor="end" fontSize={8} fill="#8E8E93">
          печатная строка
        </text>
        <path
          d={`M 14 ${baseY} Q 22 ${baseY - 20 + wave} 28 ${baseY} T 42 ${baseY - wave} Q 50 ${baseY - 18} 55 ${baseY} Q 58 ${baseY + 14} 52 ${baseY + 12} L 62 ${baseY + wave * 0.5} Q 70 ${baseY - 19} 76 ${baseY} T 92 ${baseY} Q 100 ${baseY - 18 - wave} 106 ${baseY} L 110 ${baseY + 13} Q 114 ${baseY + 16} 118 ${baseY} T 134 ${baseY - wave} Q 144 ${baseY - 20} 150 ${baseY} T 168 ${baseY} Q 178 ${baseY - 18} 186 ${baseY + wave} T 206 ${baseY} L 224 ${baseY - 2}`}
          fill="none"
          stroke="#1E3F99"
          strokeWidth={1.7}
          strokeLinecap="round"
          strokeLinejoin="round"
          opacity={0.9}
        />
        <line
          x1={8}
          y1={baseY}
          x2={232}
          y2={baseY}
          stroke="#007AFF"
          strokeWidth={0.6}
          strokeDasharray="2 3"
          opacity={0.5}
        />
      </svg>
    </div>
  );
}

const TABLE_MODE_OPTIONS: Array<{ value: TableAlignMode; label: string }> = [
  { value: 'virtual_grid', label: 'Виртуальная сетка' },
  { value: 'match_source_y', label: 'По строкам оригинала' },
  { value: 'bottom_gravity', label: 'От нижней границы' },
];

interface GravityInspectorProps {
  compact?: boolean;
}

/**
 * Unified Baseline Gravity controls — single source of truth `settings.gravity`.
 * Used in the Editor right inspector and in the Handwriting studio.
 */
export function GravityInspector({ compact = false }: GravityInspectorProps) {
  const g = useAppStore((s) => s.settings.gravity);
  const patchGravity = useAppStore((s) => s.patchGravity);
  const beginTransient = useAppStore((s) => s.beginTransient);
  const endTransient = useAppStore((s) => s.endTransient);
  const pitch = useAppStore((s) => s.analysis?.summary.dominant_line_step_mm ?? null);
  const profileXh = useHandwritingStore((s) => s.state?.active_profile?.style.x_height_mm);

  const effPitch = pitch ?? 5.69;
  const fittedXh = fitXHeightMm(effPitch, g, profileXh);
  const update = (patch: Partial<BaselineGravityConfig>) => patchGravity(patch, { history: false });

  return (
    <div data-testid="gravity-inspector" className="space-y-1">
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0 flex-1">
          <Toggle
            id={compact ? 'gravity-enabled-compact' : 'gravity-enabled'}
            label="Прижать к строчке"
            checked={g.enabled}
            onChange={(v) => patchGravity({ enabled: v }, { history: true })}
          />
        </div>
        <button
          type="button"
          onClick={() => patchGravity({ ...DEFAULT_GRAVITY }, { history: true })}
          title="Сбросить посадку к +0,15 мм и автоподбору"
          aria-label="Сбросить посадку на строку"
          className="inline-flex items-center gap-1 rounded-[7px] px-1.5 py-1 text-[11px] text-secondary transition-colors hover:bg-[var(--bg-hover)] hover:text-accent"
        >
          <RotateCcw size={11.5} strokeWidth={1.8} />
          Сброс
        </button>
      </div>

      <Slider
        label="Отступ от нижней линии"
        value={g.baseline_offset_mm}
        min={-0.5}
        max={2.0}
        step={0.05}
        digits={2}
        signed
        disabled={!g.enabled}
        onDragStart={beginTransient}
        onDragEnd={endTransient}
        onChange={(v) => update({ baseline_offset_mm: v })}
        hint="По умолчанию +0,15 мм: хвосты р, у, д, ц, щ, ф уходят ниже линии"
      />
      <Slider
        label="Живой дрейф строки"
        value={g.baseline_jitter_mm}
        min={0}
        max={0.4}
        step={0.02}
        digits={2}
        unit="±мм"
        disabled={!g.enabled}
        onDragStart={beginTransient}
        onDragEnd={endTransient}
        onChange={(v) => update({ baseline_jitter_mm: v })}
      />

      <div className="rounded-[10px] border border-hairline bg-app/50 px-2.5 py-1.5">
        <Toggle
          id={compact ? 'gravity-autofit-compact' : 'gravity-autofit'}
          label="Автоподбор высоты и выносных"
          description={`Шаг ${formatMm(effPitch, 2)} мм → x-height ${formatMm(fittedXh, 2)} мм`}
          checked={g.auto_fit_height}
          onChange={(v) => patchGravity({ auto_fit_height: v }, { history: true })}
        />
        {g.auto_fit_height && !compact && (
          <Slider
            label="Заполнение высоты строки"
            value={g.line_fill_ratio * 100}
            min={22}
            max={48}
            step={1}
            digits={0}
            unit="%"
            onDragStart={beginTransient}
            onDragEnd={endTransient}
            onChange={(v) => update({ line_fill_ratio: v / 100 })}
          />
        )}
      </div>

      {!compact && (
        <>
          <Slider
            label="Мягкое сжатие строки до"
            value={g.auto_squeeze_min * 100}
            min={60}
            max={100}
            step={1}
            digits={0}
            unit="%"
            onDragStart={beginTransient}
            onDragEnd={endTransient}
            onChange={(v) => update({ auto_squeeze_min: v / 100 })}
            hint="Нижний предел сжатия перед переносом слова на следующую строку"
          />

          <div className="pt-1.5">
            <label
              htmlFor="table-align-mode"
              className="mb-1 block text-[12px] font-medium text-primary"
            >
              Выравнивание в таблице
            </label>
            <select
              id="table-align-mode"
              value={g.table_align_mode}
              onChange={(e) =>
                patchGravity({ table_align_mode: e.target.value as TableAlignMode }, { history: true })
              }
              className="w-full rounded-control border border-hairline bg-surface px-2.5 py-1.5 text-[12.5px] text-primary focus:border-accent/50 focus:outline-none"
            >
              {TABLE_MODE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
          <Toggle
            id="gravity-table-sync"
            label="Синхронизировать строки столбцов"
            description="Пункты 1–4 слева и справа стоят на одной высоте"
            checked={g.table_sync_rows}
            onChange={(v) => patchGravity({ table_sync_rows: v }, { history: true })}
          />
          <Slider
            label="Внутреннее поле ячейки"
            value={g.table_padding_mm}
            min={1.0}
            max={6.0}
            step={0.25}
            digits={2}
            onDragStart={beginTransient}
            onDragEnd={endTransient}
            onChange={(v) => update({ table_padding_mm: v })}
          />
          <Toggle
            id="gravity-deskew"
            label="Выпрямлять наклон (векторизация)"
            description="Убирает малый наклон оригинальной строки при посадке"
            checked={g.deskew_line}
            onChange={(v) => patchGravity({ deskew_line: v }, { history: true })}
          />
        </>
      )}

      <BaselinePreview compact={compact} />
      {!g.enabled && (
        <p className="mt-1 text-[11px] leading-snug text-warning">
          Посадка выключена: текст сохраняет исходное зависание оригинала (~1,14 мм над линейкой).
        </p>
      )}
    </div>
  );
}
