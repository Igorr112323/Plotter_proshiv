import type { PageFormat } from './types';

/** CSS reference pixel density: 96 px per inch / 25.4 mm per inch. */
export const CSS_PX_PER_MM = 96 / 25.4;

export const PAGE_PRESETS: PageFormat[] = [
  { name: 'A4', width_mm: 210, height_mm: 297 },
  { name: 'A5', width_mm: 148, height_mm: 210 },
  { name: 'B5', width_mm: 176, height_mm: 250 },
];

export function mmToPx(mm: number, zoom: number): number {
  return mm * CSS_PX_PER_MM * zoom;
}

export function pxToMm(px: number, zoom: number): number {
  return px / (CSS_PX_PER_MM * zoom);
}

export function formatMm(value: number, digits = 1): string {
  return value.toLocaleString('ru-RU', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}
