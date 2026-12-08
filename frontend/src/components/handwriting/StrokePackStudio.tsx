import { useEffect, useRef, useState } from 'react';
import {
  Blend,
  Check,
  Dices,
  FileUp,
  Layers,
  Loader2,
  PenTool,
  Trash2,
} from 'lucide-react';
import { useHandwritingStore } from '../../store/useHandwritingStore';
import { useAppStore } from '../../store/useAppStore';
import { api } from '../../lib/api';
import { INK_PRESETS, PEN_PRESETS } from '../../lib/ink';
import { Slider } from '../ui/Slider';
import { WorksheetStudio } from './WorksheetStudio';
import { PhotoMatcherStudio } from './PhotoMatcherStudio';
import { cn } from '../../lib/utils';
import type { BatchPackImportResult, HandwritingProfile, InkPreset, PackSummary, PenPresetId } from '../../lib/types';

const ACCEPTED_EXTS = ['.ttf', '.otf', '.woff', '.woff2', '.svg', '.jhf'];
const PRESET_ORDER: PenPresetId[] = ['pdf_ballpoint', 'fine', 'ballpoint', 'gel', 'fineliner'];

function packKindLabel(p: PackSummary): string {
  if (p.info.tags?.includes('scan')) return 'скан руки';
  return p.info.connected ? 'слитный' : 'печатный';
}

