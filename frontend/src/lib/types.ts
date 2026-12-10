import type { EditorDocument } from './editor/model';
export type AppTab = 'import' | 'editor' | 'handwriting' | 'plotter';
export type ThemeMode = 'light' | 'dark' | 'system';
export type ResolvedTheme = 'light' | 'dark';
export type InkPreset = 'ballpoint_blue' | 'gel_navy' | 'violet' | 'black';
export type DocumentRole = 'blank' | 'filled';

export interface PageFormat {
  width_mm: number;
  height_mm: number;
  name: string;
}

export type TableAlignMode = 'virtual_grid' | 'match_source_y' | 'bottom_gravity';
export type AutoFitMode = 'section_flow' | 'per_line';
export type SourceMode = 'synthesize' | 'vectorize' | 'skip';
export type LabelRole = 'legend' | 'diagram';

/** Stage 4 single source of truth for baseline placement (replaces split +1.15 mm demo float). */
export interface BaselineGravityConfig {
  enabled: boolean;
  baseline_offset_mm: number;
  baseline_jitter_mm: number;
  auto_fit_height: boolean;
  line_fill_ratio: number;
  auto_squeeze_min: number;
  deskew_line: boolean;
  table_align_mode: TableAlignMode;
  table_padding_mm: number;
  table_sync_rows: boolean;
}

export const DEFAULT_GRAVITY: BaselineGravityConfig = {
  enabled: true,
  baseline_offset_mm: 0.15,
  baseline_jitter_mm: 0.12,
  auto_fit_height: true,
  line_fill_ratio: 0.32,
  auto_squeeze_min: 0.78,
  deskew_line: false,
  table_align_mode: 'virtual_grid',
  table_padding_mm: 2.5,
  table_sync_rows: true,
};

/** Mirrors backend ``fit_x_height_mm`` for live readout in the gravity inspector. */
export function fitXHeightMm(
  linePitchMm: number,
  cfg: BaselineGravityConfig,
  profileXHeightMm?: number,
): number {
  const pitch = Math.max(3.2, linePitchMm);
  let target = pitch * cfg.line_fill_ratio;
  if (!cfg.auto_fit_height && profileXHeightMm !== undefined) target = profileXHeightMm;
  if (cfg.auto_fit_height) {
    const bandCap = (pitch - 0.12) / 3.05;
    target = Math.min(target, Math.max(1.35, bandCap));
  }
  return Math.max(1.1, Math.min(3.2, target));
}

export interface AppSettings {
  theme: ThemeMode;
  page: PageFormat;
  clip_top_mm: number;
  margin_left_mm: number;
  margin_right_mm: number;
  margin_bottom_mm: number;
  ink_preset: InkPreset;
  gravity: BaselineGravityConfig;
  // Read-only legacy mirrors kept in sync with `gravity` by the backend
  snap_to_baseline: boolean;
  baseline_offset_mm: number;
  baseline_jitter_mm: number;
  auto_fit_line_height: boolean;
  show_left_sidebar: boolean;
  show_inspector: boolean;
}

export interface HealthResponse {
  status: 'ok';
  app_name: string;
  version: string;
  platform: string;
  python_version: string;
  frozen: boolean;
  timestamp: string;
  capabilities: Record<string, string | boolean>;
}

export interface SystemInfo {
  app_name: string;
  version: string;
  data_dir: string;
  frontend_dist: string;
  frontend_built: boolean;
  libraries: Record<string, string>;
}

export interface DocumentPageInfo {
  page_index: number;
  width_mm: number;
  height_mm: number;
  rotation: number;
  text_chars: number;
  underscore_spans: number;
  image_count: number;
  drawing_count: number;
  is_raster_scan: boolean;
  preview_url: string;
}

export interface DocumentInfo {
  document_id: string;
  role: DocumentRole;
  filename: string;
  size_bytes: number;
  page_count: number;
  page_formats: string[];
  pages: DocumentPageInfo[];
  uploaded_at: string;
}

