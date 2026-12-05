import type { InkPreset } from './types';

export interface InkPresetMeta {
  id: InkPreset;
  label: string;
  shortLabel: string;
  color: string;
  widthMm: number;
}

export const INK_PRESETS: Record<InkPreset, InkPresetMeta> = {
  ballpoint_blue: {
    id: 'ballpoint_blue',
    label: 'Шариковая синяя',
    shortLabel: 'Синяя',
    color: '#1E3F99',
    widthMm: 0.34,
  },
  gel_navy: {
    id: 'gel_navy',
    label: 'Гелевая тёмно-синяя',
    shortLabel: 'Тёмно-синяя',
    color: '#14296B',
    widthMm: 0.42,
  },
  violet: {
    id: 'violet',
    label: 'Фиолетовая',
    shortLabel: 'Фиолетовая',
    color: '#3B2885',
    widthMm: 0.36,
  },
  black: {
    id: 'black',
    label: 'Чёрная',
    shortLabel: 'Чёрная',
    color: '#1A1A1C',
    widthMm: 0.35,
  },
};
