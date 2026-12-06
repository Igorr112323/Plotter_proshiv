import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Check,
  Loader2,
  Lock,
  Maximize2,
  Minimize2,
  RotateCcw,
  ScanText,
} from 'lucide-react';
import { api } from '../../lib/api';
import type { AutoFitMode, DocumentBlock, SourceMode } from '../../lib/types';
import { formatMm } from '../../lib/units';
import { useAppStore } from '../../store/useAppStore';
import { usePipelineStore } from '../../store/usePipelineStore';
import { SegmentedControl } from '../ui/SegmentedControl';
import { Slider } from '../ui/Slider';
import { cn } from '../../lib/utils';

const KIND_TITLE: Record<DocumentBlock['kind'], string> = {
  lined_text: 'Текст блока',
  table_text: 'Текст ячейки (пункты 1–4)',
  short_label: 'Метка / цифра позиции',
  callout_drawing: 'Векторная выноска',
};

const PROVIDER_LABEL: Record<string, string> = {
  krn_reference: 'эталон КРН-2.1',
  manual_edit: 'ручной ввод',
  vision_api: 'Vision API',
  direct_vectorize: 'векторизация',
};

export function PipelineBlockEditor({ block }: { block: DocumentBlock }) {
  const patchBlock = usePipelineStore((s) => s.patchBlock);
  const saving = usePipelineStore((s) => s.savingBlockId === block.id);
  const pageRevision = usePipelineStore((s) => s.page?.revision ?? 0);
  const globalOffset = useAppStore((s) => s.settings.gravity.baseline_offset_mm);
  const gravityEnabled = useAppStore((s) => s.settings.gravity.enabled);
  const pushToast = useAppStore((s) => s.pushToast);

  const [draft, setDraft] = useState(block.text);
  const [wideCrop, setWideCrop] = useState(false);
  const [cropEpoch, setCropEpoch] = useState(0);

  useEffect(() => {
    setDraft(block.text);
    setCropEpoch((e) => e + 1);
  }, [block.id, block.text, pageRevision]);

  const dirty = draft !== block.text;
  const isVectorOnly = block.kind === 'callout_drawing';
  const floatMm =
    block.rule_y_mm !== null && block.target_baseline_mm !== null
      ? block.rule_y_mm - block.target_baseline_mm
      : null;

  const saveText = async () => {
    const res = await patchBlock(block.id, { text: draft, mark_user_edited: true });
    if (res.ok) pushToast('Правка сохранена и защищена от перезаписи OCR', 'success');
  };

  const reOcr = async (force = false) => {
    const res = await patchBlock(block.id, { apply_ocr: true, force_overwrite: force });
    if (res.conflict) {
      const yes = window.confirm(
        'Блок отредактирован вручную. Перезаписать вашу правку результатом OCR?',
      );
      if (yes) await reOcr(true);
    } else if (res.ok) {
      pushToast('Блок распознан заново', 'info');
    }
  };

  return (
    <div data-testid="pipeline-block-editor" className="mt-3 space-y-2.5 border-t border-hairline pt-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">
          Конвейер Этапа 4
        </h3>
        {block.is_user_edited ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2 py-0.5 text-[10.5px] font-medium text-accent">
            <Lock size={10} strokeWidth={2} />
            Ручная правка
          </span>
        ) : block.ocr_confidence !== null && block.source_mode !== 'vectorize' ? (
          <span className="tnum text-[10.5px] text-secondary">
            {PROVIDER_LABEL[block.ocr_provider ?? ''] ?? block.ocr_provider ?? 'OCR'} ·{' '}
            {Math.round(block.ocr_confidence * 100)}%
          </span>
        ) : null}
      </div>

      {/* Aligned original filled RGB crop */}
      <div className="overflow-hidden rounded-[10px] border border-hairline bg-white">
        <div className="flex items-center justify-between border-b border-hairline/70 bg-app/60 px-2 py-1">
          <span className="text-[10.5px] text-secondary">Оригинал (выровненный кроп)</span>
          <button
            type="button"
            onClick={() => setWideCrop((v) => !v)}
            aria-label={wideCrop ? 'Компактный кроп' : 'Показать контекст вокруг блока'}
            title={wideCrop ? 'Компактный кроп' : 'Показать контекст ±6 мм'}
            className="rounded p-0.5 text-secondary hover:text-accent"
          >
            {wideCrop ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
          </button>
        </div>
        <img
          key={`${block.id}-${wideCrop}-${cropEpoch}`}
          src={api.blockCropUrl(block.page_index, block.id, wideCrop ? 6 : undefined)}
          alt={`Кроп блока ${block.id}`}
          className={cn('block w-full object-contain', wideCrop ? 'max-h-[150px]' : 'max-h-[86px]')}
          draggable={false}
        />
      </div>

      {/* Source mode */}
      <div>
        <span className="mb-1 block text-[12px] text-primary">Источник штрихов</span>
        <SegmentedControl<SourceMode>
          size="sm"
          ariaLabel="Режим источника блока"
          className="w-full [&>button]:flex-1 [&>button]:px-1.5"
          value={block.source_mode}
          onChange={(mode) => void patchBlock(block.id, { source_mode: mode })}
          options={[
            { value: 'synthesize', label: 'Синтез', disabled: isVectorOnly },
            { value: 'vectorize', label: 'Оригинал' },
            { value: 'skip', label: 'Скрыть' },
          ]}
        />
        {block.source_mode === 'vectorize' && !isVectorOnly && (
          <p className="mt-1 text-[11px] leading-snug text-secondary">
            Скелет оригинальных чернил с посадкой по модальной x-базовой линии; разрывы на линейке
            соединяются только при зазоре ≤ 0,45 мм.
          </p>
        )}
      </div>

      {block.kind === 'lined_text' && block.source_mode === 'synthesize' && (
        <div>
          <span className="mb-1 block text-[12px] text-primary">Перенос текста</span>
          <SegmentedControl<AutoFitMode>
            size="sm"
            ariaLabel="Режим переноса строки"
            className="w-full [&>button]:flex-1 [&>button]:px-1.5"
            value={block.auto_fit_mode}
            onChange={(mode) => void patchBlock(block.id, { auto_fit_mode: mode })}
            options={[
              { value: 'section_flow', label: 'По разделу' },
              { value: 'per_line', label: 'Построчно' },
            ]}
          />
        </div>
      )}

      {/* Text editing */}
      {!isVectorOnly && (
        <div>
          <label htmlFor={`block-text-${block.id}`} className="mb-1 block text-[12px] text-primary">
            {KIND_TITLE[block.kind]}
          </label>
          <textarea
            id={`block-text-${block.id}`}
            aria-label="Текст блока"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            rows={block.kind === 'table_text' ? 6 : block.kind === 'short_label' ? 1 : 3}
            className="w-full resize-y rounded-[9px] border border-hairline bg-app/50 px-2.5 py-1.5 text-[12px] leading-relaxed text-primary focus:border-accent/50 focus:outline-none"
          />
          {block.kind === 'lined_text' &&
            block.auto_fit_mode === 'section_flow' &&
            (() => {
              const src = block.text.trim().replace(/\s+/g, ' ');
              const shown = (block.rendered_text ?? '').trim().replace(/\s+/g, ' ');
              if (!shown && !src) {
                return (
                  <p className="mt-1 text-[11px] leading-snug text-tertiary">
                    Свободная строка раздела: сюда автоматически перетекают слова из строк выше.
                  </p>
                );
              }
              if (shown && shown !== src) {
                return (
                  <div
                    data-testid="section-flow-note"
                    className="mt-1 rounded-[7px] bg-accent-soft/40 px-2 py-1 text-[11px] leading-snug text-secondary"
                  >
                    На листе в этой строке:{' '}
                    <span className="font-medium text-primary">{block.rendered_text}</span>
                    <br />
                    Слова перераспределены по разделу — правьте исходную строку или включите
                    «Построчно».
                  </div>
                );
              }
              return null;
            })()}
          <div className="mt-1.5 flex gap-1.5">
            <button
              type="button"
              disabled={!dirty || saving}
              onClick={() => void saveText()}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-control bg-accent py-1.5 text-[12px] font-medium text-white hover:bg-accent-hover disabled:opacity-40"
            >
              {saving ? <Loader2 size={12} className="animate-spin-slow" /> : <Check size={12} strokeWidth={2.2} />}
              Сохранить правку
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() => void reOcr(false)}
              className="inline-flex items-center justify-center gap-1 rounded-control border border-hairline px-2 py-1.5 text-[11.5px] text-secondary hover:text-primary disabled:opacity-50"
              title="Распознать этот блок заново текущим OCR-провайдером"
            >
              <ScanText size={12} strokeWidth={1.8} />
              OCR
            </button>
          </div>
        </div>
      )}

      {/* Per-block baseline override */}
      {(block.kind === 'lined_text' || block.kind === 'short_label') &&
        block.source_mode !== 'skip' && (
          <div className="rounded-[10px] border border-hairline bg-app/40 px-2.5 py-1">
            <div className="flex items-center justify-between">
              <span className="text-[11.5px] text-secondary">Отступ от линейки (переопределение)</span>
              {block.baseline_override_mm !== null && (
                <button
                  type="button"
                  onClick={() => void patchBlock(block.id, { clear_baseline_override: true })}
                  className="inline-flex items-center gap-1 text-[11px] text-accent hover:underline"
                >
                  <RotateCcw size={10.5} />
                  Авто ({globalOffset >= 0 ? '+' : ''}
                  {formatMm(globalOffset, 2)} мм)
                </button>
              )}
            </div>
            <Slider
              label="Отступ блока"
              value={block.baseline_override_mm ?? globalOffset}
              min={-0.5}
              max={2.0}
              step={0.05}
              digits={2}
              signed
              disabled={!gravityEnabled}
              onChange={(v) => void patchBlock(block.id, { baseline_override_mm: v })}
            />
          </div>
        )}

      {/* Gravity diagnostics */}
      <dl className="space-y-1 text-[11.5px]">
        {block.target_baseline_mm !== null && (
          <div className="flex justify-between gap-2">
            <dt className="text-secondary">Целевая x-базовая линия</dt>
            <dd className="tnum text-primary">{formatMm(block.target_baseline_mm, 2)} мм</dd>
          </div>
        )}
        {block.shelf_y_mm !== null && (
          <div className="flex justify-between gap-2">
            <dt className="text-secondary">Полка выноски на схеме</dt>
            <dd className="tnum text-primary">{formatMm(block.shelf_y_mm, 2)} мм</dd>
          </div>
        )}
        {floatMm !== null && (
          <div className="flex justify-between gap-2">
            <dt className="text-secondary">Посадка над линейкой</dt>
            <dd className="tnum text-primary">
              {floatMm >= 0 ? '+' : ''}
              {formatMm(floatMm, 2)} мм
              {block.measured_float_mm !== null && (
                <span className="text-tertiary"> (было +{formatMm(block.measured_float_mm, 2)})</span>
              )}
            </dd>
          </div>
        )}
        {block.source_mode === 'synthesize' && block.computed_x_height_mm !== null && (
          <div className="flex justify-between gap-2">
            <dt className="text-secondary">x-height / сжатие</dt>
            <dd className="tnum text-primary">
              {formatMm(block.computed_x_height_mm, 2)} мм ·{' '}
              {Math.round(block.applied_squeeze * 100)}%
            </dd>
          </div>
        )}
      </dl>

      {(block.overflow_warning || block.collision_warning) && (
        <div className="flex items-start gap-1.5 rounded-[9px] border border-warning/35 bg-warning/10 px-2.5 py-1.5 text-[11.5px] leading-snug text-warning">
          <AlertTriangle size={13} strokeWidth={1.9} className="mt-px shrink-0" />
          <div>
            {block.overflow_warning && (
              <p>Не помещается без сильного сжатия или выходит за правое поле — сократите текст или расширьте раздел.</p>
            )}
            {block.collision_warning && (
              <p>Касание выносных элементов с соседней строкой — включите автоподбор высоты.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