export interface CurrentDocuments {
  blank: DocumentInfo | null;
  filled: DocumentInfo | null;
}

export interface ProjectManifest {
  format: 'inkflow-project';
  format_version: number;
  app_version: string;
  name: string;
  created_at: string;
  updated_at: string;
  documents: DocumentRole[];
  settings: AppSettings;
}

export interface OpenProjectResponse {
  manifest: ProjectManifest;
  documents: CurrentDocuments;
  editor?: EditorDocument | null;
}

export type LayerId =
  | 'blank'
  | 'original'
  | 'inkMask'
  | 'guides'
  | 'blocks'
  | 'safeZone'
  | 'handwriting'
  | 'trajectory';

export type LineSource = 'underscore' | 'vector' | 'raster' | 'hybrid';
export type BlockKind = 'lined_text' | 'table_text' | 'short_label' | 'callout_drawing';
export type AnalysisMode = 'subtract_blank' | 'ink_color_fallback' | 'clean_blank';
export type BBoxMm = [number, number, number, number];
export type PointMm = [number, number];

export interface RectMm {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface AnalysisOptions {
  dpi?: number;
  force_registration?: boolean;
  exclusions?: RectMm[];
  ink_hint?: 'auto' | 'blue' | 'black';
}

export interface DetectedLine {
  id: string;
  page_index: number;
  x0_mm: number;
  x1_mm: number;
  y_bottom_mm: number;
  source: LineSource;
  sources: string[];
  confidence: number;
  label_prefix: string | null;
  section_id: string | null;
  row_in_section: number;
  is_table_border: boolean;
}

export interface VirtualLine {
  x0_mm: number;
  x1_mm: number;
  y_bottom_mm: number;
  row_index: number;
}

export interface TableCell {
  id: string;
  table_id: string;
  row: number;
  col: number;
  bbox_mm: BBoxMm;
  is_header: boolean;
  header_text: string | null;
  virtual_lines: VirtualLine[];
}

export interface DetectedTable {
  id: string;
  page_index: number;
  bbox_mm: BBoxMm;
  source: 'vector' | 'raster' | 'hybrid';
  rows: number;
  cols: number;
  title: string | null;
  cells: TableCell[];
}

export interface BlockLine {
  bbox_mm: BBoxMm;
  baseline_y_mm: number | null;
  target_line_id: string | null;
  float_above_baseline_mm: number | null;
}

export interface HandwritingBlock {
  id: string;
  page_index: number;
  kind: BlockKind;
  bbox_mm: BBoxMm;
  line_id: string | null;
  cell_id: string | null;
  section_id: string | null;
  lines: BlockLine[];
  text: string;
  strokes_mm: PointMm[][];
  component_count: number;
  ink_area_mm2: number;
  float_above_baseline_mm: number | null;
  confidence: number;
}

export interface RegistrationResult {
  applied: boolean;
  method:
    | 'identity'
    | 'phase_translation'
    | 'orb_affine'
    | 'orb_ecc_affine'
    | 'orb_homography'
    | 'orb_ecc_homography'
    | 'failed_fallback_identity';
  dx_mm: number;
  dy_mm: number;
  scale_x: number;
  scale_y: number;
  rotation_deg: number;
  phase_response: number;
  inlier_ratio: number;
  correlation_before: number;
  correlation_after: number;
  matrix_filled_to_blank: number[][];
  elapsed_ms: number;
}

export interface SegmentationStats {
  mode: AnalysisMode;
  ink_rgb: [number, number, number] | null;
  chromatic_ink: boolean;
  ink_pixels: number;
  ink_area_mm2: number;
  component_count: number;
  excluded_regions: number;
}

export interface PageAnalysis {
  page_index: number;
  width_mm: number;
  height_mm: number;
  dpi: number;
  lines: DetectedLine[];
  tables: DetectedTable[];
  blocks: HandwritingBlock[];
  dominant_line_step_mm: number | null;
  registration: RegistrationResult | null;
  segmentation: SegmentationStats;
  artifacts: Partial<Record<'mask' | 'overlay' | 'aligned', string>>;
}

export interface AnalysisSummary {
  page_count: number;
  writing_lines: number;
  tables: number;
  table_cells: number;
  dominant_line_step_mm: number | null;
  total_blocks: number;
  lined_text: number;
  table_text: number;
  short_label: number;
  callout_drawing: number;
  vectorized_polylines: number;
  mean_float_above_baseline_mm: number | null;
}

export interface DocumentAnalysis {
  analysis_id: string;
  created_at: string;
  mode: AnalysisMode;
  elapsed_ms: number;
  blank_document_id: string | null;
  filled_document_id: string | null;
  pages: PageAnalysis[];
  summary: AnalysisSummary;
}

export interface LayerState {
  visible: boolean;
  opacity: number;
}

export interface DrawnStroke {
  id: string;
  pageIndex: number;
  kind: 'callout';
  points: Array<[number, number]>; // [x_mm, y_mm], top-left origin
}

// ---------------------------------------------------------------------------
// Stage 3: Single-line handwriting engine & Anti-Collision SQLite registry
// ---------------------------------------------------------------------------

export type ProfileStatus = 'draft' | 'committed' | 'archived';

export interface StyleParams {
  slant_deg: number;
  x_height_mm: number;
  aspect_ratio: number;
  ascender_scale: number;
  descender_scale: number;
  roundness: number;
  loop_openness: number;
  hook_size: number;
  oval_tilt_deg: number;
  connectivity: number;
  letter_spacing: number;
  word_spacing: number;
  end_of_line_squeeze: number;
  baseline_wave_amp: number;
  baseline_wave_freq: number;
  baseline_slope: number;
  baseline_jitter: number;
  tremor_amp: number;
  tremor_freq: number;
  hand_noise_amp: number;
  hand_noise_scale_mm: number;
  overshoot: number;
  entry_tail: number;
  exit_tail: number;
  capital_scale: number;
  capital_flourish: number;
  digit_scale: number;
  digit_slant_delta: number;
  fatigue_factor: number;
  callout_wobble: number;
  pen_lift_pause_prob: number;
  size_jitter: number;
  slant_jitter_deg: number;
  cp_jitter: number;
  hurry: number;
  size_variability: number;
  word_taper: number;
  spacing_variability: number;
}

export type StyleParamKey = keyof StyleParams;

export interface HandwritingProfile {
  id: string;
  name: string;
  status: ProfileStatus;
  created_at: string;
  updated_at: string;
  tags: string[];
  seed: number;
  is_locked: boolean;
  notes: string;
  sample_preview_svg: string;
  style: StyleParams;
  allograph_weights: Record<string, Record<string, number>>;
  allograph_signature: Record<string, string>;
  feature_vector: number[];
  archetype: string;
  uniqueness_score: number;
  nearest_profile_id: string | null;
  nearest_profile_name: string | null;
  nearest_distance: number | null;
  has_collision_warning: boolean;
  min_uniqueness_distance: number;
  // Stage 4.5 Human Handwriting Engine v2 (optional in older fixtures/backups)
  engine_version?: number;
  base_pack_id?: string;
  donor_pack_ids?: string[];
  hybrid_mix?: number[];
  personal_letter_bias?: Record<string, number>;
  pen_preset?: PenPresetId;
  ink_color?: string;
  pen_width_mm?: number;
}

export type PenPresetId = 'pdf_ballpoint' | 'fine' | 'ballpoint' | 'gel' | 'fineliner';

export interface PenPresetMeta {
  label_ru: string;
  pen_width_mm: number;
  ink_opacity: number;
}

export interface PackInfo {
  pack_id: string;
  name_ru: string;
  pack_category?: 'cursive' | 'semi_print' | 'drafting';
  author: string;
  source_format: string;
  source_url?: string;
  license: string;
  builtin: boolean;
  connected: boolean;
  inherent_slant_deg: number;
  cap_height: number;
  ascender_height: number;
  descender_depth: number;
  mean_advance: number;
  coverage: number;
  missing_required: string[];
  tags?: string[];
  description_ru?: string;
}

export interface PackSummary {
  info: PackInfo;
  krn_coverage: number;
  krn_total: number;
  missing_krn: string[];
  allographs: number;
  max_variants_per_char: number;
  size_bytes: number;
  compatible_with: string[];
}

export interface PackListResponse {
  packs: PackSummary[];
  family_groups: string[];
  pen_presets: Record<PenPresetId, PenPresetMeta>;
  allowed_extensions: string[];
}

export interface UniquenessInfo {
  uniqueness_score: number;
  nearest_profile_id: string | null;
  nearest_profile_name: string | null;
  nearest_distance: number | null;
  has_collision_warning: boolean;
  compared_against: number;
  generation_ms: number;
  label_ru: string;
}

export interface GenerateProfileRequest {
  name?: string | null;
  archetype?: string | null;
  candidates?: number;
  min_uniqueness_distance?: number;
  seed?: number | null;
}

export interface GenerateProfileResponse {
  profile: HandwritingProfile;
  uniqueness: UniquenessInfo;
}

export interface ProfilePatchRequest {
  name?: string | null;
  tags?: string[] | null;
  notes?: string | null;
  is_locked?: boolean | null;
  status?: ProfileStatus | null;
  style?: Partial<StyleParams> | null;
  allograph_signature?: Record<string, string> | null;
  allograph_weights?: Record<string, Record<string, number>> | null;
  base_pack_id?: string | null;
  donor_pack_ids?: string[] | null;
  hybrid_mix?: number[] | null;
  personal_letter_bias?: Record<string, number> | null;
  pen_preset?: PenPresetId | null;
  ink_color?: string | null;
  pen_width_mm?: number | null;
}

export interface CommitProfileRequest {
  project_name?: string;
  pages_count?: number;
  action?: 'apply' | 'save' | 'export' | 'restore';
}

export interface ProfileUsageEntry {
  id: number;
  profile_id: string;
  project_name: string;
  used_at: string;
  pages_count: number;
  action: string;
}

export interface ProfileListResponse {
  profiles: HandwritingProfile[];
  total: number;
  committed_count: number;
}

export interface RenderTextRequest {
  continuous?: boolean;
  profile_id?: string | null;
  profile?: HandwritingProfile | null;
  style_override?: Partial<StyleParams> | null;
  text: string;
  x_mm?: number;
  baseline_y_mm?: number;
  max_width_mm?: number;
  line_pitch_mm?: number;
  max_lines?: number;
  min_squeeze?: number;
  ink_color?: string;
  pen_width_mm?: number;
  pen_preset?: PenPresetId;
  ink_opacity?: number;
  flatten_tolerance_mm?: number;
  page_index?: number;
}

export interface StrokeMetrics {
  pen_down_mm: number;
  pen_up_mm: number;
  lift_count: number;
  stroke_count: number;
  point_count: number;
  char_count: number;
  line_count: number;
  elapsed_ms: number;
  bbox_mm: BBoxMm | null;
}

export interface SynthesizedLine {
  line_index: number;
  text: string;
  x0_mm: number;
  x1_mm: number;
  baseline_y_mm: number;
  bbox_mm: BBoxMm;
  stroke_indices: number[];
  applied_squeeze?: number;
}

export interface RenderTextResponse {
  profile_id: string;
  strokes_mm: PointMm[][];
  lines: SynthesizedLine[];
  svg: string;
  metrics: StrokeMetrics;
  missing_chars: string[];
  truncated?: boolean;
}

export interface WorksheetImportResult {
  pack_id: string;
  extracted_chars: number;
  total_variants: number;
  cyrillic_coverage_pct: number;
  missing_chars: string[];
  missing_variants: string[];
  substituted: string[];
  estimated_dpi: number[];
  enhanced: boolean;
  ink_components_before: number;
  ink_components_after: number;
  micro_components_before: number;
  micro_components_after: number;
  warnings: string[];
  rotated_pages: number;
  preview: RenderTextResponse;
}

export interface BatchPackImportResult {
  filename: string;
  summary: PackSummary | null;
  cyrillic_coverage: number;
  cyrillic_total: number;
  preview: RenderTextResponse | null;
  warning: string | null;
  error: string | null;
}

export interface DemoSheetRequest {
  profile_id?: string | null;
  profile?: HandwritingProfile | null;
  page_index?: number;
  include_table?: boolean;
  gravity?: Partial<BaselineGravityConfig> | null;
  float_above_line_mm?: number;
  ink_color?: string;
  pen_width_mm?: number;
  pen_preset?: PenPresetId;
  ink_opacity?: number;
  seed_salt?: number;
}

export interface DemoSheetResponse {
  profile_id: string;
  profile_name: string;
  page_index: number;
  width_mm: number;
  height_mm: number;
  strokes_mm: PointMm[][];
  lines: SynthesizedLine[];
  svg: string;
  metrics: StrokeMetrics;
  float_above_line_mm: number;
}

export interface ArchetypeOption {
  id: string;
  label: string;
}

export interface AllographOption {
  id: string;
  label: string;
}

export interface HandwritingStateResponse {
  active_profile_id: string | null;
  active_profile: HandwritingProfile | null;
  demo_enabled: boolean;
  use_pipeline?: boolean;
  has_pipeline_page?: boolean;
  gravity?: BaselineGravityConfig;
  include_table: boolean;
  float_above_line_mm: number;
  ink_color: string;
  pen_width_mm: number;
  pen_preset?: PenPresetId;
  ink_opacity?: number;
  pen_presets?: Record<PenPresetId, PenPresetMeta>;
  style_bounds: Record<string, [number, number]>;
  style_defaults: StyleParams;
  style_descriptions_ru: Record<string, string>;
  archetypes: ArchetypeOption[];
  signature_chars: string[];
  allograph_options: Record<string, AllographOption[]>;
}

export interface DemoStatePatch {
  active_profile_id?: string;
  demo_enabled?: boolean;
  use_pipeline?: boolean;
  include_table?: boolean;
  gravity?: Partial<BaselineGravityConfig>;
  float_above_line_mm?: number;
  ink_color?: string;
  pen_width_mm?: number;
  pen_preset?: PenPresetId;
  ink_opacity?: number;
  project_name?: string;
}

export interface ProfileBackup {
  format: 'inkflow-profiles-backup';
  version: number;
  exported_at: string;
  profiles: HandwritingProfile[];
  usage: ProfileUsageEntry[];
}

export interface RestoreBackupResponse {
  imported: number;
  updated: number;
  usage_imported: number;
  total_committed: number;
}

// ---------------------------------------------------------------------------
// Stage 4: Pluggable OCR/HTR & unified DocumentBlock page pipeline
// ---------------------------------------------------------------------------

export type OcrProviderKind = 'manual_edit' | 'vision_api' | 'direct_vectorize' | 'local_htr';
export type VisionProtocol = 'openai_compatible' | 'gemini' | 'anthropic';
export type ProtocolPreset =
  | 'openai'
  | 'openrouter'
  | 'groq'
  | 'qwen'
  | 'ollama'
  | 'lmstudio'
  | 'vllm'
  | 'gemini'
  | 'anthropic'
  | 'custom';

export interface OcrSettingsPublic {
  provider: OcrProviderKind;
  preset: ProtocolPreset;
  protocol: VisionProtocol;
  base_url: string;
  model: string;
  timeout_s: number;
  max_retries: number;
  batch_size: number;
  crop_dpi: number;
  auto_run_preset_for_krn: boolean;
  has_api_key: boolean;
  masked_api_key: string | null;
  vault_backend: 'dpapi' | 'fallback';
  cached_entries: number;
}

/** `api_key`: undefined = keep, '' = clear, non-empty = save into OS vault. */
export interface OcrSettingsUpdate {
  provider?: OcrProviderKind;
  preset?: ProtocolPreset;
  protocol?: VisionProtocol;
  base_url?: string;
  model?: string;
  timeout_s?: number;
  max_retries?: number;
  batch_size?: number;
  crop_dpi?: number;
  auto_run_preset_for_krn?: boolean;
  api_key?: string;
}

export interface OcrPresetInfo {
  key: ProtocolPreset;
  label_ru: string;
  protocol: VisionProtocol;
  base_url: string;
  default_model: string;
  requires_key: boolean;
}

export interface OcrProviderInfo {
  id: OcrProviderKind;
  label_ru: string;
  offline: boolean;
  available: boolean;
  description_ru: string;
}

export interface OcrPresetsResponse {
  presets: OcrPresetInfo[];
  providers: OcrProviderInfo[];
  vault_backend: 'dpapi' | 'fallback';
  vault_warning: string | null;
}

export interface OcrTestRequest {
  protocol?: VisionProtocol;
  base_url?: string;
  model?: string;
  api_key?: string;
  timeout_s?: number;
}

export interface OcrTestResponse {
  ok: boolean;
  message: string;
  latency_ms: number;
  model: string;
}

export interface OcrRunRequest {
  scope?: 'page' | 'document' | 'block';
  page_index?: number;
  block_ids?: string[];
  provider?: OcrProviderKind;
  force_overwrite?: boolean;
  use_cache?: boolean;
  rebuild?: boolean;
}

export interface OcrRunResponse {
  provider: string;
  scope: string;
  pages: number[];
  requested: number;
  recognized: number;
  skipped_user_edited: number;
  cache_hits: number;
  api_requests: number;
  elapsed_ms: number;
  pending_manual: string[];
  rebuild_ms: number;
}

export interface DocumentBlock {
  id: string;
  page_index: number;
  kind: BlockKind;
  bbox_mm: BBoxMm;
  line_id: string | null;
  cell_id: string | null;
  section_id: string | null;
  row_in_section: number | null;
  column_in_cell: number | null;
  label_role: LabelRole | null;
  source_mode: SourceMode;
  ocr_text: string;
  ocr_confidence: number | null;
  ocr_provider: string | null;
  text: string;
  rendered_text: string;
  is_user_edited: boolean;
  target_baseline_mm: number | null;
  rule_y_mm: number | null;
  measured_source_baseline_mm: number | null;
  measured_float_mm: number | null;
  applied_shift_mm: number;
  baseline_override_mm: number | null;
  measured_tilt_deg: number;
  shelf_y_mm: number | null;
  auto_fit_mode: AutoFitMode;
  computed_x_height_mm: number | null;
  applied_squeeze: number;
  overflow_warning: boolean;
  collision_warning: boolean;
  strokes_mm: PointMm[][];
  ink_area_mm2: number;
  vectorized_at: string | null;
  rendered_with_profile_id: string | null;
}

export interface DocumentPagePipeline {
  page_index: number;
  analysis_id: string;
  width_mm: number;
  height_mm: number;
  blocks: DocumentBlock[];
  revision: number;
  updated_at: string;
}

export interface BlockPatchRequest {
  text?: string;
  source_mode?: SourceMode;
  auto_fit_mode?: AutoFitMode;
  baseline_override_mm?: number;
  clear_baseline_override?: boolean;
  mark_user_edited?: boolean;
  apply_ocr?: boolean;
  force_overwrite?: boolean;
  rebuild?: boolean;
}
