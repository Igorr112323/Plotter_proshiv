import {
  AlertTriangle,
  Eraser,
  FilePenLine,
  Image as ImageIcon,
  Loader2,
  RefreshCw,
  Route,
  ScanLine,
  ScanText,
  X,
} from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import { blockNeedsReview, usePipelineStore } from '../../store/usePipelineStore';
import {
  ANALYSIS_MODE_META,
  BLOCK_KIND_META,
  REGISTRATION_METHOD_LABEL,
  blockStrokeLengthMm,
} from '../../lib/blockMeta';
import { Toggle } from '../ui/Toggle';
import { PipelineBlockEditor } from './PipelineBlockEditor';
import { formatMm } from '../../lib/units';

export function SelectedBlockSection() {
  const analysis = useAppStore((s) => s.analysis);
  const activePage = useAppStore((s) => s.activePage);
  const selectedBlockId = useAppStore((s) => s.selectedBlockId);
  const selectBlock = useAppStore((s) => s.selectBlock);
  const excludeBlock = useAppStore((s) => s.excludeBlock);
  const analyzing = useAppStore((s) => s.analyzing);
  const pipelinePage = usePipelineStore((s) => s.page);

  const page = analysis?.pages[activePage] ?? analysis?.pages[0];
  const block = page?.blocks.find((b) => b.id === selectedBlockId);
  const pipeBlock =
    pipelinePage && pipelinePage.page_index === activePage
      ? pipelinePage.blocks.find((b) => b.id === selectedBlockId)
      : undefined;

  if (pipeBlock) {
    const meta = BLOCK_KIND_META[pipeBlock.kind];
    const [x0, y0, x1, y1] = pipeBlock.bbox_mm;
    const hasWarning = pipeBlock.overflow_warning || pipeBlock.collision_warning;
    return (
      <section data-testid="selected-block-panel" className="border-b border-hairline px-4 py-3.5">
        <div className="mb-2 flex items-center justify-between">
          <span
            className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11.5px] font-medium text-white"
            style={{ background: meta.color }}
          >
            {meta.label}
            {pipeBlock.row_in_section !== null && pipeBlock.kind === 'lined_text'
              ? ` · ${pipeBlock.row_in_section + 1}`
              : ''}
          </span>
          <div className="flex items-center gap-1">
            {hasWarning && <AlertTriangle size={14} className="text-warning" aria-label="Есть предупреждение" />}
            <button
              type="button"
              aria-label="Снять выделение"
              onClick={() => selectBlock(null)}
              className="rounded p-0.5 text-secondary hover:bg-[var(--bg-hover)] hover:text-primary"
            >
              <X size={14} strokeWidth={1.8} />
            </button>
          </div>
        </div>
        <p className="tnum text-[11.5px] text-secondary">
          X {formatMm(x0, 1)}, Y {formatMm(y0, 1)} мм · {formatMm(x1 - x0, 1)} × {formatMm(y1 - y0, 1)} мм
          {pipeBlock.ink_area_mm2 <= 0 && ' · пустая строка раздела'}
        </p>
        <PipelineBlockEditor block={pipeBlock} />
        {block && (
          <button
            type="button"
            disabled={analyzing}
            onClick={() => void excludeBlock(block.id)}
            className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-control border border-hairline bg-surface py-1.5 text-[12px] font-medium text-secondary transition-colors hover:border-danger/30 hover:bg-danger/5 hover:text-danger disabled:opacity-50"
          >
            <Eraser size={13} strokeWidth={1.7} />
            Исключить этот блок как лишний
          </button>
        )}
      </section>
    );
  }

  if (!page || !block) return null;

  const meta = BLOCK_KIND_META[block.kind];
  const [x0, y0, x1, y1] = block.bbox_mm;
  const targetLine = block.line_id ? page.lines.find((ln) => ln.id === block.line_id) : null;
  const totalPoints = block.strokes_mm.reduce((acc, p) => acc + p.length, 0);

  return (
    <section data-testid="selected-block-panel" className="border-b border-hairline px-4 py-3.5">
      <div className="mb-2 flex items-center justify-between">
        <span
          className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11.5px] font-medium text-white"
          style={{ background: meta.color }}
        >
          {meta.label}
        </span>
        <button
          type="button"
          aria-label="Снять выделение"
          onClick={() => selectBlock(null)}
          className="rounded p-0.5 text-secondary hover:bg-[var(--bg-hover)] hover:text-primary"
        >
          <X size={14} strokeWidth={1.8} />
        </button>
      </div>
      <p className="mb-2.5 text-[11.5px] leading-snug text-secondary">{meta.description}</p>

      <dl className="space-y-1.5 text-[12px]">
        <div className="flex justify-between gap-2">
          <dt className="text-secondary">Позиция (X, Y)</dt>
          <dd className="tnum text-primary">
            {formatMm(x0, 1)}, {formatMm(y0, 1)} мм
          </dd>
        </div>
        <div className="flex justify-between gap-2">
          <dt className="text-secondary">Ширина × высота</dt>
          <dd className="tnum text-primary">
            {formatMm(x1 - x0, 1)} × {formatMm(y1 - y0, 1)} мм
          </dd>
        </div>
        {targetLine && (
          <div className="flex justify-between gap-2">
            <dt className="text-secondary">Печатная строка</dt>
            <dd className="tnum text-primary">y = {formatMm(targetLine.y_bottom_mm, 2)} мм</dd>
          </div>
        )}
        {block.kind === 'lined_text' && block.float_above_baseline_mm !== null && (
          <div className="mt-1 rounded-[9px] border border-warning/25 bg-warning/10 px-2.5 py-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[12px] text-primary">Зависание над строкой</span>
              <span className="tnum text-[12.5px] font-semibold text-warning">
                +{formatMm(block.float_above_baseline_mm, 2)} мм
              </span>
            </div>
            <p className="mt-0.5 text-[11px] leading-snug text-secondary">
              X-baseline определяется модой нижнего профиля без выносных (р, у, д, ф). При пересборке текст сядет на{' '}
              {formatMm(targetLine?.y_bottom_mm ?? y1, 2)} мм.
            </p>
          </div>
        )}
        {block.kind === 'table_text' && (
          <div className="flex justify-between gap-2">
            <dt className="text-secondary">Строк текста в ячейке</dt>
            <dd className="tnum text-primary">{block.lines.length}</dd>
          </div>
        )}
        {block.kind === 'callout_drawing' && (
          <>
            <div className="flex justify-between gap-2">
              <dt className="text-secondary">Полилиний / точек RDP</dt>
              <dd className="tnum text-primary">
                {block.strokes_mm.length} / {totalPoints}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-secondary">Длина центролинии</dt>
              <dd className="tnum text-primary">{formatMm(blockStrokeLengthMm(block), 1)} мм</dd>
            </div>
          </>
        )}
        <div className="flex justify-between gap-2">
          <dt className="text-secondary">Площадь чернил</dt>
          <dd className="tnum text-primary">{formatMm(block.ink_area_mm2, 1)} мм²</dd>
        </div>
      </dl>

      <button
        type="button"
        disabled={analyzing}
        onClick={() => void excludeBlock(block.id)}
        className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-control border border-hairline bg-surface py-1.5 text-[12px] font-medium text-secondary transition-colors hover:border-danger/30 hover:bg-danger/5 hover:text-danger disabled:opacity-50"
      >
        <Eraser size={13} strokeWidth={1.7} />
        Исключить этот блок как лишний
      </button>
    </section>
  );
}

