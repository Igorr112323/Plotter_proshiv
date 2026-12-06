import { Check, Fingerprint, RefreshCw, Trash2 } from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import { useHandwritingStore } from '../../store/useHandwritingStore';
import { PAGE_PRESETS } from '../../lib/units';
import { INK_PRESETS, PEN_PRESETS } from '../../lib/ink';
import type { InkPreset, PageFormat, PenPresetId } from '../../lib/types';
import { Slider } from '../ui/Slider';
import { SegmentedControl } from '../ui/SegmentedControl';
import { AnalysisInfoSection, SelectedBlockSection } from './AnalysisSections';
import { GravityInspector } from './GravityInspector';
import { cn } from '../../lib/utils';

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-b border-hairline px-4 py-3.5 last:border-b-0">
      <h2 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">{title}</h2>
      {children}
    </section>
  );
}

export function Inspector() {
  const settings = useAppStore((s) => s.settings);
  const penUnlocked = useAppStore((s) => s.penUnlocked);
  const docInk = useHandwritingStore((s) => s.state);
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

        {/* Baseline Gravity — unified Stage 4 config */}
        <Section title="Посадка на строку (Gravity)">
          <GravityInspector />
        </Section>

        {/* Pen tip + Ink */}
        <Section title="Перо и чернила">
          <label className="flex items-center gap-2 text-[11px] text-secondary">
            <input type="checkbox" checked={penUnlocked} onChange={(e) => useAppStore.setState({ penUnlocked: e.target.checked })} />
            Разблокировать перо
          </label>
          {!penUnlocked && <p className="mt-2 text-[11px] text-secondary">Ручка как в PDF: {(docInk?.pen_width_mm ?? 0.21).toFixed(2)} мм · {docInk?.ink_color ?? '#2A469F'}</p>}
          {penUnlocked && <>
          <PenTipRow />
          <div className="grid grid-cols-2 gap-1.5">
            {Object.values(INK_PRESETS).map((ink) => {
              const active = settings.ink_preset === ink.id;
              return (
                <button
                  key={ink.id}
                  type="button"
                  onClick={() => { void patchSettings({ ink_preset: ink.id as InkPreset }); void patchDemo({ ink_color: ink.color }); }}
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
          </>}
          <p className="mt-2 text-[11px] leading-snug text-tertiary">
            Перо задаёт физическую толщину штриха (0,22–0,45 мм) для экрана и SVG; плоттер пишет установленной ручкой.
          </p>
        </Section>
      </div>
    </aside>
  );
}


function PenTipRow() {
  const draft = useHandwritingStore((s) => s.draft);
  const patchDemo = useHandwritingStore((s) => s.patchDemo);
  const opacity = useHandwritingStore((s) => s.state?.ink_opacity);
  const current = useHandwritingStore((s) => s.state?.pen_preset) ?? 'pdf_ballpoint';
  return (
    <>
      <div className="mb-2 grid grid-cols-4 gap-1" data-testid="inspector-pen-presets">
        {(Object.keys(PEN_PRESETS) as PenPresetId[]).map((id) => {
          const active = current === id;
          return (
            <button
              key={id}
              type="button"
              disabled={!draft || draft.is_locked}
              onClick={() => void patchDemo({ pen_preset: id })}
              className={cn(
                'rounded-[7px] border px-1 py-1 text-center transition-colors disabled:opacity-50',
                active
                  ? 'border-accent bg-accent-soft/70 text-primary'
                  : 'border-hairline text-secondary hover:bg-[var(--bg-hover)]',
              )}
            >
              <div className="text-[10.5px] font-medium leading-tight">{PEN_PRESETS[id].label_ru}</div>
              <div className="tnum text-[10px] opacity-75">{PEN_PRESETS[id].pen_width_mm.toFixed(2)}</div>
            </button>
          );
        })}
      </div>
      <Slider
        label="Плотность чернил"
        value={Math.round((opacity ?? PEN_PRESETS[current].ink_opacity) * 100)}
        min={30}
        max={100}
        step={1}
        digits={0}
        unit="%"
        onChange={(v) => void patchDemo({ ink_opacity: Number((v / 100).toFixed(2)) })}
      />
    </>
  );
}