export function StrokePackStudio({ profile }: { profile: HandwritingProfile }) {
  const packs = useHandwritingStore((s) => s.packs);
  const packsLoaded = useHandwritingStore((s) => s.packsLoaded);
  const loadPacks = useHandwritingStore((s) => s.loadPacks);
  const deletePack = useHandwritingStore((s) => s.deletePack);
  const importingPack = useHandwritingStore((s) => s.importingPack);
  const patchPackConfig = useHandwritingStore((s) => s.patchPackConfig);
  const rerollLetterBias = useHandwritingStore((s) => s.rerollLetterBias);
  const patchDemo = useHandwritingStore((s) => s.patchDemo);
  const inkOpacity = useHandwritingStore((s) => s.state?.ink_opacity);
  const inkPreset = useAppStore((s) => s.settings.ink_preset);
  const patchSettings = useAppStore((s) => s.patchSettings);
  const pushToast = useAppStore((s) => s.pushToast);

  const [batchResults, setBatchResults] = useState<BatchPackImportResult[]>([]);
  const [batchProgress, setBatchProgress] = useState(0);
  const [batchTotal, setBatchTotal] = useState(0);
  const [batchBusy, setBatchBusy] = useState(false);
  const [markCursive, setMarkCursive] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [showOtherPacks, setShowOtherPacks] = useState(false);
  const penUnlocked = useAppStore((s) => s.penUnlocked);
  const documentInk = useHandwritingStore((s) => s.state);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!packsLoaded) void loadPacks();
  }, [packsLoaded, loadPacks]);

  const locked = profile.is_locked;
  const baseId = profile.base_pack_id ?? '';
  const donors = profile.donor_pack_ids ?? [];
  const basePack = packs.find((p) => p.info.pack_id === baseId);
  const compatibleIds = new Set(basePack?.compatible_with ?? []);
  const penPreset = (documentInk?.pen_preset ?? profile.pen_preset ?? 'pdf_ballpoint') as PenPresetId;
  const penMeta = PEN_PRESETS[penPreset] ?? PEN_PRESETS.ballpoint;
  const opacity = inkOpacity ?? penMeta.ink_opacity;
  const currentColor = (documentInk?.ink_color || INK_PRESETS[inkPreset]?.color || '#2A469F').toLowerCase();

  const visiblePacks = packs.filter((p) => showOtherPacks || !p.info.builtin ||
    p.info.pack_category == null || p.info.pack_category === 'cursive' ||
    p.info.pack_id === baseId || donors.includes(p.info.pack_id));

  const handleFiles = async (files: FileList | File[] | null | undefined) => {
    const selected = Array.from(files ?? []);
    if (!selected.length) return;
    setBatchResults([]);
    setBatchProgress(0);
    setBatchTotal(selected.length);
    setBatchBusy(true);
    try {
      for (const file of selected) {
        const result = await api.importHandwritingPackBatch([file], markCursive);
        setBatchResults((previous) => [...previous, ...result]);
        setBatchProgress((previous) => previous + 1);
      }
      await loadPacks();
    } catch (error) {
      pushToast(error instanceof Error ? error.message : 'Ошибка импорта', 'warning');
    } finally {
      setBatchBusy(false);
    }
  };

  const toggleDonor = (id: string) => {
    if (locked || id === baseId) return;
    const next = donors.includes(id)
      ? donors.filter((d) => d !== id)
      : donors.length >= 3
        ? [...donors.slice(1), id]
        : [...donors, id];
    patchPackConfig({ donor_pack_ids: next });
  };

  return (
    <div
      className="rounded-card border border-hairline bg-surface p-4 shadow-card"
      data-testid="stroke-pack-studio"
    >
      {/* Base pack + personal habits */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="inline-flex items-center gap-2 text-[13.5px] font-semibold text-primary">
          <Layers size={15} strokeWidth={1.8} className="text-accent" />
          База почерка (StrokePack v2)
        </h3>
        {basePack && (
          <span className="tnum text-[11px] text-secondary">
            {packKindLabel(basePack)} · КРН {basePack.krn_coverage}/{basePack.krn_total} ·{' '}
            {basePack.max_variants_per_char} вар./букву
          </span>
        )}
      </div>

      <div className="mt-2.5 grid gap-2 sm:grid-cols-[minmax(0,1fr)_auto]">
        <select
          aria-label="Базовый почерк (StrokePack)"
          data-testid="base-pack-select"
          value={baseId}
          disabled={locked || !packsLoaded}
          onChange={(e) => {
            const nextId = e.target.value;
            patchPackConfig({
              base_pack_id: nextId,
              donor_pack_ids: donors.filter(
                (d) => d !== nextId && packs.find((p) => p.info.pack_id === nextId)?.compatible_with.includes(d),
              ),
            });
          }}
          className="h-[34px] min-w-0 rounded-control border border-hairline bg-app/60 px-2.5 text-[12.5px] text-primary focus:border-accent/50 focus:outline-none disabled:opacity-60"
        >
          {!baseId && <option value="">Процедурный движок v1 (Stage 3)</option>}
          {visiblePacks.map((p) => (
            <option key={p.info.pack_id} value={p.info.pack_id}>
              {p.info.name_ru} — {packKindLabel(p)}
              {p.info.builtin ? '' : ' (мой)'}
            </option>
          ))}
        </select>
        <button
          type="button"
          data-testid="reroll-bias"
          onClick={() => void rerollLetterBias()}
          disabled={locked || !baseId}
          title="Пересчитать личные пропорции 16 ключевых букв (а, о, н, л, м, т, д, у, р…)"
          className="inline-flex h-[34px] items-center justify-center gap-1.5 rounded-control border border-hairline px-2.5 text-[12px] text-primary transition-colors hover:border-accent/40 hover:bg-[var(--bg-hover)] disabled:opacity-45"
        >
          <Dices size={13.5} strokeWidth={1.8} className="text-accent" />
          Другие привычки к буквам
        </button>
      </div>

      <label className="mt-2 flex items-center gap-2 text-[11px] text-secondary">
        <input type="checkbox" checked={showOtherPacks} onChange={(e) => setShowOtherPacks(e.target.checked)} />
        Показать полупечатные и чертёжные
      </label>
      {basePack && (
        <p className="mt-1.5 text-[11px] leading-snug text-secondary">
          {basePack.info.description_ru || `${basePack.info.author} · ${basePack.info.license}`}
        </p>
      )}

      {/* Hybrid donors (up to 3 family-compatible packs) */}
      {baseId && packsLoaded && (
        <div className="mt-3 border-t border-hairline pt-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-[11.5px] font-medium text-primary">
              <Blend size={13} strokeWidth={1.8} className="text-secondary" />
              Доноры отдельных букв (до 3)
            </span>
            <span className="tnum text-[10.5px] text-tertiary">
              {donors.length === 0
                ? 'чистая база'
                : `${Math.round((1 - (profile.hybrid_mix ?? []).reduce((a, b) => a + b, 0)) * 100)}% база + ${(
                    profile.hybrid_mix ?? []
                  )
                    .map((w) => `${Math.round(w * 100)}%`)
                    .join(' / ')}`}
            </span>
          </div>
          <div className="mt-1.5 flex flex-wrap gap-1.5" data-testid="donor-chips">
            {visiblePacks
              .filter((p) => p.info.pack_id !== baseId)
              .map((p) => {
                const compatible = compatibleIds.has(p.info.pack_id);
                const active = donors.includes(p.info.pack_id);
                return (
                  <button
                    key={p.info.pack_id}
                    type="button"
                    disabled={locked || !compatible}
                    onClick={() => toggleDonor(p.info.pack_id)}
                    title={
                      compatible
                        ? `${p.info.name_ru}: брать формы отдельных букв из той же семьи`
                        : 'Другая семья письма — смешение выключено для сохранения цельности руки'
                    }
                    className={cn(
                      'inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11.5px] transition-colors',
                      active
                        ? 'border-accent bg-accent text-white shadow-sm'
                        : compatible
                          ? 'border-hairline bg-app/60 text-primary hover:border-accent/40'
                          : 'cursor-not-allowed border-hairline/50 text-tertiary opacity-45 line-through',
                    )}
                  >
                    {active && <Check size={11} strokeWidth={2.5} />}
                    {p.info.name_ru}
                  </button>
                );
              })}
          </div>
        </div>
      )}

      {/* Pen presets + ink colour + opacity */}
      <div className="mt-3 border-t border-hairline pt-2.5">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 text-[11.5px] font-medium text-primary">
            <PenTool size={13} strokeWidth={1.8} className="text-secondary" />
            Перо и чернила
          </span>
          <span className="tnum text-[10.5px] text-secondary">
            {(profile.pen_width_mm ?? penMeta.pen_width_mm).toFixed(2)} мм
          </span>
        </div>
        <label className="mt-2 flex items-center gap-2 text-[11px] text-secondary">
          <input type="checkbox" checked={penUnlocked} onChange={(e) => useAppStore.setState({ penUnlocked: e.target.checked })} />
          Разблокировать перо
        </label>
        {!penUnlocked && <p className="mt-1 text-[11px] text-secondary">
          Ручка как в PDF: {(documentInk?.pen_width_mm ?? 0.21).toFixed(2)} мм · {documentInk?.ink_color ?? '#2A469F'}
        </p>}
        {penUnlocked && <>
        <div className="mt-1.5 grid grid-cols-4 gap-1" data-testid="pen-presets">
          {PRESET_ORDER.map((id) => {
            const active = penPreset === id;
            return (
              <button
                key={id}
                type="button"
                disabled={locked}
                onClick={() => void patchDemo({ pen_preset: id })}
                className={cn(
                  'flex flex-col items-center rounded-[8px] border px-1.5 py-1.5 transition-colors',
                  active
                    ? 'border-accent bg-accent-soft/70 text-primary'
                    : 'border-hairline text-secondary hover:bg-[var(--bg-hover)]',
                )}
              >
                <span className="text-[11px] font-medium leading-tight">
                  {PEN_PRESETS[id].label_ru}
                </span>
                <span className="tnum mt-0.5 text-[10px] opacity-80">
                  {PEN_PRESETS[id].pen_width_mm.toFixed(2)} мм
                </span>
              </button>
            );
          })}
        </div>

        <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5" data-testid="ink-swatches">
            {Object.values(INK_PRESETS).map((ink) => {
              const active = currentColor === ink.color.toLowerCase();
              return (
                <button
                  key={ink.id}
                  type="button"
                  aria-label={`Цвет чернил: ${ink.label}`}
                  disabled={locked}
                  onClick={() => {
                    void patchSettings({ ink_preset: ink.id as InkPreset });
                    void patchDemo({ ink_color: ink.color });
                  }}
                  className={cn(
                    'flex h-6 w-6 items-center justify-center rounded-full border-2 transition-transform',
                    active
                      ? 'scale-110 border-accent shadow-sm'
                      : 'border-black/10 hover:scale-105 dark:border-white/20',
                  )}
                  style={{ backgroundColor: ink.color }}
                >
                  {active && <Check size={12} strokeWidth={3} className="text-white" />}
                </button>
              );
            })}
            <label
              className="relative ml-0.5 inline-flex cursor-pointer items-center gap-1 rounded-[7px] border border-hairline px-1.5 py-0.5 text-[11px] text-secondary hover:text-primary"
              title="Свой цвет чернил"
            >
              <input
                type="color"
                aria-label="Свой цвет чернил"
                value={currentColor}
                disabled={locked}
                onChange={(e) => void patchDemo({ ink_color: e.target.value.toUpperCase() })}
                className="h-4 w-4 cursor-pointer rounded border-0 bg-transparent p-0"
              />
              <span className="tnum uppercase">{currentColor}</span>
            </label>
          </div>
        </div>
        <Slider
          label="Непрозрачность чернил"
          value={Math.round(opacity * 100)}
          min={30}
          max={100}
          step={1}
          digits={0}
          unit="%"
          onChange={(v) => void patchDemo({ ink_opacity: Number((v / 100).toFixed(2)) })}
        />
        </>}
      </div>

      <p className="mt-2 text-xs text-secondary">
        Живые базы для автогенерации: {packs.filter((p) => p.info.pack_id === 'scan_student' || (!p.info.builtin && p.info.pack_category === 'cursive')).length} / 30. Вариации одной базы не считаются отдельными почерками; для 30 нужны новые реальные базы.
      </p>
      <PhotoMatcherStudio locked={locked} />
      <WorksheetStudio locked={locked} />
      {/* Drag & drop font import */}
      <div className="mt-2 border-t border-hairline pt-2.5">
        <div
          data-testid="pack-dropzone"
          onDragOver={(e) => {
            e.preventDefault();
            if (!locked) setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            if (!locked) void handleFiles(e.dataTransfer.files);
          }}
          onClick={() => !locked && !importingPack && !batchBusy && fileRef.current?.click()}
          onKeyDown={(e) => {
            if ((e.key === 'Enter' || e.key === ' ') && !locked) {
              e.preventDefault();
              fileRef.current?.click();
            }
          }}
          role="button"
          tabIndex={locked ? -1 : 0}
          aria-label="Импорт шрифта или однолинейной базы почерка"
          className={cn(
            'flex cursor-pointer items-center gap-2.5 rounded-[10px] border border-dashed px-3 py-2.5 transition-colors',
            dragOver
              ? 'border-accent bg-accent-soft/60'
              : 'border-hairline bg-app/40 hover:border-accent/40',
            locked && 'pointer-events-none opacity-50',
          )}
        >
          {importingPack || batchBusy ? (
            <Loader2 size={16} className="shrink-0 animate-spin-slow text-accent" />
          ) : (
            <FileUp size={16} strokeWidth={1.8} className="shrink-0 text-accent" />
          )}
          <div className="min-w-0 flex-1">
            <p className="text-[12px] font-medium text-primary">
              {importingPack || batchBusy
                ? 'Разбор контуров и центростремительных линий…'
                : 'Перетащите свой шрифт или нажмите'}
            </p>
            <p className="text-[10.5px] text-secondary">
              .ttf · .otf · .woff2 · .svg · .jhf · до 20 МБ · только OFL / свои сканы
            </p>
          </div>
          <input
            ref={fileRef}
            type="file"
            multiple
            accept={ACCEPTED_EXTS.join(',')}
            className="hidden"
            data-testid="pack-import-input"
            onChange={(e) => {
              void handleFiles(e.target.files);
              e.target.value = '';
            }}
          />
        </div>

        <label className="mt-2 flex items-center gap-2 text-xs text-secondary">
          <input type="checkbox" checked={markCursive} onChange={(e) => setMarkCursive(e.target.checked)} />
          Пометить импортируемые базы как рукописные (cursive)
        </label>
        {(batchBusy || batchResults.length > 0) && <div className="mt-2 text-xs text-secondary" aria-live="polite">
          Обработано файлов: {batchProgress} / {batchTotal}
          {batchResults.map((result, index) => <div key={`${result.filename}-${index}`} className="mt-2">
            <strong>{result.filename}</strong>: {result.error ?? `${result.summary?.info.pack_category ?? 'без категории'}, кириллица ${result.cyrillic_coverage}/${result.cyrillic_total}`}
            {result.warning && <p>{result.warning}</p>}
            {result.preview && <div dangerouslySetInnerHTML={{ __html: result.preview.svg }} />}
          </div>)}
        </div>}

        {packs.some((p) => !p.info.builtin) && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {packs
              .filter((p) => !p.info.builtin)
              .map((p) => (
                <span
                  key={p.info.pack_id}
                  className="inline-flex items-center gap-1 rounded-full border border-hairline bg-app/60 py-0.5 pl-2.5 pr-1 text-[11px] text-primary"
                >
                  {p.info.name_ru}
                  {confirmDeleteId === p.info.pack_id ? (
                    <>
                      <button
                        type="button"
                        onClick={() => {
                          void deletePack(p.info.pack_id);
                          setConfirmDeleteId(null);
                        }}
                        className="rounded-full bg-danger/15 px-1.5 text-[10px] font-medium text-danger"
                      >
                        Удалить?
                      </button>
                      <button
                        type="button"
                        aria-label="Отмена"
                        onClick={() => setConfirmDeleteId(null)}
                        className="px-1 text-secondary"
                      >
                        ×
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      aria-label={`Удалить базу ${p.info.name_ru}`}
                      onClick={() => setConfirmDeleteId(p.info.pack_id)}
                      className="rounded-full p-1 text-secondary transition-colors hover:bg-danger/10 hover:text-danger"
                    >
                      <Trash2 size={11.5} strokeWidth={1.9} />
                    </button>
                  )}
                </span>
              ))}
          </div>
        )}
      </div>
    </div>
  );
}
