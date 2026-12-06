import type { InkPreset, PenPresetId, PenPresetMeta } from './types';

export interface InkPresetMeta {
  id: InkPreset;
  label: string;
  shortLabel: string;
  color: string;
  /** Legacy width fallback when no v2 pen preset is selected */
  widthMm: number;
}

export const INK_PRESETS: Record<InkPreset, InkPresetMeta> = {
  ballpoint_blue: {
    id: 'ballpoint_blue',
    label: 'Шариковая синяя',
    shortLabel: 'Синяя',
    color: '#1D3C96',
    widthMm: 0.27,
  },
  gel_navy: {
    id: 'gel_navy',
    label: 'Гелевая тёмно-синяя',
    shortLabel: 'Тёмно-синяя',
    color: '#14296B',
    widthMm: 0.38,
  },
  violet: {
    id: 'violet',
    label: 'Фиолетовая',
    shortLabel: 'Фиолетовая',
    color: '#3B2885',
    widthMm: 0.30,
  },
  black: {
    id: 'black',
    label: 'Чёрная',
    shortLabel: 'Чёрная',
    color: '#1A1A1C',
    widthMm: 0.30,
  },
};

/** Mirrors backend ``pack_models.PEN_PRESETS`` (physical pen tip width + ink opacity). */
export const PEN_PRESETS: Record<PenPresetId, PenPresetMeta> = {
  pdf_ballpoint: { label_ru: 'Ручка как в PDF', pen_width_mm: 0.21, ink_opacity: 0.88 },
  fine: { label_ru: 'Тонкая игла', pen_width_mm: 0.22, ink_opacity: 0.90 },
  ballpoint: { label_ru: 'Шариковая', pen_width_mm: 0.27, ink_opacity: 0.92 },
  gel: { label_ru: 'Гелевая', pen_width_mm: 0.38, ink_opacity: 0.94 },
  fineliner: { label_ru: 'Линер', pen_width_mm: 0.45, ink_opacity: 0.96 },
};

export interface ResolvedPen {
  color: string;
  widthMm: number;
  opacity: number;
  penPreset: PenPresetId;
}

export function resolvePen(
  inkPreset: InkPreset,
  penPreset: PenPresetId | null | undefined = 'ballpoint',
): ResolvedPen {
  const ink = INK_PRESETS[inkPreset] ?? INK_PRESETS.ballpoint_blue;
  const id: PenPresetId = penPreset && penPreset in PEN_PRESETS ? penPreset : 'ballpoint';
  const tip = PEN_PRESETS[id];
  return {
    color: ink.color,
    widthMm: tip.pen_width_mm,
    opacity: tip.ink_opacity,
    penPreset: id,
  };
}
