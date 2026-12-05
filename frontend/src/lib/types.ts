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

export interface AppSettings {
  theme: ThemeMode;
  page: PageFormat;
  clip_top_mm: number;
  margin_left_mm: number;
  margin_right_mm: number;
  margin_bottom_mm: number;
  ink_preset: InkPreset;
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
