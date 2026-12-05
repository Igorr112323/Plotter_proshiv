import type { AnalysisMode, BlockKind, HandwritingBlock, PointMm } from './types';

export const BLOCK_KIND_META: Record<
  BlockKind,
  { label: string; plural: string; color: string; description: string }
> = {
  lined_text: {
    label: 'Текст на линейке',
    plural: 'Текст на линейках',
    color: '#007AFF',
    description: 'Строчный текст с привязкой к печатной строке',
  },
  table_text: {
    label: 'Текст в ячейке',
    plural: 'Текст в таблице',
    color: '#AF52DE',
    description: 'Свободный многострочный текст внутри ячейки таблицы',
  },
  short_label: {
    label: 'Цифра / метка',
    plural: 'Цифры и метки',
    color: '#FF9500',
    description: 'Короткая метка у тире или выноски на схеме',
  },
  callout_drawing: {
    label: 'Выносная линия',
    plural: 'Выносные линии',
    color: '#FF2D55',
    description: 'Графический штрих ручкой, векторизованный по центролинии',
  },
};

export const BLOCK_KIND_ORDER: BlockKind[] = [
  'lined_text',
  'table_text',
  'short_label',
  'callout_drawing',
];

export const ANALYSIS_MODE_META: Record<AnalysisMode, { label: string; short: string }> = {
  subtract_blank: {
    label: 'Вычитание пустого шаблона (filled − blank)',
    short: 'filled − blank',
  },
  ink_color_fallback: {
    label: 'По цвету чернил HSV/Lab (без шаблона)',
    short: 'HSV/Lab fallback',
  },
  clean_blank: {
    label: 'Чистый бланк — готов к вводу текста',
    short: 'Чистый бланк',
  },
};

export const REGISTRATION_METHOD_LABEL: Record<string, string> = {
  identity: 'Точное совпадение (0,0)',
  phase_translation: 'Фазовый сдвиг',
  orb_affine: 'ORB RANSAC (аффинное)',
  orb_ecc_affine: 'ORB + ECC (аффинное)',
  orb_homography: 'ORB RANSAC (гомография)',
  orb_ecc_homography: 'ORB + ECC (гомография)',
  failed_fallback_identity: 'Не удалось совместить — без сдвига',
};

export function polylineLengthMm(points: PointMm[]): number {
  let len = 0;
  for (let i = 1; i < points.length; i++) {
    len += Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]);
  }
  return len;
}

export function blockStrokeLengthMm(block: HandwritingBlock): number {
  return block.strokes_mm.reduce((acc, poly) => acc + polylineLengthMm(poly), 0);
}
