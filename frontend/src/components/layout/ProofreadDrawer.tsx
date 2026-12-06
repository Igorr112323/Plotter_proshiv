import { useState } from 'react';
import {
  AlertTriangle,
  Check,
  FilePenLine,
  Loader2,
  Lock,
  RefreshCw,
  RotateCcw,
  ScanText,
  Square,
  X,
} from 'lucide-react';
import { api } from '../../lib/api';
import type { DocumentBlock, SourceMode } from '../../lib/types';
import { BLOCK_KIND_META } from '../../lib/blockMeta';
import { blockNeedsReview, usePipelineStore, type ProofreadFilter } from '../../store/usePipelineStore';
import { useAppStore } from '../../store/useAppStore';
import { cn } from '../../lib/utils';

const FILTERS: Array<{ id: ProofreadFilter; label: string }> = [
  { id: 'all', label: 'Все' },
  { id: 'needs_review', label: 'Проверить' },
  { id: 'edited', label: 'Правки' },
  { id: 'warnings', label: '⚠' },
];

function ProofreadRow({ block }: { block: DocumentBlock }) {
  const selectedBlockId = useAppStore((s) => s.selectedBlockId);
  const selectBlock = useAppStore((s) => s.selectBlock);
  const patchBlock = usePipelineStore((s) => s.patchBlock);
  const saving = usePipelineStore((s) => s.savingBlockId === block.id);
  const [draft, setDraft] = useState<string | null>(null);

  const value = draft ?? block.text;
  const dirty = value !== block.text;
  const selected = selectedBlockId === block.id;
  const meta = BLOCK_KIND_META[block.kind];
  const needsReview = blockNeedsReview(block);
  const warn = block.overflow_warning || block.collision_warning;

  const commit = async () => {
    if (!dirty) return;
    const res = await patchBlock(block.id, { text: value, mark_user_edited: true });
    if (res.ok) setDraft(null);
  };

  const reOcr = async (force = false) => {
    const res = await patchBlock(block.id, { apply_ocr: true, force_overwrite: force });
    if (res.conflict) {
      if (
        window.confirm('Блок отредактирован вручную. Перезаписать вашу правку результатом OCR?')
      ) {
        await reOcr(true);
      }
    } else if (res.ok) {
      setDraft(null);
    }
  };

  return (
    <div
      data-block-row={block.id}
      className={cn(
        'rounded-[10px] border p-2 transition-colors',
        selected ? 'border-accent/60 bg-accent-soft/30' : 'border-hairline bg-surface',
      )}
    >
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => selectBlock(selected ? null : block.id)}
          className="inline-flex min-w-0 items-center gap-1.5 text-left text-[11px] font-medium text-primary hover:text-accent"
        >
          <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: meta.color }} />
          <span className="truncate">
            {meta.label}
            {block.row_in_section !== null ? ` · стр. ${block.row_in_section + 1}` : ''}
            {block.label_role === 'legend'
              ? ' · легенда'
              : block.label_role === 'diagram'
                ? ' · схема'
                : ''}
          </span>
        </button>
        <div className="flex shrink-0 items-center gap-1">
          {warn && (
            <span title="Переполнение или касание строк" className="text-warning">
              <AlertTriangle size={12} strokeWidth={2} />
            </span>
          )}
          {block.is_user_edited ? (
            <span title="Ручная правка защищена от OCR" className="text-accent">
              <Lock size={11} strokeWidth={2} />
            </span>
          ) : needsReview ? (
            <span className="rounded-full bg-warning/15 px-1.5 py-px text-[10px] font-medium text-warning">
              проверить
            </span>
          ) : block.ocr_confidence !== null && block.source_mode === 'synthesize' ? (
            <span className="tnum text-[10px] text-tertiary">
              {Math.round(block.ocr_confidence * 100)}%
            </span>
          ) : null}
        </div>
      </div>

      {block.kind !== 'callout_drawing' && (
        <button
          type="button"
          onClick={() => selectBlock(block.id)}
          className="mb-1.5 block max-h-[58px] w-full overflow-hidden rounded-[7px] border border-hairline/70 bg-white"
          title="Показать блок на листе"
        >
          <img
            src={api.blockCropUrl(block.page_index, block.id)}
            alt=""
            loading="lazy"
            draggable={false}
            className="w-full object-contain"
          />
        </button>
      )}

      {block.kind === 'callout_drawing' ? (
        <div className="flex items-center justify-between text-[11px] text-secondary">
          <span>Векторная линия оригинала</span>
          <button
            type="button"
            onClick={() =>
              void patchBlock(block.id, {
                source_mode: block.source_mode === 'skip' ? 'vectorize' : 'skip',
              })
            }
            className="text-accent hover:underline"
          >
            {block.source_mode === 'skip' ? 'Показать' : 'Скрыть'}
          </button>
        </div>
      ) : (
        <>
          <textarea
            aria-label={`Текст блока ${block.id}`}
            value={value}
            onFocus={() => selectBlock(block.id)}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={() => void commit()}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                e.preventDefault();
                void commit();
              }
            }}
            rows={block.kind === 'table_text' ? 4 : 2}
            placeholder="Впишите текст вручную…"
            className="w-full resize-y rounded-[7px] border border-hairline bg-app/40 px-2 py-1 text-[12px] leading-snug text-primary placeholder:text-tertiary focus:border-accent/50 focus:outline-none"
          />
          {block.kind === 'lined_text' &&
            block.auto_fit_mode === 'section_flow' &&
            block.rendered_text &&
            block.rendered_text.trim().replace(/\s+/g, ' ') !==
              block.text.trim().replace(/\s+/g, ' ') && (
              <p className="mt-1 text-[10.5px] leading-snug text-tertiary">
                На листе (перелив раздела): {block.rendered_text}
              </p>
            )}
          <div className="mt-1 flex items-center justify-between gap-1">
            <div className="flex gap-1">
              {(['synthesize', 'vectorize', 'skip'] as SourceMode[]).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => void patchBlock(block.id, { source_mode: m })}
                  className={cn(
                    'rounded-[5px] px-1.5 py-0.5 text-[10px] transition-colors',
                    block.source_mode === m
                      ? 'bg-accent-soft font-medium text-accent'
                      : 'text-tertiary hover:text-primary',
                  )}
                >
                  {m === 'synthesize' ? 'Синтез' : m === 'vectorize' ? 'Оригинал' : 'Скрыт'}
                </button>
              ))}
            </div>
            {dirty ? (
              <button
                type="button"
                disabled={saving}
                onClick={() => void commit()}
                className="inline-flex items-center gap-1 rounded-[6px] bg-accent px-2 py-0.5 text-[10.5px] font-medium text-white"
              >
                {saving ? <Loader2 size={10} className="animate-spin-slow" /> : <Check size={10} />}
                Сохранить
              </button>
            ) : (
              block.source_mode !== 'skip' && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => void reOcr(false)}
                  aria-label={`Распознать блок ${block.id}`}
                  title="Распознать только этот блок текущим OCR-провайдером"
                  className="inline-flex items-center gap-1 rounded-[5px] px-1.5 py-0.5 text-[10px] text-secondary hover:bg-[var(--bg-hover)] hover:text-accent disabled:opacity-50"
                >
                  <ScanText size={10.5} strokeWidth={1.9} />
                  OCR
                </button>
              )
            )}
          </div>
        </>
      )}
    </div>
  );
}

