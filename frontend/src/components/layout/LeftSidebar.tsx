import {
  Eye,
  EyeOff,
  FileText,
  Grid3X3,
  Layers,
  MoveUpRight,
  PenLine,
  Route,
  Ruler,
  ShieldAlert,
} from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import type { LayerId } from '../../lib/types';
import { cn } from '../../lib/utils';

const LAYER_META: Array<{ id: LayerId; label: string; icon: typeof Layers; tint?: string }> = [
  { id: 'blank', label: 'Пустой бланк PDF', icon: FileText },
  { id: 'original', label: 'Исходный PDF', icon: FileText },
  { id: 'guides', label: 'Строки и ячейки', icon: Grid3X3, tint: 'text-accent' },
  { id: 'safeZone', label: 'Зона клипсы', icon: ShieldAlert, tint: 'text-warning' },
  { id: 'handwriting', label: 'Рукописный слой', icon: PenLine, tint: 'text-[#1E3F99] dark:text-[#6E8EFF]' },
  { id: 'trajectory', label: 'Траектории Pen Up', icon: Route },
];

export function LeftSidebar() {
  const blank = useAppStore((s) => s.blank);
  const filled = useAppStore((s) => s.filled);
  const activePage = useAppStore((s) => s.activePage);
  const setActivePage = useAppStore((s) => s.setActivePage);
  const layers = useAppStore((s) => s.layers);
  const toggleLayer = useAppStore((s) => s.toggleLayer);
  const setLayerOpacity = useAppStore((s) => s.setLayerOpacity);
  const strokes = useAppStore((s) => s.strokes);
  const clearStrokes = useAppStore((s) => s.clearStrokes);
  const setActiveTab = useAppStore((s) => s.setActiveTab);
  const pageName = useAppStore((s) => s.settings.page.name);

  const pageCount = Math.max(blank?.page_count ?? 0, filled?.page_count ?? 0, 1);
  const activeStrokes = strokes.filter((s) => s.pageIndex === activePage).length;

  return (
    <aside className="flex w-[220px] shrink-0 flex-col border-r border-hairline bg-surface">
      <div className="flex-1 overflow-y-auto">
        {/* Pages */}
        <section className="border-b border-hairline px-3 pb-3 pt-3.5">
          <div className="mb-2 flex items-center justify-between px-1">
            <h2 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">Страницы</h2>
            <span className="tnum text-[11px] text-tertiary">{pageCount}</span>
          </div>
          <div className="grid grid-cols-2 gap-2">
            {Array.from({ length: pageCount }, (_, i) => {
              const preview = blank?.pages[i]?.preview_url ?? filled?.pages[i]?.preview_url;
              const active = i === activePage;
              return (
                <button
                  key={i}
                  type="button"
                  onClick={() => setActivePage(i)}
                  className={cn(
                    'group flex flex-col items-center gap-1 rounded-[10px] p-1.5 transition-colors',
                    active ? 'bg-accent-soft' : 'hover:bg-[var(--bg-hover)]',
                  )}
                >
                  <div
                    className={cn(
                      'relative flex aspect-[210/297] w-full items-center justify-center overflow-hidden rounded-[4px] border bg-white shadow-sm transition-all',
                      active ? 'border-accent ring-2 ring-accent/30' : 'border-hairline',
                    )}
                  >
                    {preview ? (
                      <img src={preview} alt={`Страница ${i + 1}`} className="h-full w-full object-cover object-top" />
                    ) : (
                      <span className="text-[9px] text-[#C7C7CC]">{pageName}</span>
                    )}
                  </div>
                  <span className={cn('tnum text-[11px]', active ? 'font-medium text-accent' : 'text-secondary')}>
                    {i + 1}
                  </span>
                </button>
              );
            })}
          </div>
        </section>

        {/* Loaded documents */}
        {(blank || filled) && (
          <section className="border-b border-hairline px-3 py-3">
            <h2 className="mb-2 px-1 text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">Документы</h2>
            <div className="space-y-1.5">
              {[
                { label: 'Бланк', doc: blank, ok: Boolean(blank) },
                { label: 'Заполненный', doc: filled, ok: Boolean(filled) },
              ].map(({ label, doc }) => (
                <button
                  key={label}
                  type="button"
                  onClick={() => setActiveTab('import')}
                  title={doc ? `${label}: ${doc.filename}` : `Добавить: ${label}`}
                  className="flex w-full items-center gap-2 rounded-[8px] px-1.5 py-1 text-left hover:bg-[var(--bg-hover)]"
                >
                  <span className={cn('h-1.5 w-1.5 shrink-0 rounded-full', doc ? 'bg-success' : 'bg-tertiary')} />
                  <span className="shrink-0 text-[11.5px] text-secondary">{label}</span>
                  <span className="truncate text-[11.5px] text-primary">{doc?.filename ?? '—'}</span>
                </button>
              ))}
            </div>
          </section>
        )}

        {/* Layers */}
        <section className="border-b border-hairline px-3 py-3">
          <div className="mb-2 flex items-center gap-1.5 px-1">
            <Layers size={12} strokeWidth={1.8} className="text-secondary" />
            <h2 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">Слои</h2>
          </div>
          <div className="space-y-0.5">
            {LAYER_META.map(({ id, label, icon: Icon, tint }) => {
              const layer = layers[id];
              const emptyAsset =
                (id === 'blank' && !blank) || (id === 'original' && !filled) || (id === 'trajectory' && strokes.length === 0);
              return (
                <div key={id} className="rounded-[8px] px-1 py-1 hover:bg-[var(--bg-hover)]">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      aria-label={`${layer.visible ? 'Скрыть' : 'Показать'} слой ${label}`}
                      onClick={() => toggleLayer(id)}
                      className={cn('shrink-0 rounded p-0.5', layer.visible ? 'text-secondary hover:text-primary' : 'text-tertiary')}
                    >
                      {layer.visible ? <Eye size={14} strokeWidth={1.7} /> : <EyeOff size={14} strokeWidth={1.7} />}
                    </button>
                    <Icon size={13.5} strokeWidth={1.7} className={cn('shrink-0', layer.visible ? tint ?? 'text-secondary' : 'text-tertiary')} />
                    <span className={cn('truncate text-[12px]', layer.visible ? 'text-primary' : 'text-tertiary')}>{label}</span>
                  </div>
                  {layer.visible && !emptyAsset && (
                    <div className="flex items-center gap-2 pl-6 pr-1 pt-0.5">
                      <input
                        type="range"
                        aria-label={`Прозрачность: ${label}`}
                        min={0}
                        max={1}
                        step={0.05}
                        value={layer.opacity}
                        onChange={(e) => setLayerOpacity(id, Number(e.target.value))}
                        className="mac-slider"
                        style={{ '--fill': `${layer.opacity * 100}%` } as React.CSSProperties}
                      />
                      <span className="tnum w-8 shrink-0 text-right text-[10.5px] text-tertiary">
                        {Math.round(layer.opacity * 100)}%
                      </span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>

        {/* Blocks */}
        <section className="px-3 py-3">
          <div className="mb-2 flex items-center justify-between px-1">
            <div className="flex items-center gap-1.5">
              <Ruler size={12} strokeWidth={1.8} className="text-secondary" />
              <h2 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">Элементы</h2>
            </div>
            {activeStrokes > 0 && (
              <button
                type="button"
                onClick={clearStrokes}
                className="text-[11px] text-secondary transition-colors hover:text-danger"
              >
                Очистить
              </button>
            )}
          </div>
          {activeStrokes > 0 ? (
            <div className="space-y-1">
              <div className="flex items-center gap-2 rounded-[8px] border border-hairline px-2 py-1.5">
                <MoveUpRight size={13} strokeWidth={1.7} className="text-accent" />
                <span className="flex-1 text-[12px] text-primary">Выносные линии</span>
                <span className="tnum text-[11.5px] text-secondary">{activeStrokes}</span>
              </div>
            </div>
          ) : (
            <p className="px-1 text-[11.5px] leading-snug text-tertiary">
              Текстовые блоки появятся после анализа PDF (Этап 2). Нажмите «A», чтобы добавить выносную линию.
            </p>
          )}
        </section>
      </div>
    </aside>
  );
}
