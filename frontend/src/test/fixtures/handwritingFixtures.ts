import type {
  DemoSheetResponse,
  HandwritingProfile,
  HandwritingStateResponse,
  PackListResponse,
  PackSummary,
  RenderTextResponse,
  StyleParams,
} from '../../lib/types';

export const BASE_STYLE: StyleParams = {
  slant_deg: 16,
  x_height_mm: 2.05,
  aspect_ratio: 0.95,
  ascender_scale: 1,
  descender_scale: 0.95,
  roundness: 0.55,
  loop_openness: 0.55,
  hook_size: 1,
  oval_tilt_deg: 8,
  connectivity: 0.78,
  letter_spacing: 0.14,
  word_spacing: 0.85,
  end_of_line_squeeze: 0.35,
  baseline_wave_amp: 0.08,
  baseline_wave_freq: 0.06,
  baseline_slope: 0,
  baseline_jitter: 0.06,
  tremor_amp: 0.018,
  tremor_freq: 1.8,
  hand_noise_amp: 0.045,
  hand_noise_scale_mm: 26,
  overshoot: 0.03,
  entry_tail: 0.22,
  exit_tail: 0.25,
  capital_scale: 1,
  capital_flourish: 0.35,
  digit_scale: 1,
  digit_slant_delta: -2,
  fatigue_factor: 0.25,
  callout_wobble: 0.2,
  pen_lift_pause_prob: 0.16,
  size_jitter: 0.06,
  slant_jitter_deg: 2.2,
  cp_jitter: 0.028,
  hurry: 0.25,
  size_variability: 0.08,
  word_taper: 0.10,
  spacing_variability: 0.25,
};

export const SIGNATURE_CHARS = [
  'а', 'б', 'в', 'г', 'д', 'з', 'и', 'к', 'л', 'м', 'н', 'о', 'п',
  'р', 'с', 'т', 'у', 'ф', 'х', 'ч', 'ш', 'щ', 'ы', 'ь', 'я', 'В',
];

export function makeProfile(overrides: Partial<HandwritingProfile> = {}): HandwritingProfile {
  return {
    id: 'prof-1',
    name: 'Почерк №1 · Школьный',
    status: 'draft',
    created_at: '2026-12-05T10:00:00Z',
    updated_at: '2026-12-05T10:00:00Z',
    tags: ['Школьный'],
    seed: 123456,
    is_locked: false,
    notes: '',
    sample_preview_svg:
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 8" width="40mm" height="8mm"><path d="M0 6 L10 2" fill="none" stroke="#1E3F99"/></svg>',
    style: { ...BASE_STYLE },
    allograph_weights: { т: { t_bar: 0.4, t_cursive_m: 1.0, t_high: 0.3 } },
    allograph_signature: { т: 't_cursive_m' },
    feature_vector: [0.1, 0.2],
    archetype: 'school',
    uniqueness_score: 100,
    nearest_profile_id: null,
    nearest_profile_name: null,
    nearest_distance: null,
    has_collision_warning: false,
    min_uniqueness_distance: 0.55,
    engine_version: 2,
    base_pack_id: 'bellota_italic',
    donor_pack_ids: [],
    hybrid_mix: [],
    personal_letter_bias: { а: 0.04, н: -0.03 },
    pen_preset: 'ballpoint',
    ink_color: '#1D3C96',
    pen_width_mm: 0.27,
    ...overrides,
  };
}

export function makeHwState(overrides: Partial<HandwritingStateResponse> = {}): HandwritingStateResponse {
  const bounds = Object.fromEntries(
    Object.values(BASE_STYLE).map((v, i) => {
      const key = Object.keys(BASE_STYLE)[i];
      return [key, [v - 2, v + 2]];
    }),
  ) as Record<string, [number, number]>;
  bounds.slant_deg = [-6, 28];
  bounds.x_height_mm = [1.4, 3.2];
  bounds.roundness = [0, 1];
  bounds.connectivity = [0.1, 0.98];
  bounds.hurry = [0, 1];
  bounds.size_variability = [0, 0.16];
  bounds.word_taper = [0, 0.20];
  bounds.spacing_variability = [0, 0.60];

  return {
    active_profile_id: 'prof-1',
    active_profile: makeProfile(),
    demo_enabled: false,
    include_table: true,
    float_above_line_mm: 1.15,
    ink_color: '#1D3C96',
    pen_width_mm: 0.27,
    pen_preset: 'ballpoint',
    ink_opacity: 0.92,
    pen_presets: {
      pdf_ballpoint: { label_ru: 'Ручка как в PDF', pen_width_mm: 0.21, ink_opacity: 0.88 },
      fine: { label_ru: 'Тонкая игла', pen_width_mm: 0.22, ink_opacity: 0.9 },
      ballpoint: { label_ru: 'Шариковая', pen_width_mm: 0.27, ink_opacity: 0.92 },
      gel: { label_ru: 'Гелевая', pen_width_mm: 0.38, ink_opacity: 0.94 },
      fineliner: { label_ru: 'Линер', pen_width_mm: 0.45, ink_opacity: 0.96 },
    },
    style_bounds: bounds,
    style_defaults: { ...BASE_STYLE },
    style_descriptions_ru: {},
    archetypes: [
      { id: 'school', label: 'Школьный прописной' },
      { id: 'compact', label: 'Мелкий компактный' },
      { id: 'angular', label: 'Угловатый' },
      { id: 'wide_sweeping', label: 'Широкий размашистый' },
      { id: 'fast_note', label: 'Быстрый конспект' },
    ],
    signature_chars: SIGNATURE_CHARS,
    allograph_options: {
      т: [
        { id: 't_cursive_m', label: 'm-образное' },
        { id: 't_bar', label: 'С перекладиной' },
        { id: 't_high', label: 'Высокое' },
      ],
      а: [
        { id: 'a_cursive', label: 'Прописное' },
        { id: 'a_full_oval', label: 'Овальное' },
      ],
    },
    ...overrides,
  };
}

