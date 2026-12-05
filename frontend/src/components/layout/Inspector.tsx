import { Check, Fingerprint, RefreshCw, Trash2 } from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import { useHandwritingStore } from '../../store/useHandwritingStore';
import { PAGE_PRESETS } from '../../lib/units';
import { INK_PRESETS } from '../../lib/ink';
import type { InkPreset, PageFormat } from '../../lib/types';
import { Slider } from '../ui/Slider';
import { Toggle } from '../ui/Toggle';
import { SegmentedControl } from '../ui/SegmentedControl';
import { AnalysisInfoSection, SelectedBlockSection } from './AnalysisSections';
import { cn } from '../../lib/utils';

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-b border-hairline px-4 py-3.5 last:border-b-0">
      <h2 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">{title}</h2>
      {children}
    </section>
  );
}

/** Live miniature showing how baseline_offset_mm & jitter place x-height vs descenders. */
function BaselinePreview() {
  const snap = useAppStore((s) => s.settings.snap_to_baseline);
  const offset = useAppStore((s) => s.settings.baseline_offset_mm);
  const jitter = useAppStore((s) => s.settings.baseline_jitter_mm);
  const lineY = 44;
  const baseY = snap ? lineY - offset * 8 : lineY - 11;
  const wave = jitter * 10;

  return (
    <div className="mt-2 overflow-hidden rounded-[10px] border border-hairline bg-white">
      <svg viewBox="0 0 240 64" className="block h-[64px] w-full">
        <line x1={8} y1={lineY} x2={232} y2={lineY} stroke="#AEAEB2" strokeWidth={1} strokeDasharray="3 2" />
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

export function Inspector() {
  const settings = useAppStore((s) => s.settings);
  const patchSettings = useAppStore((s) => s.patchSettings);
  const beginTransient = useAppStore((s) => s.beginTransient);
  const endTransient = useAppStore((s) => s.endTransient);
  const blank = useAppStore((s) => s.blank);
  const filled = useAppStore((s) => s.filled);
  const activeTool = useAppStore((s) => s.activeTool);
  const arrowLiveliness = useAppStore((s) => s.arrowLiveliness);
  const setArrowLiveliness = useAppStore((s) => s.setArrowLiveliness);
  const strokes = useAppStore((s) => s.strokes);
  const clearStrokes = useAppStore((s) => s.clearStrokes);
  const setActiveTab = useAppStore((s) => s.setActiveTab);
  const hwProfile = useHandwritingStore((s) => s.state?.active_profile ?? null);
  const demoEnabled = useHandwritingStore((s) => s.state?.demo_enabled ?? false);
  const hwGenerating = useHandwritingStore((s) => s.generating);
  const generateNew = useHandwritingStore((s) => s.generateNew);
  const patchDemo = useHandwritingStore((s) => s.patchDemo);

  const hasPdf = Boolean(blank || filled);
  const sourcePage = (blank ?? filled)?.pages[0];
  const presetValue = PAGE_PRESETS.some(
    (p) => p.width_mm === settings.page.width_mm && p.height_mm === settings.page.height_mm,
  )
    ? settings.page.name
    : 'custom';

  const update = (patch: Parameters<typeof patchSettings>[0]) => patchSettings(patch, { history: false });

  return (
    <aside className="flex w-[296px] shrink-0 flex-col border-l border-hairline bg-surface">
      <div className="flex-1 overflow-y-auto">
        {/* Handwriting profile status */}
        <section className="border-b border-hairline px-4 py-3.5">
          <div className="flex items-center gap-2.5 rounded-[12px] border border-hairline bg-app/50 p-3">
            <div
              className={cn(
                'flex h-8 w-8 shrink-0 items-center justify-center rounded-[9px]',
                hwProfile?.has_collision_warning
                  ? 'bg-warning/10 text-warning'
                  : 'bg-success/10 text-success',
              )}
            >
              <Fingerprint size={17} strokeWidth={1.7} />
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-[12.5px] font-medium text-primary">
                {hwProfile ? hwProfile.name : 'Новый уникальный почерк'}
              </p>
              <p className="tnum text-[11px] leading-snug text-secondary">
                {hwProfile
                  ? hwProfile.has_collision_warning
                    ? 'Похож на профиль из истории'
                    : `Уникальность ${Math.round(hwProfile.uniqueness_score)}% · ${hwProfile.status === 'draft' ? 'черновик' : 'зафиксирован'}`
                  : 'Создастся без совпадений с БД'}
              </p>
            </div>
            <button
              type="button"
              onClick={() => void generateNew()}
              disabled={hwGenerating}
              aria-label="Сгенерировать другой уникальный почерк"
              title="Сгенерировать другой уникальный почерк"
              className="rounded-[7px] p-1.5 text-secondary transition-colors hover:bg-[var(--bg-hover)] hover:text-accent disabled:opacity-50"
            >
              <RefreshCw size={14} strokeWidth={1.9} className={hwGenerating ? 'animate-spin-slow' : ''} />
            </button>
          </div>
          <div className="mt-2 flex gap-1.5">
            <button
              type="button"
              onClick={() => setActiveTab('handwriting')}
              className="flex-1 rounded-control border border-hairline bg-surface py-1.5 text-[12px] font-medium text-primary transition-colors hover:bg-[var(--bg-hover)]"
            >
              Настроить почерк
            </button>
            <button
              type="button"
              onClick={() => void patchDemo({ demo_enabled: !demoEnabled })}
              className={cn(
                'rounded-control border px-2.5 py-1.5 text-[12px] font-medium transition-colors',
                demoEnabled
                  ? 'border-accent/40 bg-accent-soft/60 text-accent'
                  : 'border-hairline bg-surface text-secondary hover:text-primary',
              )}
              title="Заполнить лист «Косилка КРН-2.1» активным почерком"
            >
              {demoEnabled ? 'КРН вкл.' : 'Демо КРН'}
            </button>
          </div>
        </section>

        <SelectedBlockSection />
        <AnalysisInfoSection />

        {(activeTool === 'arrow' || strokes.length > 0) && (
          <Section title="Выносная линия">
            <Slider
              label="Живость линии руки"
              value={arrowLiveliness * 100}
              min={0}
              max={100}
              step={1}
              digits={0}
              unit="%"
              onChange={(v) => setArrowLiveliness(v / 100)}
              hint="Лёгкая низкочастотная волна вместо идеального CAD-отрезка"
            />
            {strokes.length > 0 && (
              <button
                type="button"
                onClick={clearStrokes}
                className="mt-1.5 inline-flex items-center gap-1.5 text-[12px] text-secondary transition-colors hover:text-danger"
              >
                <Trash2 size={13} strokeWidth={1.7} />
                Удалить все линии ({strokes.length})
              </button>
            )}
          </Section>
        )}

        {/* Page */}
        <Section title="Страница">
          <SegmentedControl
            size="sm"
            className="w-full [&>button]:flex-1"
            value={presetValue}
            onChange={(v) => {
              if (hasPdf) return;
              const preset = PAGE_PRESETS.find((p) => p.name === v);
              if (preset) patchSettings({ page: { ...preset } });
              else patchSettings({ page: { ...settings.page, name: 'Свой формат' } });
            }}
            options={[
              { value: 'A4', label: 'A4' },
              { value: 'A5', label: 'A5' },
              { value: 'B5', label: 'B5' },
              { value: 'custom', label: 'Свой' },
            ]}
          />
          {hasPdf ? (
            <p className="tnum mt-2 text-[12px] text-secondary">
              Размер задан PDF: {sourcePage?.width_mm.toFixed(1)} × {sourcePage?.height_mm.toFixed(1)} мм
            </p>
          ) : (
            <div className="mt-1 grid grid-cols-2 gap-x-3">
              <Slider
                label="Ширина"
                value={settings.page.width_mm}
                min={80}
                max={420}
                step={1}
                digits={0}
                onDragStart={beginTransient}
                onDragEnd={endTransient}
                onChange={(v) => update({ page: { ...settings.page, width_mm: v, name: 'Свой формат' } satisfies PageFormat })}
              />
              <Slider
                label="Высота"
                value={settings.page.height_mm}
                min={80}
                max={594}
                step={1}
                digits={0}
                onDragStart={beginTransient}
                onDragEnd={endTransient}
                onChange={(v) => update({ page: { ...settings.page, height_mm: v, name: 'Свой формат' } satisfies PageFormat })}
              />
            </div>
          )}
        </Section>

        {/* Safe zone */}
        <Section title="Безопасная зона плоттера">
          <Slider
            label="Отступ сверху под клипсу"
            value={settings.clip_top_mm}
            min={0}
            max={40}
            step={0.5}
            digits={1}
            onDragStart={beginTransient}
            onDragEnd={endTransient}
            onChange={(v) => update({ clip_top_mm: v })}
            hint="Рекомендуется 15–25 мм под металлический прижим"
          />
          <div className="grid grid-cols-2 gap-x-3">
            <Slider
              label="Слева"
              value={settings.margin_left_mm}
              min={0}
              max={30}
              step={0.5}
              digits={1}
              onDragStart={beginTransient}
              onDragEnd={endTransient}
              onChange={(v) => update({ margin_left_mm: v })}
            />
            <Slider
              label="Справа"
              value={settings.margin_right_mm}
              min={0}
              max={30}
              step={0.5}
              digits={1}
              onDragStart={beginTransient}
              onDragEnd={endTransient}
              onChange={(v) => update({ margin_right_mm: v })}
            />
          </div>
          <Slider
            label="Снизу"
            value={settings.margin_bottom_mm}
            min={0}
            max={30}
            step={0.5}
            digits={1}
            onDragStart={beginTransient}
            onDragEnd={endTransient}
            onChange={(v) => update({ margin_bottom_mm: v })}
          />
        </Section>

        {/* Baseline Gravity */}
        <Section title="Посадка на строку">
          <Toggle
            id="toggle-snap"
            label="Прижать к строчке"
            checked={settings.snap_to_baseline}
            onChange={(v) => patchSettings({ snap_to_baseline: v })}
          />
          <Slider
            label="Отступ от нижней линии"
            value={settings.baseline_offset_mm}
            min={-0.5}
            max={2.0}
            step={0.05}
            digits={2}
            signed
            disabled={!settings.snap_to_baseline}
            onDragStart={beginTransient}
            onDragEnd={endTransient}
            onChange={(v) => update({ baseline_offset_mm: v })}
            hint="По умолчанию +0,15 мм: хвосты р, у, д, ц, щ, ф уходят ниже линии"
          />
          <Slider
            label="Живой дрейф строки"
            value={settings.baseline_jitter_mm}
            min={0}
            max={0.4}
            step={0.02}
            digits={2}
            unit="±мм"
            disabled={!settings.snap_to_baseline}
            onDragStart={beginTransient}
            onDragEnd={endTransient}
            onChange={(v) => update({ baseline_jitter_mm: v })}
          />
          <div className="mt-1.5">
            <Toggle
              id="toggle-autofit"
              label="Автоподбор высоты"
              description="Защита от слипания строк при шаге 5,68 мм"
              checked={settings.auto_fit_line_height}
              onChange={(v) => patchSettings({ auto_fit_line_height: v })}
            />
          </div>
          <BaselinePreview />
        </Section>

        {/* Ink */}
        <Section title="Чернила (превью)">
          <div className="grid grid-cols-2 gap-1.5">
            {Object.values(INK_PRESETS).map((ink) => {
              const active = settings.ink_preset === ink.id;
              return (
                <button
                  key={ink.id}
                  type="button"
                  onClick={() => patchSettings({ ink_preset: ink.id as InkPreset })}
                  className={cn(
                    'flex items-center gap-2 rounded-control border px-2.5 py-2 text-left transition-all',
                    active ? 'border-accent bg-accent-soft/60' : 'border-hairline hover:bg-[var(--bg-hover)]',
                  )}
                >
                  <span
                    className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full"
                    style={{ backgroundColor: ink.color }}
                  >
                    {active && <Check size={10} strokeWidth={3} className="text-white" />}
                  </span>
                  <span className="truncate text-[12px] text-primary">{ink.shortLabel}</span>
                </button>
              );
            })}
          </div>
          <p className="mt-2 text-[11px] leading-snug text-tertiary">
            Цвет и толщина влияют только на экранное превью и PDF/SVG — плоттер пишет установленной ручкой.
          </p>
        </Section>
      </div>
    </aside>
  );
}
