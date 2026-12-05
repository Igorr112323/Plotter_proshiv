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
  | 'guides'
  | 'safeZone'
  | 'handwriting'
  | 'trajectory';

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
