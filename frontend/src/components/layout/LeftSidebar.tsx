import {
  Eye,
  EyeOff,
  FileText,
  Grid3X3,
  Layers,
  MoveUpRight,
  PenLine,
  Route,
  ScanLine,
  ShieldAlert,
  SquareDashedMousePointer,
} from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import { useHandwritingStore } from '../../store/useHandwritingStore';
import { usePipelineStore } from '../../store/usePipelineStore';
import type { LayerId } from '../../lib/types';
import { BLOCK_KIND_META, BLOCK_KIND_ORDER } from '../../lib/blockMeta';
import { cn } from '../../lib/utils';

const LAYER_META: Array<{ id: LayerId; label: string; icon: typeof Layers; tint?: string }> = [
  { id: 'blank', label: 'Пустой бланк PDF', icon: FileText },
  { id: 'original', label: 'Исходный PDF (выровн.)', icon: FileText },
  { id: 'inkMask', label: 'Маска чернил', icon: ScanLine, tint: 'text-[#1E3F99] dark:text-[#6E8EFF]' },
  { id: 'guides', label: 'Строки и ячейки', icon: Grid3X3, tint: 'text-accent' },
  { id: 'blocks', label: 'Рамки блоков', icon: SquareDashedMousePointer, tint: 'text-[#AF52DE]' },
  { id: 'safeZone', label: 'Зона клипсы', icon: ShieldAlert, tint: 'text-warning' },
  { id: 'handwriting', label: 'Рукописный слой', icon: PenLine, tint: 'text-[#1E3F99] dark:text-[#6E8EFF]' },
  { id: 'trajectory', label: 'Траектории Pen Up', icon: Route },
];

