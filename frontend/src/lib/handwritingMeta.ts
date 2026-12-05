import type { StyleParamKey } from './types';

export interface StyleSliderSpec {
  key: StyleParamKey;
  label: string;
  step: number;
  digits: number;
  unit: string;
  signed?: boolean;
  scale?: number; // display multiplier (e.g. 0..1 -> %)
  displayUnit?: string;
  hint?: string;
}

export type StyleGroupId = 'geometry' | 'rhythm' | 'liveliness' | 'caps' | 'allographs';

export const STYLE_GROUPS: Array<{ id: StyleGroupId; label: string }> = [
  { id: 'geometry', label: 'Форма букв' },
  { id: 'rhythm', label: 'Слитность и ритм' },
  { id: 'liveliness', label: 'Живая рука' },
  { id: 'caps', label: 'Прописные и цифры' },
  { id: 'allographs', label: 'Аллографы' },
];

export const STYLE_SLIDERS: Record<Exclude<StyleGroupId, 'allographs'>, StyleSliderSpec[]> = {
  geometry: [
    {
      key: 'slant_deg',
      label: 'Наклон',
      step: 0.5,
      digits: 1,
      unit: '°',
      hint: 'Школьный наклон 18–24°, прямой 0°, лёгкий наклон влево < 0°',
    },
    { key: 'x_height_mm', label: 'Высота строчных (x)', step: 0.05, digits: 2, unit: 'мм' },
    { key: 'aspect_ratio', label: 'Ширина / высота', step: 0.01, digits: 2, unit: '×' },
    { key: 'ascender_scale', label: 'Верхние выносные (б, в, д)', step: 0.01, digits: 2, unit: '×' },
    { key: 'descender_scale', label: 'Нижние выносные (у, р, ф)', step: 0.01, digits: 2, unit: '×' },
    { key: 'roundness', label: 'Округлость арок', step: 0.01, digits: 2, unit: '', scale: 100, displayUnit: '%' },
    {
      key: 'loop_openness',
      label: 'Раскрытие петель',
      step: 0.01,
      digits: 2,
      unit: '',
      scale: 100,
      displayUnit: '%',
      hint: 'Узкие петли < 0,35 мм автоматически раскрываются под перо 0,5 мм',
    },
    { key: 'hook_size', label: 'Крючок перед л, м, я', step: 0.02, digits: 2, unit: '×' },
    { key: 'oval_tilt_deg', label: 'Наклон оси овалов', step: 0.5, digits: 1, unit: '°', signed: true },
    { key: 'overshoot', label: 'Выход овалов за линию', step: 0.005, digits: 3, unit: '×x' },
  ],
  rhythm: [
    {
      key: 'connectivity',
      label: 'Слитность письма',
      step: 0.01,
      digits: 2,
      unit: '',
      scale: 100,
      displayUnit: '%',
      hint: '0,95+ — почти без отрывов внутри слова; < 0,35 — полупечатное письмо',
    },
    { key: 'letter_spacing', label: 'Межбуквенный зазор', step: 0.005, digits: 3, unit: '×x' },
    { key: 'word_spacing', label: 'Межсловный интервал', step: 0.02, digits: 2, unit: '×x' },
    { key: 'end_of_line_squeeze', label: 'Сжатие у правого края', step: 0.02, digits: 2, unit: '', scale: 100, displayUnit: '%' },
    { key: 'entry_tail', label: 'Входной хвост слова', step: 0.02, digits: 2, unit: '×x' },
    { key: 'exit_tail', label: 'Выходной хвост слова', step: 0.02, digits: 2, unit: '×x' },
    {
      key: 'pen_lift_pause_prob',
      label: 'Вероятность микро-отрыва',
      step: 0.01,
      digits: 2,
      unit: '',
      scale: 100,
      displayUnit: '%',
    },
    { key: 'baseline_wave_amp', label: 'Волна строки', step: 0.01, digits: 2, unit: 'мм' },
    { key: 'baseline_wave_freq', label: 'Частота волны', step: 0.005, digits: 3, unit: 'ц/мм' },
    { key: 'baseline_slope', label: 'Уклон строки', step: 0.002, digits: 3, unit: 'dy/dx', signed: true },
    { key: 'fatigue_factor', label: 'Усталость к концу листа', step: 0.02, digits: 2, unit: '', scale: 100, displayUnit: '%' },
  ],
  liveliness: [
    { key: 'baseline_jitter', label: 'Дрейф базовой линии', step: 0.01, digits: 2, unit: '±мм' },
    { key: 'size_jitter', label: 'Разброс кегля', step: 0.005, digits: 3, unit: '±доли' },
    { key: 'slant_jitter_deg', label: 'Разброс наклона', step: 0.1, digits: 1, unit: '±°' },
    { key: 'hand_noise_amp', label: 'Низкочастотный дрейф руки', step: 0.005, digits: 3, unit: 'мм' },
    { key: 'hand_noise_scale_mm', label: 'Масштаб дрейфа руки', step: 1, digits: 0, unit: 'мм' },
    { key: 'tremor_amp', label: 'Микро-тремор пера', step: 0.002, digits: 3, unit: 'мм' },
    { key: 'tremor_freq', label: 'Частота тремора', step: 0.1, digits: 1, unit: 'ц/мм' },
    { key: 'cp_jitter', label: 'Дрожание точек Безье', step: 0.002, digits: 3, unit: '×x' },
    { key: 'callout_wobble', label: 'Живость выносных линий', step: 0.02, digits: 2, unit: '', scale: 100, displayUnit: '%' },
  ],
  caps: [
    { key: 'capital_scale', label: 'Масштаб прописных', step: 0.01, digits: 2, unit: '×' },
    { key: 'capital_flourish', label: 'Росчерк прописных', step: 0.02, digits: 2, unit: '', scale: 100, displayUnit: '%' },
    { key: 'digit_scale', label: 'Масштаб цифр', step: 0.01, digits: 2, unit: '×' },
    { key: 'digit_slant_delta', label: 'Отличие наклона цифр', step: 0.5, digits: 1, unit: '°', signed: true },
  ],
};

export const ARCHETYPE_HINTS: Record<string, string> = {
  school: 'Каллиграфичный прописной: наклон 18–24°, открытые петли, ровная строка, т → m-образное',
  compact: 'Мелкий экономный: 1,7–2,0 мм, уже овалы, т с перекладиной, г крючком',
  angular: 'Угловатый полупечатный: слабый наклон, острые повороты, частые отрывы пера',
  wide_sweeping: 'Широкий размашистый: крупные овалы, длинные хвосты слов, щедрые интервалы',
  fast_note: 'Быстрый рабочий конспект: упрощённые формы, живая волна строки, заметная усталость',
};

export const STATUS_LABELS: Record<string, string> = {
  draft: 'Черновик',
  committed: 'Использован',
  archived: 'В архиве',
};

export const ACTION_LABELS: Record<string, string> = {
  apply: 'Применён к листу',
  save: 'Сохранение .inkflow',
  export: 'Экспорт SVG',
  restore: 'Открытие проекта',
};