export function AnalysisInfoSection() {
  const analysis = useAppStore((s) => s.analysis);
  const activePage = useAppStore((s) => s.activePage);
  const analyzing = useAppStore((s) => s.analyzing);
  const runAnalysis = useAppStore((s) => s.runAnalysis);
  const setOverlayOpen = useAppStore((s) => s.setOverlayOpen);
  const exclusions = useAppStore((s) => s.exclusions);
  const clearExclusions = useAppStore((s) => s.clearExclusions);
  const showVectorCallouts = useAppStore((s) => s.showVectorCallouts);
  const setShowVectorCallouts = useAppStore((s) => s.setShowVectorCallouts);
  const blank = useAppStore((s) => s.blank);
  const filled = useAppStore((s) => s.filled);
  const pipelinePage = usePipelineStore((s) => s.page);
  const pipelineLoading = usePipelineStore((s) => s.loading);
  const runningOcr = usePipelineStore((s) => s.runningOcr);
  const runOcr = usePipelineStore((s) => s.runOcr);
  const cancelOcr = usePipelineStore((s) => s.cancelOcr);
  const setProofreadOpen = usePipelineStore((s) => s.setProofreadOpen);
  const proofreadOpen = usePipelineStore((s) => s.proofreadOpen);
  const ocrProvider = usePipelineStore((s) => s.ocrSettings?.provider ?? 'manual_edit');

  if (!analysis) {
    if (!blank && !filled) return null;
    return (
      <section className="border-b border-hairline px-4 py-3.5">
        <h2 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">Анализ PDF</h2>
        <button
          type="button"
          disabled={analyzing}
          onClick={() => void runAnalysis({ openEditor: false })}
          className="inline-flex w-full items-center justify-center gap-1.5 rounded-control bg-accent py-2 text-[12.5px] font-medium text-white transition-colors hover:bg-accent-hover disabled:opacity-60"
        >
          {analyzing ? (
            <Loader2 size={14} strokeWidth={1.8} className="animate-spin-slow" />
          ) : (
            <ScanLine size={14} strokeWidth={1.8} />
          )}
          {analyzing ? 'Анализируем…' : 'Распознать строки и рукопись'}
        </button>
      </section>
    );
  }

  const page = analysis.pages[activePage] ?? analysis.pages[0];
  const reg = page.registration;
  const ink = page.segmentation.ink_rgb;
  const sum = analysis.summary;

  return (
    <section data-testid="analysis-info-panel" className="border-b border-hairline px-4 py-3.5">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">Анализ PDF</h2>
        <span className="tnum text-[11px] text-tertiary">{(analysis.elapsed_ms / 1000).toFixed(2)} с</span>
      </div>

      <div className="rounded-[10px] border border-hairline bg-app/50 p-2.5 text-[12px]">
        <p className="font-medium text-primary">{ANALYSIS_MODE_META[analysis.mode].label}</p>
        <div className="mt-2 grid grid-cols-2 gap-1.5 text-[11.5px]">
          <div className="rounded-[7px] bg-surface px-2 py-1">
            <span className="text-secondary">Линейки: </span>
            <span className="tnum font-medium text-primary">{sum.writing_lines}</span>
          </div>
          <div className="rounded-[7px] bg-surface px-2 py-1">
            <span className="text-secondary">Шаг: </span>
            <span className="tnum font-medium text-primary">
              {sum.dominant_line_step_mm ? `${formatMm(sum.dominant_line_step_mm, 2)} мм` : '—'}
            </span>
          </div>
          <div className="rounded-[7px] bg-surface px-2 py-1">
            <span className="text-secondary">Таблиц: </span>
            <span className="tnum font-medium text-primary">{sum.tables}</span>
          </div>
          <div className="rounded-[7px] bg-surface px-2 py-1">
            <span className="text-secondary">Блоков: </span>
            <span className="tnum font-medium text-primary">{sum.total_blocks}</span>
          </div>
        </div>

        {reg && (
          <div className="mt-2 border-t border-hairline pt-2 text-[11.5px]">
            <div className="flex justify-between">
              <span className="text-secondary">Совмещение</span>
              <span className="text-primary">{REGISTRATION_METHOD_LABEL[reg.method] ?? reg.method}</span>
            </div>
            {reg.applied && (
              <div className="tnum mt-0.5 text-secondary">
                ΔX {formatMm(reg.dx_mm, 2)} · ΔY {formatMm(reg.dy_mm, 2)} мм · {formatMm(reg.rotation_deg, 2)}°
              </div>
            )}
            <div className="tnum mt-0.5 text-tertiary">
              Корреляция краёв: {reg.correlation_before.toFixed(2)} → {reg.correlation_after.toFixed(2)}
            </div>
          </div>
        )}

        {ink && (
          <div className="mt-2 flex items-center justify-between border-t border-hairline pt-2 text-[11.5px]">
            <span className="text-secondary">Чернила оригинала</span>
            <span className="tnum inline-flex items-center gap-1.5 text-primary">
              <span
                className="h-3 w-3 rounded-full border border-black/10"
                style={{ background: `rgb(${ink[0]},${ink[1]},${ink[2]})` }}
              />
              {ink[0]}, {ink[1]}, {ink[2]}
            </span>
          </div>
        )}
      </div>

      <div className="mt-2.5">
        <Toggle
          id="toggle-vector-callouts"
          label="Векторные выноски на бланке"
          description={`Однолинейные центролинии (${sum.vectorized_polylines} полилиний)`}
          checked={showVectorCallouts}
          onChange={setShowVectorCallouts}
        />
      </div>

      {pipelinePage && pipelinePage.page_index === activePage && (
        <div data-testid="pipeline-summary-card" className="mt-2 rounded-[10px] border border-accent/25 bg-accent-soft/30 p-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[12px] font-medium text-primary">Конвейер гравитации</span>
            {pipelineLoading ? (
              <Loader2 size={12} className="animate-spin-slow text-accent" />
            ) : (
              <span className="tnum text-[11px] text-secondary">{pipelinePage.blocks.length} блок.</span>
            )}
          </div>
          <div className="tnum mt-1 flex flex-wrap gap-x-2.5 gap-y-0.5 text-[11px] text-secondary">
            <span>Проверить: {pipelinePage.blocks.filter(blockNeedsReview).length}</span>
            <span>Правки: {pipelinePage.blocks.filter((b) => b.is_user_edited).length}</span>
            <span className={pipelinePage.blocks.some((b) => b.overflow_warning || b.collision_warning) ? 'font-medium text-warning' : 'text-success'}>
              ⚠ {pipelinePage.blocks.filter((b) => b.overflow_warning || b.collision_warning).length}
            </span>
          </div>
          <div className="mt-2 grid grid-cols-2 gap-1.5">
            {runningOcr ? (
              <button
                type="button"
                onClick={() => void cancelOcr()}
                className="inline-flex items-center justify-center gap-1.5 rounded-control border border-danger/30 bg-danger/5 py-1.5 text-[12px] font-medium text-danger"
              >
                Отмена OCR
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void runOcr()}
                className="inline-flex items-center justify-center gap-1.5 rounded-control bg-accent py-1.5 text-[12px] font-medium text-white hover:bg-accent-hover"
              >
                <ScanText size={13} strokeWidth={1.8} />
                {ocrProvider === 'direct_vectorize' ? 'Векторизовать' : 'OCR страницы'}
              </button>
            )}
            <button
              type="button"
              onClick={() => setProofreadOpen(!proofreadOpen)}
              className="inline-flex items-center justify-center gap-1.5 rounded-control border border-hairline bg-surface py-1.5 text-[12px] font-medium text-primary hover:bg-[var(--bg-hover)]"
            >
              <FilePenLine size={13} strokeWidth={1.8} />
              {proofreadOpen ? 'Скрыть вычитку' : 'Вычитка'}
            </button>
          </div>
        </div>
      )}

      <div className="mt-2 grid grid-cols-2 gap-1.5">
        <button
          type="button"
          onClick={() => setOverlayOpen(true)}
          disabled={!page.artifacts.overlay}
          className="inline-flex items-center justify-center gap-1.5 rounded-control border border-hairline bg-surface py-1.5 text-[12px] font-medium text-primary hover:bg-[var(--bg-hover)] disabled:opacity-50"
        >
          <ImageIcon size={13} strokeWidth={1.7} />
          Оверлей
        </button>
        <button
          type="button"
          disabled={analyzing}
          onClick={() => void runAnalysis({ openEditor: false })}
          className="inline-flex items-center justify-center gap-1.5 rounded-control border border-hairline bg-surface py-1.5 text-[12px] font-medium text-primary hover:bg-[var(--bg-hover)] disabled:opacity-50"
        >
          {analyzing ? (
            <Loader2 size={13} strokeWidth={1.7} className="animate-spin-slow" />
          ) : (
            <RefreshCw size={13} strokeWidth={1.7} />
          )}
          Обновить
        </button>
      </div>
      {exclusions.length > 0 && (
        <button
          type="button"
          disabled={analyzing}
          onClick={() => void clearExclusions()}
          className="mt-1.5 inline-flex w-full items-center justify-center gap-1.5 rounded-control py-1 text-[11.5px] text-danger hover:bg-danger/5"
        >
          <Route size={12} strokeWidth={1.7} />
          Сбросить исключения ({exclusions.length})
        </button>
      )}
    </section>
  );
}