export function makeRenderResponse(profileId: string): RenderTextResponse {
  return {
    profile_id: profileId,
    strokes_mm: [
      [
        [6, 13.5],
        [8, 10],
        [10, 13.5],
      ],
      [
        [12, 13.5],
        [14, 10.5],
        [16, 13.5],
      ],
    ],
    lines: [
      {
        line_index: 0,
        text: 'Косилка',
        x0_mm: 6,
        x1_mm: 40,
        baseline_y_mm: 13.5,
        bbox_mm: [6, 8, 40, 15],
        stroke_indices: [0, 1],
      },
    ],
    svg: '<svg viewBox="0 0 50 20"></svg>',
    metrics: {
      pen_down_mm: 24.5,
      pen_up_mm: 3.2,
      lift_count: 1,
      stroke_count: 2,
      point_count: 6,
      char_count: 12,
      line_count: 1,
      elapsed_ms: 4.2,
      bbox_mm: [6, 10, 16, 13.5],
    },
    missing_chars: [],
  };
}

export function makeSheetResponse(profileId: string, profileName = 'Почерк №1 · Школьный'): DemoSheetResponse {
  return {
    profile_id: profileId,
    profile_name: profileName,
    page_index: 0,
    width_mm: 210.0157,
    height_mm: 297.0107,
    strokes_mm: [
      [
        [31.3, 66.2],
        [33.0, 64.1],
        [35.2, 66.2],
      ],
      [
        [37.0, 66.2],
        [39.5, 64.0],
        [41.0, 66.2],
      ],
      [
        [43.0, 66.2],
        [46.0, 64.2],
      ],
    ],
    lines: [
      {
        line_index: 0,
        text: 'предназначена для скашивания',
        x0_mm: 31.3,
        x1_mm: 120,
        baseline_y_mm: 66.2,
        bbox_mm: [31.3, 61, 120, 67.5],
        stroke_indices: [0, 1, 2],
      },
    ],
    svg: '<svg viewBox="0 0 210 297"></svg>',
    metrics: {
      pen_down_mm: 7628,
      pen_up_mm: 2140,
      lift_count: 2,
      stroke_count: 3,
      point_count: 8,
      char_count: 400,
      line_count: 1,
      elapsed_ms: 98.5,
      bbox_mm: [31.3, 61, 120, 67.5],
    },
    float_above_line_mm: 1.15,
  };
}


export function makePackSummary(
  packId: string,
  nameRu: string,
  opts: { builtin?: boolean; connected?: boolean; compat?: string[]; tags?: string[] } = {},
): PackSummary {
  const connected = opts.connected ?? true;
  return {
    info: {
      pack_id: packId,
      name_ru: nameRu,
      author: 'InkFlow fixtures',
      source_format: opts.tags?.includes('scan') ? 'scan' : 'ttf',
      license: 'OFL-1.1',
      builtin: opts.builtin ?? true,
      connected,
      inherent_slant_deg: 10,
      cap_height: 1.4,
      ascender_height: 1.7,
      descender_depth: 0.45,
      mean_advance: 0.95,
      coverage: 1,
      missing_required: [],
      tags: opts.tags ?? [],
      description_ru: `Описание базы ${nameRu}`,
    },
    krn_coverage: 101,
    krn_total: 101,
    missing_krn: [],
    allographs: 260,
    max_variants_per_char: 4,
    size_bytes: 30000,
    compatible_with: opts.compat ?? [],
  };
}

export function makePackList(): PackListResponse {
  const cursiveIds = ['bellota_italic', 'caveat', 'bad_script', 'propis', 'scan_student', 'my_hand'];
  const printIds = ['gost_a', 'neucha', 'underdog'];
  return {
    packs: [
      makePackSummary('bellota_italic', 'Bellota Рукопись', { compat: cursiveIds }),
      makePackSummary('caveat', 'Caveat Быстрый', { compat: cursiveIds }),
      makePackSummary('scan_student', 'Скан ученика', { tags: ['scan'], compat: cursiveIds }),
      makePackSummary('gost_a', 'ГОСТ А', { connected: false, compat: printIds }),
      makePackSummary('my_hand', 'Моя рука', { builtin: false, tags: ['scan'], compat: cursiveIds }),
    ],
    family_groups: ['school_cursive', 'formal_cursive', 'casual_print'],
    pen_presets: makeHwState().pen_presets!,
    allowed_extensions: ['.ttf', '.otf', '.woff', '.woff2', '.svg', '.jhf'],
  };
}