export function LeftSidebar() {
  const blank = useAppStore((s) => s.blank);
  const filled = useAppStore((s) => s.filled);
  const activePage = useAppStore((s) => s.activePage);
  const setActivePage = useAppStore((s) => s.setActivePage);
  const analysis = useAppStore((s) => s.analysis);
  const selectedBlockId = useAppStore((s) => s.selectedBlockId);
  const selectBlock = useAppStore((s) => s.selectBlock);
  const runAnalysis = useAppStore((s) => s.runAnalysis);
  const analyzing = useAppStore((s) => s.analyzing);
  const layers = useAppStore((s) => s.layers);
  const toggleLayer = useAppStore((s) => s.toggleLayer);
  const setLayerOpacity = useAppStore((s) => s.setLayerOpacity);
  const strokes = useAppStore((s) => s.strokes);
  const clearStrokes = useAppStore((s) => s.clearStrokes);
  const setActiveTab = useAppStore((s) => s.setActiveTab);
  const pageName = useAppStore((s) => s.settings.page.name);

  const analysisPage = analysis?.pages[activePage] ?? analysis?.pages[0] ?? null;
  const pageCount = Math.max(blank?.page_count ?? 0, filled?.page_count ?? 0, analysis?.pages.length ?? 0, 1);
  const activeStrokes = strokes.filter((s) => s.pageIndex === activePage).length;
  const demoStrokeCount = useHandwritingStore((s) =>
    s.state?.demo_enabled && s.sheetPreview?.page_index === activePage
      ? s.sheetPreview.strokes_mm.length
      : 0,
  );
  const pipelinePage = usePipelineStore((s) => s.page);
  const usePipelineFlag = useHandwritingStore((s) => s.state?.use_pipeline ?? false);
  const demoEnabled = useHandwritingStore((s) => s.state?.demo_enabled ?? false);
  const activePipeline =
    usePipelineFlag && !demoEnabled && pipelinePage?.page_index === activePage ? pipelinePage : null;
  const hasCallouts =
    (analysisPage?.blocks.some((b) => b.kind === 'callout_drawing') ?? false) ||
    strokes.length > 0 ||
    demoStrokeCount > 0;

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
                  onClick={() => {
                    setActivePage(i);
                    selectBlock(null);
                  }}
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

        {(blank || filled) && (
          <section className="border-b border-hairline px-3 py-3">
            <h2 className="mb-2 px-1 text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">Документы</h2>
            <div className="space-y-1.5">
              {[
                { label: 'Бланк', doc: blank },
                { label: 'Заполненный', doc: filled },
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
                (id === 'blank' && !blank) ||
                (id === 'original' && !filled) ||
                (id === 'inkMask' && !analysisPage?.artifacts.mask) ||
                (id === 'guides' && !analysisPage) ||
                (id === 'blocks' && !analysisPage) ||
                (id === 'trajectory' && !hasCallouts);
              return (
                <div key={id} className="rounded-[8px] px-1 py-1 hover:bg-[var(--bg-hover)]">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      aria-label={`${layer.visible ? 'Скрыть' : 'Показать'} слой ${label}`}
                      onClick={() => toggleLayer(id)}
                      className={cn(
                        'shrink-0 rounded p-0.5',
                        layer.visible ? 'text-secondary hover:text-primary' : 'text-tertiary',
                      )}
                    >
                      {layer.visible ? <Eye size={14} strokeWidth={1.7} /> : <EyeOff size={14} strokeWidth={1.7} />}
                    </button>
                    <Icon
                      size={13.5}
                      strokeWidth={1.7}
                      className={cn('shrink-0', layer.visible ? tint ?? 'text-secondary' : 'text-tertiary')}
                    />
                    <span className={cn('truncate text-[12px]', layer.visible ? 'text-primary' : 'text-tertiary')}>
                      {label}
                    </span>
                  </div>
                  {layer.visible && !emptyAsset && id !== 'safeZone' && id !== 'handwriting' && (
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

        {/* Classified blocks */}
        <section className="px-3 py-3">
          <div className="mb-2 flex items-center justify-between px-1">
            <h2 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">
              Блоки на странице
            </h2>
            {(activePipeline || analysisPage) && (
              <span className="tnum text-[11px] text-tertiary">
                {(activePipeline ?? analysisPage)?.blocks.length}
              </span>
            )}
          </div>

          {activePipeline ? (
            <div className="space-y-2.5">
              {BLOCK_KIND_ORDER.map((kind) => {
                const items = activePipeline.blocks.filter((b) => b.kind === kind);
                if (items.length === 0) return null;
                const meta = BLOCK_KIND_META[kind];
                return (
                  <div key={kind}>
                    <div className="mb-1 flex items-center gap-1.5 px-1">
                      <span className="h-2 w-2 rounded-full" style={{ background: meta.color }} />
                      <span className="flex-1 text-[11.5px] font-medium text-primary">{meta.plural}</span>
                      <span className="tnum text-[11px] text-secondary">{items.length}</span>
                    </div>
                    <div className="space-y-0.5">
                      {items.map((blk, idx) => {
                        const active = blk.id === selectedBlockId;
                        const warn = blk.overflow_warning || blk.collision_warning;
                        const label =
                          kind === 'lined_text'
                            ? `Строка ${(blk.row_in_section ?? idx) + 1}${blk.ink_area_mm2 <= 0 ? ' · пустая' : ''}`
                            : kind === 'table_text'
                              ? `${blk.column_in_cell === 0 ? 'Левая' : 'Правая'} ячейка`
                              : kind === 'short_label'
                                ? `${blk.label_role === 'legend' ? 'Легенда' : 'Схема'}${blk.text ? ` «${blk.text}»` : ''}`
                                : `Выноска ${idx + 1}`;
                        const modeTag =
                          blk.source_mode === 'vectorize'
                            ? 'ориг.'
                            : blk.source_mode === 'skip'
                              ? 'скрыт'
                              : blk.is_user_edited
                                ? 'правка'
                                : '';
                        return (
                          <button
                            key={blk.id}
                            type="button"
                            onClick={() => selectBlock(active ? null : blk.id)}
                            className={cn(
                              'flex w-full items-center gap-1 rounded-[7px] px-2 py-1 text-left text-[11.5px] transition-colors',
                              active
                                ? 'bg-accent-soft font-medium text-accent'
                                : warn
                                  ? 'text-warning hover:bg-warning/10'
                                  : 'text-secondary hover:bg-[var(--bg-hover)] hover:text-primary',
                            )}
                          >
                            <span className="min-w-0 flex-1 truncate">{label}</span>
                            {warn && <span className="shrink-0 text-[10px]">⚠</span>}
                            {modeTag && (
                              <span className="shrink-0 text-[10px] text-tertiary">{modeTag}</span>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : analysisPage ? (
            <div className="space-y-2.5">
              {BLOCK_KIND_ORDER.map((kind) => {
                const items = analysisPage.blocks.filter((b) => b.kind === kind);
                if (items.length === 0) return null;
                const meta = BLOCK_KIND_META[kind];
                return (
                  <div key={kind}>
                    <div className="mb-1 flex items-center gap-1.5 px-1">
                      <span className="h-2 w-2 rounded-full" style={{ background: meta.color }} />
                      <span className="flex-1 text-[11.5px] font-medium text-primary">{meta.plural}</span>
                      <span className="tnum text-[11px] text-secondary">{items.length}</span>
                    </div>
                    <div className="space-y-0.5">
                      {items.map((blk, idx) => {
                        const active = blk.id === selectedBlockId;
                        const label =
                          kind === 'lined_text'
                            ? `Строка ${idx + 1} · y ${blk.bbox_mm[3].toFixed(1)} мм`
                            : kind === 'table_text'
                              ? `${blk.cell_id?.includes('c0') ? 'Левая' : 'Правая'} ячейка · ${blk.lines.length} стр.`
                              : kind === 'short_label'
                                ? `Метка · x ${blk.bbox_mm[0].toFixed(0)}, y ${blk.bbox_mm[1].toFixed(0)}`
                                : `Выноска ${idx + 1} · ${blk.strokes_mm.length} полил.`;
                        return (
                          <button
                            key={blk.id}
                            type="button"
                            onClick={() => selectBlock(active ? null : blk.id)}
                            className={cn(
                              'w-full truncate rounded-[7px] px-2 py-1 text-left text-[11.5px] transition-colors',
                              active
                                ? 'bg-accent-soft font-medium text-accent'
                                : 'text-secondary hover:bg-[var(--bg-hover)] hover:text-primary',
                            )}
                          >
                            {label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="rounded-[10px] border border-hairline bg-app/50 p-2.5">
              <p className="text-[11.5px] leading-snug text-secondary">
                {blank || filled
                  ? 'Запустите анализ, чтобы увидеть строки, ячейки таблицы и 4 типа рукописных блоков.'
                  : 'Загрузите PDF или откройте демо «Косилка КРН-2.1».'}
              </p>
              {(blank || filled) && (
                <button
                  type="button"
                  disabled={analyzing}
                  onClick={() => void runAnalysis({ openEditor: false })}
                  className="mt-2 inline-flex w-full items-center justify-center gap-1.5 rounded-[8px] bg-accent px-2.5 py-1.5 text-[12px] font-medium text-white hover:bg-accent-hover disabled:opacity-60"
                >
                  <ScanLine size={13} strokeWidth={1.8} />
                  {analyzing ? 'Анализ…' : 'Анализировать PDF'}
                </button>
              )}
            </div>
          )}

          {activeStrokes > 0 && (
            <div className="mt-3 flex items-center justify-between rounded-[8px] border border-hairline px-2 py-1.5">
              <div className="flex items-center gap-1.5 text-[12px] text-primary">
                <MoveUpRight size={13} strokeWidth={1.7} className="text-accent" />
                <span>Свои стрелки</span>
              </div>
              <button
                type="button"
                onClick={clearStrokes}
                className="tnum text-[11.5px] text-secondary hover:text-danger"
                title="Удалить добавленные вручную стрелки"
              >
                {activeStrokes} · очистить
              </button>
            </div>
          )}
        </section>
      </div>
    </aside>
  );
}
