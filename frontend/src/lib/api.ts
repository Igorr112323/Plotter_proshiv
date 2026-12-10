import type { EditorDocument } from './editor/model';
import type {
  AnalysisOptions,
  AppSettings,
  BatchPackImportResult,
  BlockPatchRequest,
  CommitProfileRequest,
  CurrentDocuments,
  DemoSheetRequest,
  DemoSheetResponse,
  DemoStatePatch,
  DocumentAnalysis,
  DocumentInfo,
  DocumentPagePipeline,
  DocumentRole,
  GenerateProfileRequest,
  GenerateProfileResponse,
  HandwritingProfile,
  HandwritingStateResponse,
  HealthResponse,
  OcrPresetsResponse,
  OcrRunRequest,
  OcrRunResponse,
  OcrSettingsPublic,
  OcrSettingsUpdate,
  OcrTestRequest,
  OcrTestResponse,
  OpenProjectResponse,
  PackListResponse,
  PackSummary,
  PenPresetId,
  ProfileBackup,
  ProfileListResponse,
  ProfilePatchRequest,
  ProfileStatus,
  ProfileUsageEntry,
  RenderTextRequest,
  RenderTextResponse,
  RestoreBackupResponse,
  SystemInfo,
  WorksheetImportResult,
} from './types';
import { downloadBlob, safeFilename } from './utils';

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function parseError(response: Response): Promise<never> {
  let message = `Ошибка сервера (${response.status})`;
  try {
    const body = await response.json();
    if (typeof body?.detail === 'string') {
      message = body.detail;
    } else if (Array.isArray(body?.detail)) {
      message = body.detail
        .map((item: { msg?: string; loc?: unknown[] }) => item.msg ?? 'Ошибка валидации')
        .join('; ');
    }
  } catch {
    if (response.status >= 500) message = 'Локальное ядро временно недоступно';
  }
  throw new ApiError(message, response.status);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      ...(init?.body && !(init.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) await parseError(response);
  return (await response.json()) as T;
}

export type SheetCorner = 'br' | 'bl' | 'tl' | 'tr';
export type SheetState = {
  saved: null | {sheetWidthMm: number; sheetHeightMm: number; createdAt: string; port: string; corners: Record<SheetCorner, {x: number; y: number}>};
  draft: null | {width: number; height: number; port: string; corners: Partial<Record<SheetCorner, {x: number; y: number}>>; errors: string[]; fit?: null | {fits:boolean; angleDegrees:number; widthMm:number; heightMm:number}; session_valid: boolean};
};
export type CalibrationState = { initial: 'up' | 'down' | 'unknown' | null; next_index: number; pending: string | null; candidates: string[]; observations: {command: string; result: string}[] };
export type PdfTrace = { id: string; page: number; pages: number; width_mm: number; height_mm: number; strokes: number[][][]; count: number; image: string; mode: 'vector' | 'scan'; warning: string };
export type SheetJobStatus = {state: string; sent: number; total: number; stroke: number; strokes: number; error: string | null; pen_at_stop?: 'up' | 'down' | 'unknown'; can_raise?: boolean};
export type PlotterSnapshot = {
  connected: boolean; desynced: boolean; report_mm_verified: boolean; pen_calibrated: boolean; pen_state: 'up' | 'down' | 'unknown'; hold_confirmed: boolean; log: string[]; no_limit_switches: boolean; settings: Record<string, number>; pen_commands: {up: string; down: string} | null; pen_z_bounds: {min: number; max: number};
  status: { state: string; mpos: Array<number | null> | null; mpos_derived: boolean; wpos: Array<number | null> | null; feed: number | null; spindle: number | null; pins: string } | null;
  job: { state: string; total: number; acked: number; error: string | null };
};

export type PhotoFeatures = { slant_deg: number; x_height_px: number; aspect_ratio: number; spacing_ratio: number; warnings: string[] };
export type PhotoMatch = { features: PhotoFeatures; status: string; warnings: string[]; candidates: { profile_id: string; name: string; base_pack_id: string; confidence_pct: number; status: string; explanation: string; preview_svg: string }[] };

export const api = {
  matchPhoto: (file: File) => { const body = new FormData(); body.append('file', file); return request<PhotoMatch>('/api/handwriting/match-photo', { method: 'POST', body }); },
  clonePhoto: (file: File, name: string, base: string) => { const body = new FormData(); body.append('file', file); body.append('name', name); body.append('base_pack_id', base); return request<{ profile: HandwritingProfile; preview_svg: string; warnings: string[] }>('/api/handwriting/clone-from-photo', { method: 'POST', body }); },
  selectPhotoReuse: (id: string) => request<{ explicit_reuse: boolean }>(`/api/handwriting/profiles/${encodeURIComponent(id)}/select-reuse`, { method: 'POST' }),

  plotterSheetPreview: (editor: EditorDocument, continuous = false) => request<{page_id: string; strokes: number[][][]; work_offsets: number[][][] | null}>('/api/plotter/sheet/preview', {method:'POST', body:JSON.stringify({editor,continuous})}),
  plotterSheetPrepare: (editor: EditorDocument, continuous = false) => request<{prepared:boolean}>('/api/plotter/sheet/prepare', {method:'POST', body:JSON.stringify({editor,continuous})}),
  plotterSheetConfirm: () => request<SheetJobStatus>('/api/plotter/sheet/confirm', {method:'POST', body:JSON.stringify({confirmed:true})}),
  plotterSheetCancel: () => request<{prepared:boolean}>('/api/plotter/sheet/cancel', {method:'POST'}),
  plotterSheetJob: () => request<SheetJobStatus>('/api/plotter/sheet/job'),
  plotterSheetPause: () => request<SheetJobStatus>('/api/plotter/pause', {method:'POST'}),
  plotterSheetResume: () => request<SheetJobStatus>('/api/plotter/resume', {method:'POST'}),
  plotterSheetRaise: () => request<SheetJobStatus>('/api/plotter/sheet/raise-after-stop', {method:'POST', body:JSON.stringify({confirmed:true})}),
  plotterPdfInfo: (file: File) => { const body = new FormData(); body.append('file',file); return request<{pages:number}>('/api/plotter/sheet/pdf/info', {method:'POST',body}); },
  plotterPdfTrace: (file: File, page: number, mode: 'vector' | 'scan', ink: string, tolerance: number) => { const body = new FormData(); body.append('file',file); body.append('page_number',String(page)); body.append('mode',mode); body.append('ink',ink); body.append('tolerance',String(tolerance)); return request<PdfTrace>('/api/plotter/sheet/pdf/trace', {method:'POST',body}); },
  plotterPdfPrepare: (trace_id: string) => request<{prepared:boolean}>('/api/plotter/sheet/pdf/prepare', {method:'POST',body:JSON.stringify({trace_id,reviewed:true})}),
  plotterSheet: () => request<SheetState>('/api/plotter/sheet'),
  plotterSheetStart: () => request<SheetState>('/api/plotter/sheet/start', {method:'POST', body:JSON.stringify({width:210, height:297})}),
  plotterSheetJog: (x: number, y: number) => request<SheetState>('/api/plotter/sheet/jog', {method:'POST', body:JSON.stringify({x,y})}),
  plotterSheetCapture: (corner: SheetCorner) => request<SheetState>('/api/plotter/sheet/capture', {method:'POST', body:JSON.stringify({corner, pen_manually_raised:true})}),
  plotterSheetFinish: () => request<SheetState>('/api/plotter/sheet/finish', {method:'POST'}),
  plotterSheetReset: () => request<SheetState>('/api/plotter/sheet/reset', {method:'POST', body:JSON.stringify({confirmed:true})}),
  plotterCalibration: () => request<CalibrationState>('/api/plotter/calibration'),
  plotterCalibrationStart: (initial: 'up' | 'down' | 'unknown') => request<CalibrationState>('/api/plotter/calibration/start', {method:'POST', body:JSON.stringify({initial})}),
  plotterCalibrationTest: (index: number) => request<CalibrationState>('/api/plotter/calibration/test', {method:'POST', body:JSON.stringify({index, confirmed:true})}),
  plotterCalibrationObserve: (result: 'up' | 'down' | 'no_move') => request<CalibrationState>('/api/plotter/calibration/observe', {method:'POST', body:JSON.stringify({result})}),
  plotterCalibrationSkip: () => request<CalibrationState>('/api/plotter/calibration/skip', {method:'POST'}),
  plotterCalibrationFinish: (up: string, down: string) => request<{calibrated: boolean}>('/api/plotter/calibration/finish', {method:'POST', body:JSON.stringify({up, down})}),
  plotterTerminal: (command: string) => request<{lines: string[]}>('/api/plotter/terminal', {method:'POST', body:JSON.stringify({command})}),
  plotterPorts: () => request<{port: string; description: string}[]>('/api/plotter/ports'),
  plotterConnect: (body: { port: string; baud: number; transport: 'serial' | 'bluetooth'; channel: number; pen_raised_confirmed: boolean }) => request<PlotterSnapshot>('/api/plotter/connect', { method: 'POST', body: JSON.stringify(body) }),
  plotterDisconnect: () => request<PlotterSnapshot>('/api/plotter/disconnect', {method: 'POST'}),
  plotterStatus: () => request<PlotterSnapshot>('/api/plotter/status'),
  plotterSnapshot: () => request<PlotterSnapshot>('/api/plotter/snapshot'),
  plotterProfile: (body: object) => request<{status: string}>('/api/plotter/profile', {method: 'POST', body: JSON.stringify(body)}),
  plotterSettings: () => request<Record<string, number>>('/api/plotter/settings'),
  plotterWriteSetting: (number: number, value: number) => request('/api/plotter/settings', {method: 'POST', body: JSON.stringify({number, value})}),
  plotterJog: (body: {x: number; y: number; feed: number}) => request('/api/plotter/jog', {method: 'POST', body: JSON.stringify(body)}),
  plotterPen: (action: 'up' | 'down') => request('/api/plotter/pen', {method: 'POST', body: JSON.stringify({action})}),
  plotterZero: () => request('/api/plotter/zero', {method: 'POST'}),
  plotterReturn: () => request('/api/plotter/return', {method: 'POST'}),
  plotterHome: () => request('/api/plotter/home', {method: 'POST'}),
  plotterRun: (lines: string[]) => request<PlotterSnapshot>('/api/plotter/run', {method: 'POST', body: JSON.stringify({lines, confirmed: true})}),
  plotterPause: () => request<PlotterSnapshot>('/api/plotter/pause', {method: 'POST'}),
  plotterResume: () => request<PlotterSnapshot>('/api/plotter/resume', {method: 'POST'}),
  plotterStop: () => request<PlotterSnapshot>('/api/plotter/stop', {method: 'POST'}),

  health: () => request<HealthResponse>('/api/health'),
  systemInfo: () => request<SystemInfo>('/api/system/info'),

  getSettings: () => request<AppSettings>('/api/settings'),
  updateSettings: (patch: Partial<AppSettings>) =>
    request<AppSettings>('/api/settings', { method: 'PATCH', body: JSON.stringify(patch) }),
  resetSettings: () => request<AppSettings>('/api/settings/reset', { method: 'POST' }),

  getCurrentDocuments: () => request<CurrentDocuments>('/api/documents/current'),
  uploadDocument: (role: DocumentRole, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<DocumentInfo>(`/api/documents/upload?role=${role}`, {
      method: 'POST',
      body: form,
    });
  },
  loadDemoDocuments: () =>
    request<CurrentDocuments>('/api/documents/demo', { method: 'POST' }),
  deleteDocument: (documentId: string) =>
    request<CurrentDocuments>(`/api/documents/${documentId}`, { method: 'DELETE' }),

  runAnalysis: (options: AnalysisOptions = {}) =>
    request<DocumentAnalysis>('/api/analysis/run', {
      method: 'POST',
      body: JSON.stringify(options),
    }),
  getCurrentAnalysis: () => request<DocumentAnalysis | null>('/api/analysis/current'),
  updateExclusions: (analysisId: string, options: AnalysisOptions) =>
    request<DocumentAnalysis>(`/api/analysis/${encodeURIComponent(analysisId)}/exclusions`, {
      method: 'POST',
      body: JSON.stringify(options),
    }),

  openProject: (file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<OpenProjectResponse>('/api/project/open', { method: 'POST', body: form });
  },

  async downloadProject(name: string, editor?: EditorDocument): Promise<void> {
    const response = editor
      ? await fetch('/api/project/download-with-editor', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({name, editor}) })
      : await fetch(`/api/project/download?name=${encodeURIComponent(name)}`);
    if (!response.ok) await parseError(response);
    const blob = await response.blob();
    downloadBlob(blob, `${safeFilename(name, 'InkFlow-проект')}.inkflow`);
  },

  async exportProjectPage(editor: EditorDocument, documentPage: number, format: 'png' | 'pdf' | 'commands'): Promise<void> {
    const response = await fetch(`/api/exports/project/${format}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ editor, editor_page: 0, document_page: documentPage, include_guides: true }),
    });
    if (!response.ok) await parseError(response);
    downloadBlob(await response.blob(), `inkflow-page-${documentPage + 1}.${format === 'commands' ? 'json' : format}`);
  },
  async exportEditor(editor: EditorDocument, format: 'svg' | 'png' | 'pdf' | 'jsonl'): Promise<void> {
    const response = await fetch(`/api/exports/editor/${format}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ editor, page: 0, include_guides: true }),
    });
    if (!response.ok) await parseError(response);
    downloadBlob(await response.blob(), `inkflow-editor-1.${format}`);
  },
  async exportPageSvg(pageIndex: number, includeSafeZone: boolean): Promise<void> {
    const params = new URLSearchParams({
      page: String(pageIndex),
      include_safe_zone: String(includeSafeZone),
    });
    const response = await fetch(`/api/exports/page.svg?${params.toString()}`);
    if (!response.ok) await parseError(response);
    const blob = await response.blob();
    downloadBlob(blob, `inkflow-page-${pageIndex + 1}.svg`);
  },

  // --- Stage 3: Handwriting engine & Anti-Collision registry ---
  getHandwritingState: (ensureProfile = false) =>
    request<HandwritingStateResponse>(`/api/handwriting/state?ensure_profile=${ensureProfile}`),
  patchHandwritingState: (patch: DemoStatePatch) =>
    request<HandwritingStateResponse>('/api/handwriting/state', {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
  listHandwritingProfiles: (opts?: {
    status?: ProfileStatus;
    search?: string;
    tag?: string;
    limit?: number;
    offset?: number;
  }) => {
    const params = new URLSearchParams();
    if (opts?.status) params.set('status', opts.status);
    if (opts?.search) params.set('search', opts.search);
    if (opts?.tag) params.set('tag', opts.tag);
    if (opts?.limit) params.set('limit', String(opts.limit));
    if (opts?.offset) params.set('offset', String(opts.offset));
    const qs = params.toString();
    return request<ProfileListResponse>(`/api/handwriting/profiles${qs ? `?${qs}` : ''}`);
  },
  generateHandwritingProfile: (req: GenerateProfileRequest = {}) =>
    request<GenerateProfileResponse>('/api/handwriting/profiles/generate', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  getHandwritingProfile: (id: string) =>
    request<HandwritingProfile>(`/api/handwriting/profiles/${encodeURIComponent(id)}`),
  patchHandwritingProfile: (id: string, patch: ProfilePatchRequest) =>
    request<HandwritingProfile>(`/api/handwriting/profiles/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
  forkHandwritingProfile: (id: string) =>
    request<HandwritingProfile>(`/api/handwriting/profiles/${encodeURIComponent(id)}/fork`, {
      method: 'POST',
    }),
  commitHandwritingProfile: (id: string, req: CommitProfileRequest = {}) =>
    request<HandwritingProfile>(`/api/handwriting/profiles/${encodeURIComponent(id)}/commit`, {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  deleteHandwritingProfile: (id: string, hard = false) =>
    request<{ id: string; result: 'deleted' | 'archived' }>(
      `/api/handwriting/profiles/${encodeURIComponent(id)}?hard=${hard}`,
      { method: 'DELETE' },
    ),
  getHandwritingUsage: (id: string, limit = 50) =>
    request<ProfileUsageEntry[]>(
      `/api/handwriting/profiles/${encodeURIComponent(id)}/usage?limit=${limit}`,
    ),
  renderHandwritingText: (req: RenderTextRequest) =>
    request<RenderTextResponse>('/api/handwriting/render', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  previewDemoSheet: (req: DemoSheetRequest, activate = true) =>
    request<DemoSheetResponse>(`/api/handwriting/preview-demo-sheet?activate=${activate}`, {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  restoreHandwritingBackup: (backup: ProfileBackup, mode: 'merge' | 'replace' = 'merge') =>
    request<RestoreBackupResponse>(`/api/handwriting/restore?mode=${mode}`, {
      method: 'POST',
      body: JSON.stringify(backup),
    }),
  // --- Stage 4.5: StrokePack bases (list / preview / import / delete / personal habits) ---
  listHandwritingPacks: () => request<PackListResponse>('/api/handwriting/packs'),
  previewHandwritingPack: (
    packId: string,
    opts: { text?: string; slant_deg?: number; hurry?: number; pen_preset?: PenPresetId } = {},
  ) => {
    const params = new URLSearchParams();
    if (opts.text) params.set('text', opts.text);
    if (opts.slant_deg !== undefined) params.set('slant_deg', String(opts.slant_deg));
    if (opts.hurry !== undefined) params.set('hurry', String(opts.hurry));
    if (opts.pen_preset) params.set('pen_preset', opts.pen_preset);
    const qs = params.toString();
    return request<RenderTextResponse>(
      `/api/handwriting/packs/${encodeURIComponent(packId)}/preview${qs ? `?${qs}` : ''}`,
    );
  },
  sampleLetterBias: (seed?: number) =>
    request<Record<string, number>>(
      `/api/handwriting/packs/sample-bias${seed !== undefined ? `?seed=${seed}` : ''}`,
    ),
  importHandwritingWorksheet: (files: File[], name: string, mode: 'compact' | 'full', enhance = true) => {
    const form = new FormData();
    files.forEach((file) => form.append('files', file));
    form.append('name', name);
    form.append('mode', mode);
    form.append('enhance', String(enhance));
    return request<WorksheetImportResult>('/api/handwriting/worksheet/import', { method: 'POST', body: form });
  },
  importHandwritingPackBatch: (files: File[], markCursive = false) => {
    const form = new FormData();
    files.forEach((file) => form.append('files', file));
    form.append('mark_cursive', String(markCursive));
    return request<BatchPackImportResult[]>('/api/handwriting/packs/import-batch', {
      method: 'POST', body: form,
    });
  },
  importHandwritingPack: (
    file: File,
    opts: {
      name_ru?: string;
      connected?: boolean;
      deslant?: boolean;
      fill_missing?: boolean;
      donor_pack_id?: string;
    } = {},
  ) => {
    const form = new FormData();
    form.append('file', file);
    if (opts.name_ru) form.append('name_ru', opts.name_ru);
    if (opts.connected !== undefined) form.append('connected', String(opts.connected));
    if (opts.deslant !== undefined) form.append('deslant', String(opts.deslant));
    if (opts.fill_missing !== undefined) form.append('fill_missing', String(opts.fill_missing));
    if (opts.donor_pack_id) form.append('donor_pack_id', opts.donor_pack_id);
    return request<PackSummary>('/api/handwriting/packs/import', { method: 'POST', body: form });
  },
  deleteHandwritingPack: (packId: string) =>
    request<{ pack_id: string; result: string }>(
      `/api/handwriting/packs/${encodeURIComponent(packId)}`,
      { method: 'DELETE' },
    ),

  // --- Stage 4: OCR/HTR & unified page pipeline ---
  getOcrSettings: () => request<OcrSettingsPublic>('/api/ocr/settings'),
  updateOcrSettings: (patch: OcrSettingsUpdate) =>
    request<OcrSettingsPublic>('/api/ocr/settings', {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
  getOcrPresets: () => request<OcrPresetsResponse>('/api/ocr/presets'),
  testOcrConnection: (req: OcrTestRequest) =>
    request<OcrTestResponse>('/api/ocr/test', { method: 'POST', body: JSON.stringify(req) }),
  runOcr: (req: OcrRunRequest) =>
    request<OcrRunResponse>('/api/ocr/run', { method: 'POST', body: JSON.stringify(req) }),
  cancelOcr: () =>
    request<{ cancelled: boolean; message: string }>('/api/ocr/cancel', { method: 'POST' }),
  clearOcrCache: () =>
    request<{ removed: number; cached_entries: number }>('/api/ocr/cache', { method: 'DELETE' }),
  blockCropUrl: (pageIndex: number, blockId: string, padMm?: number) => {
    const params = new URLSearchParams({ page_index: String(pageIndex) });
    if (padMm !== undefined) params.set('pad_mm', String(padMm));
    return `/api/ocr/blocks/${encodeURIComponent(blockId)}/crop?${params.toString()}`;
  },
  buildPipeline: (req: { page_index?: number; run_ocr?: boolean; force?: boolean } = {}) =>
    request<DocumentPagePipeline>('/api/pipeline/build', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  getPipelinePage: (pageIndex: number, create = true) =>
    request<DocumentPagePipeline>(
      `/api/pipeline/pages/${pageIndex}?create=${create}`,
    ),
  patchPipelineBlock: (pageIndex: number, blockId: string, patch: BlockPatchRequest) =>
    request<DocumentPagePipeline>(
      `/api/pipeline/pages/${pageIndex}/blocks/${encodeURIComponent(blockId)}`,
      { method: 'PATCH', body: JSON.stringify(patch) },
    ),
  rebuildPipelinePage: (pageIndex: number) =>
    request<DocumentPagePipeline>(`/api/pipeline/pages/${pageIndex}/rebuild`, { method: 'POST' }),
  resetPipelinePage: (pageIndex: number, force = false) =>
    request<DocumentPagePipeline>(`/api/pipeline/pages/${pageIndex}/reset`, {
      method: 'POST',
      body: JSON.stringify({ force }),
    }),

  async downloadHandwritingBackup(): Promise<void> {
    const response = await fetch('/api/handwriting/backup?download=true');
    if (!response.ok) await parseError(response);
    const disposition = response.headers.get('Content-Disposition') ?? '';
    const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
    const stamp = new Date().toISOString().slice(0, 10);
    const filename = match?.[1] ? decodeURIComponent(match[1]) : `inkflow-profiles-${stamp}.json`;
    downloadBlob(await response.blob(), filename);
  },
};