export function ProofreadDrawer() {
  const open = usePipelineStore((s) => s.proofreadOpen);
  const setOpen = usePipelineStore((s) => s.setProofreadOpen);
  const filter = usePipelineStore((s) => s.proofreadFilter);
  const setFilter = usePipelineStore((s) => s.setProofreadFilter);
  const page = usePipelineStore((s) => s.page);
  const runningOcr = usePipelineStore((s) => s.runningOcr);
  const rebuilding = usePipelineStore((s) => s.rebuilding);
  const runOcr = usePipelineStore((s) => s.runOcr);
  const cancelOcr = usePipelineStore((s) => s.cancelOcr);
  const setAllModes = usePipelineStore((s) => s.setAllModes);
  const rebuild = usePipelineStore((s) => s.rebuild);
  const resetPage = usePipelineStore((s) => s.resetPage);
  const ocrProvider = usePipelineStore((s) => s.ocrSettings?.provider ?? 'manual_edit');
  const [forceOverwrite, setForceOverwrite] = useState(false);

  if (!open || !page) return null;

  const blocks = page.blocks;
  const reviewCount = blocks.filter(blockNeedsReview).length;
  const editedCount = blocks.filter((b) => b.is_user_edited).length;
  const warnCount = blocks.filter((b) => b.overflow_warning || b.collision_warning).length;
  const counts: Record<ProofreadFilter, number> = {
    all: blocks.length,
    needs_review: reviewCount,
    edited: editedCount,
    warnings: warnCount,
  };
  const visible = blocks.filter((b) => {
    if (filter === 'needs_review') return blockNeedsReview(b);
    if (filter === 'edited') return b.is_user_edited;
    if (filter === 'warnings') return b.overflow_warning || b.collision_warning;
    return true;
  });

  const handleReset = async () => {
    const res = await resetPage(false);
    if (res.conflict) {
      if (
        window.confirm(
          'На странице есть ручные правки. Сбросить страницу к результатам анализа PDF и удалить правки?',
        )
      ) {
        await resetPage(true);
      }
    }
  };

  return (
    <aside
      data-testid="proofread-drawer"
      className="animate-fade-up fixed bottom-0 right-0 top-[49px] z-40 flex w-[376px] max-w-[92vw] flex-col border-l border-hairline bg-surface shadow-popover"
    >
      <div className="flex items-start justify-between gap-2 border-b border-hairline px-4 py-3">
        <div>
          <h2 className="inline-flex items-center gap-1.5 text-[14px] font-semibold text-primary">
            <FilePenLine size={15} strokeWidth={1.8} className="text-accent" />
            Вычитка и OCR
          </h2>
          <p className="mt-0.5 text-[11.5px] text-secondary">
            Страница {page.page_index + 1} · ревизия {page.revision}
          </p>
        </div>
        <button
          type="button"
          onClick={() => setOpen(false)}
          aria-label="Закрыть вычитку"
          className="rounded-[7px] p-1 text-secondary hover:bg-[var(--bg-hover)] hover:text-primary"
        >
          <X size={15} strokeWidth={1.9} />
        </button>
      </div>

      <div className="space-y-2 border-b border-hairline px-3 py-2.5">
        <div className="flex gap-1.5">
          {runningOcr ? (
            <button
              type="button"
              onClick={() => void cancelOcr()}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-control border border-danger/30 bg-danger/5 py-1.5 text-[12px] font-medium text-danger"
            >
              <Square size={12} strokeWidth={2} />
              Отменить OCR
            </button>
          ) : (
            <button
              type="button"
              onClick={() => void runOcr({ force_overwrite: forceOverwrite })}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-control bg-accent py-1.5 text-[12px] font-medium text-white hover:bg-accent-hover"
            >
              <ScanText size={13} strokeWidth={1.9} />
              Распознать страницу
            </button>
          )}
          <button
            type="button"
            disabled={rebuilding || runningOcr}
            onClick={() => void rebuild()}
            title="Пересчитать штрихи текущим почерком и посадкой"
            className="inline-flex items-center justify-center gap-1 rounded-control border border-hairline px-2.5 py-1.5 text-[12px] text-primary hover:bg-[var(--bg-hover)] disabled:opacity-50"
          >
            <RefreshCw size={12} className={rebuilding ? 'animate-spin-slow' : ''} />
          </button>
          <button
            type="button"
            disabled={rebuilding || runningOcr}
            onClick={() => void handleReset()}
            title="Сбросить страницу к анализу PDF"
            aria-label="Сбросить страницу"
            className="inline-flex items-center justify-center rounded-control border border-hairline px-2 py-1.5 text-secondary hover:text-danger disabled:opacity-50"
          >
            <RotateCcw size={12} />
          </button>
        </div>

        <div className="flex items-center justify-between gap-2">
          <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] text-secondary">
            <input
              type="checkbox"
              checked={forceOverwrite}
              onChange={(e) => setForceOverwrite(e.target.checked)}
              className="h-3 w-3 accent-[var(--accent)]"
            />
            Перезаписать ручные правки ({editedCount})
          </label>
          <div className="flex gap-1">
            <button
              type="button"
              disabled={rebuilding}
              onClick={() => void setAllModes('synthesize')}
              className="rounded-[6px] border border-hairline px-1.5 py-0.5 text-[10.5px] text-primary hover:bg-[var(--bg-hover)]"
            >
              Все: синтез
            </button>
            <button
              type="button"
              disabled={rebuilding}
              onClick={() => void setAllModes('vectorize')}
              className="rounded-[6px] border border-hairline px-1.5 py-0.5 text-[10.5px] text-primary hover:bg-[var(--bg-hover)]"
            >
              Все: оригинал
            </button>
          </div>
        </div>

        {ocrProvider === 'vision_api' && (
          <p className="text-[10.5px] leading-snug text-tertiary">
            Отправляются только выровненные кропы блоков в Vision API. Ручные правки без флага не
            перезаписываются.
          </p>
        )}

        <div className="flex gap-1">
          {FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => setFilter(f.id)}
              className={cn(
                'tnum flex-1 rounded-[7px] px-2 py-1 text-[11.5px] font-medium transition-colors',
                filter === f.id
                  ? 'bg-accent-soft text-accent'
                  : 'text-secondary hover:bg-[var(--bg-hover)]',
              )}
            >
              {f.label} · {counts[f.id]}
            </button>
          ))}
        </div>
      </div>

      <div className="flex-1 space-y-2 overflow-y-auto p-3">
        {visible.length === 0 ? (
          <p className="rounded-[10px] border border-hairline bg-app/40 p-3 text-center text-[12px] text-secondary">
            {filter === 'needs_review'
              ? 'Все блоки распознаны уверенно или проверены вручную.'
              : 'Нет блоков в этой категории.'}
          </p>
        ) : (
          visible.map((b) => <ProofreadRow key={b.id} block={b} />)
        )}
      </div>
    </aside>
  );
}
