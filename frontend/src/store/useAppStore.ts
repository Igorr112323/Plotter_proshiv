import { useEditorStore } from './useEditorStore';
import { create } from 'zustand';
import { api, ApiError } from '../lib/api';
import {
  DEFAULT_GRAVITY,
  type AppSettings,
  type AppTab,
  type BaselineGravityConfig,
  type DocumentAnalysis,
  type DocumentInfo,
  type DocumentRole,
  type DrawnStroke,
  type HealthResponse,
  type LayerId,
  type LayerState,
  type RectMm,
  type ResolvedTheme,
  type SystemInfo,
  type ThemeMode,
} from '../lib/types';
import { clamp } from '../lib/units';

export type BackendStatus = 'connecting' | 'online' | 'offline';
export type CanvasTool = 'select' | 'arrow' | 'pan' | 'exclude';
export type ToastTone = 'info' | 'success' | 'warning' | 'error';

export interface ToastItem {
  id: number;
  message: string;
  tone: ToastTone;
}

interface HistorySnapshot {
  strokes: DrawnStroke[];
  settings: AppSettings;
  exclusions: RectMm[];
}

const DEFAULT_SETTINGS: AppSettings = {
  theme: 'light',
  page: { width_mm: 210, height_mm: 297, name: 'A4' },
  clip_top_mm: 20,
  margin_left_mm: 5,
  margin_right_mm: 5,
  margin_bottom_mm: 8,
  ink_preset: 'ballpoint_blue',
  gravity: { ...DEFAULT_GRAVITY },
  snap_to_baseline: true,
  baseline_offset_mm: 0.15,
  baseline_jitter_mm: 0.12,
  auto_fit_line_height: true,
  show_left_sidebar: true,
  show_inspector: true,
};

export function normalizeSettings(raw: AppSettings): AppSettings {
  const g: BaselineGravityConfig = {
    ...DEFAULT_GRAVITY,
    ...(raw.gravity ?? {}),
  };
  // Migrate legacy flat keys when nested gravity was absent (v1 .inkflow / old settings.json)
  if (!raw.gravity) {
    if (typeof raw.snap_to_baseline === 'boolean') g.enabled = raw.snap_to_baseline;
    if (typeof raw.baseline_offset_mm === 'number') g.baseline_offset_mm = raw.baseline_offset_mm;
    if (typeof raw.baseline_jitter_mm === 'number') g.baseline_jitter_mm = raw.baseline_jitter_mm;
    if (typeof raw.auto_fit_line_height === 'boolean') g.auto_fit_height = raw.auto_fit_line_height;
  }
  return {
    ...DEFAULT_SETTINGS,
    ...raw,
    gravity: g,
    snap_to_baseline: g.enabled,
    baseline_offset_mm: g.baseline_offset_mm,
    baseline_jitter_mm: g.baseline_jitter_mm,
    auto_fit_line_height: g.auto_fit_height,
  };
}

const DEFAULT_LAYERS: Record<LayerId, LayerState> = {
  blank: { visible: true, opacity: 1 },
  original: { visible: false, opacity: 0.85 },
  inkMask: { visible: false, opacity: 0.9 },
  guides: { visible: true, opacity: 0.85 },
  blocks: { visible: true, opacity: 1 },
  safeZone: { visible: true, opacity: 1 },
  handwriting: { visible: true, opacity: 1 },
  trajectory: { visible: false, opacity: 0.75 },
};

function resolveTheme(mode: ThemeMode): ResolvedTheme {
  if (mode === 'light' || mode === 'dark') return mode;
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

function applyThemeToDom(mode: ThemeMode): ResolvedTheme {
  const resolved = resolveTheme(mode);
  document.documentElement.classList.toggle('dark', resolved === 'dark');
  document.documentElement.style.colorScheme = resolved;
  const meta = document.querySelector('meta[name="theme-color"]');
  meta?.setAttribute('content', resolved === 'dark' ? '#161618' : '#F5F5F7');
  try {
    localStorage.setItem('inkflow-theme', mode);
  } catch {
    // storage may be unavailable in private webview contexts
  }
  return resolved;
}

let toastCounter = 0;
let strokeCounter = 0;
let settingsSyncTimer: ReturnType<typeof setTimeout> | null = null;
let lastSyncedGravityJson: string | null = null;

function scheduleSettingsSync(
  settings: AppSettings,
  immediate = false,
  gravityChangedHint = false,
): void {
  if (settingsSyncTimer) clearTimeout(settingsSyncTimer);
  const run = () => {
    settingsSyncTimer = null;
    const gravityJson = JSON.stringify(settings.gravity);
    const gravityChanged =
      gravityChangedHint ||
      (lastSyncedGravityJson !== null && lastSyncedGravityJson !== gravityJson);
    void Promise.resolve(api.updateSettings(settings))
      .then(() => {
        lastSyncedGravityJson = gravityJson;
        if (gravityChanged) {
          // Backend rebuilt existing pipeline pages synchronously inside PATCH /api/settings
          void import('./usePipelineStore').then((m) =>
            m.usePipelineStore.getState().scheduleReload(30),
          );
        }
      })
      .catch(() => {
        useAppStore.getState().pushToast('Не удалось сохранить настройки на диск', 'warning');
      });
  };
  if (immediate) run();
  else settingsSyncTimer = setTimeout(run, 280);
}

interface AppState {
  penUnlocked: boolean;
  activeTab: AppTab;
  projectName: string;
  leftSidebarOpen: boolean;
  inspectorOpen: boolean;
  settingsOpen: boolean;
  exportMenuOpen: boolean;
  overlayOpen: boolean;
  toasts: ToastItem[];

  backendStatus: BackendStatus;
  health: HealthResponse | null;
  systemInfo: SystemInfo | null;
  lastPingMs: number | null;
  pingInFlight: boolean;

  settings: AppSettings;
  resolvedTheme: ResolvedTheme;

  blank: DocumentInfo | null;
  filled: DocumentInfo | null;
  uploadingRole: DocumentRole | 'demo' | 'project' | null;
  activePage: number;

  analysis: DocumentAnalysis | null;
  analyzing: boolean;
  selectedBlockId: string | null;
  exclusions: RectMm[];
  showVectorCallouts: boolean;

  zoom: number;
  fitRequestId: number;
  holdingOriginal: boolean;
  wipeEnabled: boolean;
  wipePercent: number;
  cursorMm: { x: number; y: number } | null;
  activeTool: CanvasTool;
  arrowLiveliness: number;

  layers: Record<LayerId, LayerState>;
  strokes: DrawnStroke[];
  past: HistorySnapshot[];
  future: HistorySnapshot[];
  exporting: boolean;

  setActiveTab: (tab: AppTab) => void;
  setProjectName: (name: string) => void;
  toggleLeftSidebar: () => void;
  toggleInspector: () => void;
  setSettingsOpen: (open: boolean) => void;
  setExportMenuOpen: (open: boolean) => void;
  setOverlayOpen: (open: boolean) => void;
  pushToast: (message: string, tone?: ToastTone) => void;
  dismissToast: (id: number) => void;

  bootstrap: () => Promise<void>;
  pingBackend: () => Promise<number | null>;
  setTheme: (mode: ThemeMode) => void;
  refreshSystemInfo: () => Promise<void>;

  pushHistory: () => void;
  beginTransient: () => void;
  endTransient: () => void;
  patchSettings: (
    patch: Partial<Omit<AppSettings, 'gravity'>> & { gravity?: Partial<BaselineGravityConfig> },
    options?: { history?: boolean; persist?: boolean },
  ) => void;
  patchGravity: (patch: Partial<BaselineGravityConfig>, options?: { history?: boolean }) => void;
  resetSettings: () => Promise<void>;
  undo: () => void;
  redo: () => void;

  uploadPdf: (role: DocumentRole, file: File) => Promise<boolean>;
  loadDemo: () => Promise<boolean>;
  loadDemoAndAnalyze: () => Promise<boolean>;
  runAnalysis: (opts?: { silent?: boolean; openEditor?: boolean }) => Promise<boolean>;
  selectBlock: (blockId: string | null) => void;
  addExclusion: (rect: RectMm) => Promise<void>;
  excludeBlock: (blockId: string) => Promise<void>;
  clearExclusions: () => Promise<void>;
  setShowVectorCallouts: (show: boolean) => void;
  removeDocument: (role: DocumentRole) => Promise<void>;
  openProjectFile: (file: File) => Promise<boolean>;
  saveProjectFile: () => Promise<void>;
  exportSvg: (includeSafeZone: boolean) => Promise<void>;

  setActivePage: (page: number) => void;
  setZoom: (zoom: number) => void;
  requestFit: () => void;
  setHoldingOriginal: (holding: boolean) => void;
  setWipeEnabled: (enabled: boolean) => void;
  setWipePercent: (percent: number) => void;
  setCursorMm: (pos: { x: number; y: number } | null) => void;
  setActiveTool: (tool: CanvasTool) => void;
  setArrowLiveliness: (value: number) => void;
  toggleLayer: (id: LayerId) => void;
  setLayerOpacity: (id: LayerId, opacity: number) => void;
  addStroke: (pageIndex: number, points: Array<[number, number]>) => void;
  clearStrokes: () => void;
}

function snapshotOf(state: Pick<AppState, 'strokes' | 'settings' | 'exclusions'>): HistorySnapshot {
  return {
    strokes: state.strokes.map((s) => ({ ...s, points: s.points.map((p) => [...p] as [number, number]) })),
    settings: structuredClone(state.settings),
    exclusions: state.exclusions.map((r) => ({ ...r })),
  };
}

function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof TypeError) return 'Нет связи с локальным ядром InkFlow';
  return err instanceof Error ? err.message : 'Неизвестная ошибка';
}

export const useAppStore = create<AppState>((set, get) => ({
  penUnlocked: false,
  activeTab: 'import',
  projectName: 'Без названия',
  leftSidebarOpen: true,
  inspectorOpen: true,
  settingsOpen: false,
  exportMenuOpen: false,
  overlayOpen: false,
  toasts: [],

  backendStatus: 'connecting',
  health: null,
  systemInfo: null,
  lastPingMs: null,
  pingInFlight: false,

  settings: DEFAULT_SETTINGS,
  resolvedTheme: applyThemeToDom(
    (() => {
      try {
        const saved = localStorage.getItem('inkflow-theme');
        return saved === 'dark' || saved === 'system' ? saved : 'light';
      } catch {
        return 'light';
      }
    })(),
  ),

  blank: null,
  filled: null,
  uploadingRole: null,
  activePage: 0,

  analysis: null,
  analyzing: false,
  selectedBlockId: null,
  exclusions: [],
  showVectorCallouts: true,

  zoom: 0.82,
  fitRequestId: 0,
  holdingOriginal: false,
  wipeEnabled: false,
  wipePercent: 50,
  cursorMm: null,
  activeTool: 'select',
  arrowLiveliness: 0.35,

  layers: DEFAULT_LAYERS,
  strokes: [],
  past: [],
  future: [],
  exporting: false,

  setActiveTab: (tab) => set({ activeTab: tab, exportMenuOpen: false }),
  setProjectName: (name) => set({ projectName: name }),
  toggleLeftSidebar: () => set((s) => ({ leftSidebarOpen: !s.leftSidebarOpen })),
  toggleInspector: () => set((s) => ({ inspectorOpen: !s.inspectorOpen })),
  setSettingsOpen: (open) => {
    set({ settingsOpen: open, exportMenuOpen: false });
    if (open) void get().refreshSystemInfo();
  },
  setExportMenuOpen: (open) => set({ exportMenuOpen: open }),
  setOverlayOpen: (open) => set({ overlayOpen: open }),

  pushToast: (message, tone = 'info') => {
    const id = ++toastCounter;
    set((s) => ({ toasts: [...s.toasts.slice(-3), { id, message, tone }] }));
    setTimeout(() => get().dismissToast(id), 4200);
  },
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),

  bootstrap: async () => {
    set({ backendStatus: 'connecting' });
    try {
      const health = await api.health();
      set({ health, backendStatus: 'online' });
      const [settings, docs] = await Promise.all([
        api.getSettings().catch(() => null),
        api.getCurrentDocuments().catch(() => null),
      ]);
      if (settings) {
        const prefersLocalTheme = (() => {
          try {
            return localStorage.getItem('inkflow-theme') as ThemeMode | null;
          } catch {
            return null;
          }
        })();
        const normalized = normalizeSettings(settings);
        lastSyncedGravityJson = JSON.stringify(normalized.gravity);
        const effective = prefersLocalTheme
          ? { ...normalized, theme: prefersLocalTheme }
          : normalized;
        set({
          settings: effective,
          resolvedTheme: applyThemeToDom(effective.theme),
          leftSidebarOpen: effective.show_left_sidebar,
          inspectorOpen: effective.show_inspector,
        });
      }
      if (docs) set({ blank: docs.blank, filled: docs.filled });
    } catch {
      set({ backendStatus: 'offline' });
    }
  },

  pingBackend: async () => {
    if (get().pingInFlight) return null;
    set({ pingInFlight: true });
    const start = performance.now();
    try {
      const health = await api.health();
      const ms = Math.max(1, Math.round(performance.now() - start));
      set({ health, backendStatus: 'online', lastPingMs: ms, pingInFlight: false });
      return ms;
    } catch {
      set({ backendStatus: 'offline', lastPingMs: null, pingInFlight: false });
      return null;
    }
  },

  setTheme: (mode) => {
    get().patchSettings({ theme: mode });
  },

  refreshSystemInfo: async () => {
    try {
      const systemInfo = await api.systemInfo();
      set({ systemInfo });
    } catch {
      // keep previous info if backend is offline
    }
  },

  pushHistory: () =>
    set((s) => ({
      past: [...s.past.slice(-79), snapshotOf(s)],
      future: [],
    })),

  beginTransient: () => get().pushHistory(),
  endTransient: () => scheduleSettingsSync(get().settings, true),

  patchSettings: (patch, options) => {
    if (options?.history !== false) get().pushHistory();
    set((s) => {
      const legacyGravity: Partial<BaselineGravityConfig> = {};
      if (patch.snap_to_baseline !== undefined) legacyGravity.enabled = patch.snap_to_baseline;
      if (patch.baseline_offset_mm !== undefined)
        legacyGravity.baseline_offset_mm = patch.baseline_offset_mm;
      if (patch.baseline_jitter_mm !== undefined)
        legacyGravity.baseline_jitter_mm = patch.baseline_jitter_mm;
      if (patch.auto_fit_line_height !== undefined)
        legacyGravity.auto_fit_height = patch.auto_fit_line_height;
      const gravityChanged = Boolean(patch.gravity) || Object.keys(legacyGravity).length > 0;
      const mergedGravity: BaselineGravityConfig = {
        ...s.settings.gravity,
        ...legacyGravity,
        ...(patch.gravity ?? {}),
      };
      const next: AppSettings = normalizeSettings({
        ...s.settings,
        ...patch,
        gravity: mergedGravity,
        page: patch.page ? { ...patch.page } : s.settings.page,
      });
      const resolvedTheme = patch.theme ? applyThemeToDom(patch.theme) : s.resolvedTheme;
      if (options?.persist !== false) {
        scheduleSettingsSync(next, false, gravityChanged);
      } else if (gravityChanged) {
        void import('./usePipelineStore').then((m) =>
          m.usePipelineStore.getState().scheduleReload(500),
        );
      }
      return { settings: next, resolvedTheme };
    });
  },

  patchGravity: (gravity, options) => {
    get().patchSettings({ gravity }, { history: options?.history ?? false });
  },

  resetSettings: async () => {
    get().pushHistory();
    try {
      const fresh = await api.resetSettings();
      const norm = normalizeSettings(fresh);
      set({ settings: norm, resolvedTheme: applyThemeToDom(norm.theme) });
      get().pushToast('Настройки сброшены к значениям по умолчанию', 'success');
      void import('./usePipelineStore').then((m) => m.usePipelineStore.getState().scheduleReload(60));
    } catch (err) {
      get().pushToast(errorMessage(err), 'error');
    }
  },

  undo: () => {
    const { past, future } = get();
    if (past.length === 0) return;
    const previous = past[past.length - 1];
    const current = snapshotOf(get());
    const exclusionsChanged = JSON.stringify(previous.exclusions) !== JSON.stringify(current.exclusions);
    set({
      strokes: previous.strokes,
      settings: previous.settings,
      exclusions: previous.exclusions,
      past: past.slice(0, -1),
      future: [current, ...future].slice(0, 80),
      resolvedTheme: applyThemeToDom(previous.settings.theme),
    });
    scheduleSettingsSync(previous.settings, true);
    if (exclusionsChanged && get().analysis) void get().runAnalysis({ silent: true, openEditor: false });
  },

  redo: () => {
    const { past, future } = get();
    if (future.length === 0) return;
    const next = future[0];
    const current = snapshotOf(get());
    const exclusionsChanged = JSON.stringify(next.exclusions) !== JSON.stringify(current.exclusions);
    set({
      strokes: next.strokes,
      settings: next.settings,
      exclusions: next.exclusions,
      past: [...past, current].slice(-80),
      future: future.slice(1),
      resolvedTheme: applyThemeToDom(next.settings.theme),
    });
    scheduleSettingsSync(next.settings, true);
    if (exclusionsChanged && get().analysis) void get().runAnalysis({ silent: true, openEditor: false });
  },

  uploadPdf: async (role, file) => {
    set({ uploadingRole: role });
    try {
      const info = await api.uploadDocument(role, file);
      set({
        [role]: info,
        activePage: 0,
        backendStatus: 'online',
        analysis: null,
        selectedBlockId: null,
        exclusions: [],
      });
      const page0 = info.pages[0];
      const scanNote = page0?.is_raster_scan
        ? 'растр без текстового слоя'
        : `${page0?.underscore_spans ?? 0} линий «___», ${page0?.drawing_count ?? 0} векторных групп`;
      get().pushToast(
        `${role === 'blank' ? 'Шаблон' : 'Заполненный PDF'} загружен: ${info.page_count} стр. · ${scanNote}`,
        'success',
      );
      return true;
    } catch (err) {
      get().pushToast(errorMessage(err), 'error');
      return false;
    } finally {
      set({ uploadingRole: null });
    }
  },

  loadDemo: async () => {
    set({ uploadingRole: 'demo' });
    try {
      const docs = await api.loadDemoDocuments();
      set({
        blank: docs.blank,
        filled: docs.filled,
        activePage: 0,
        backendStatus: 'online',
        analysis: null,
        selectedBlockId: null,
        exclusions: [],
      });
      get().pushToast('Загружен реальный пример «Косилка КРН-2.1»: бланк + скан 324 DPI', 'success');
      return true;
    } catch (err) {
      get().pushToast(errorMessage(err), 'error');
      return false;
    } finally {
      set({ uploadingRole: null });
    }
  },

  loadDemoAndAnalyze: async () => {
    const loaded = await get().loadDemo();
    if (!loaded) return false;
    return get().runAnalysis();
  },

  runAnalysis: async (opts) => {
    const { blank, filled, analyzing } = get();
    if (!blank && !filled) {
      get().pushToast('Сначала загрузите пустой шаблон или заполненный PDF', 'warning');
      return false;
    }
    if (analyzing) return false;
    set({ analyzing: true });
    try {
      const result = await api.runAnalysis({ exclusions: get().exclusions });
      set((s) => ({
        analysis: result,
        analyzing: false,
        selectedBlockId: null,
        backendStatus: 'online',
        activeTab: opts?.openEditor === false ? s.activeTab : 'editor',
        activeTool: 'select',
      }));
      if (!opts?.silent) {
        const sum = result.summary;
        const seconds = (result.elapsed_ms / 1000).toFixed(1);
        get().pushToast(
          `Анализ за ${seconds} с: ${sum.writing_lines} строк, таблиц ${sum.tables}, блоков ${sum.total_blocks}`,
          'success',
        );
      }
      return true;
    } catch (err) {
      set({ analyzing: false });
      get().pushToast(errorMessage(err), 'error');
      return false;
    }
  },

  selectBlock: (blockId) => set({ selectedBlockId: blockId }),

  addExclusion: async (rect) => {
    const norm: RectMm = {
      x0: Math.min(rect.x0, rect.x1),
      y0: Math.min(rect.y0, rect.y1),
      x1: Math.max(rect.x0, rect.x1),
      y1: Math.max(rect.y0, rect.y1),
    };
    if (norm.x1 - norm.x0 < 1.0 || norm.y1 - norm.y0 < 1.0) return;
    get().pushHistory();
    set((s) => ({ exclusions: [...s.exclusions, norm], activeTool: 'select', selectedBlockId: null }));
    const ok = await get().runAnalysis({ silent: true, openEditor: false });
    if (ok) get().pushToast('Область исключена из рукописи (Ctrl+Z — отменить)', 'success');
  },

  excludeBlock: async (blockId) => {
    const { analysis, activePage } = get();
    const block = analysis?.pages[activePage]?.blocks.find((b) => b.id === blockId);
    if (!block) return;
    const [x0, y0, x1, y1] = block.bbox_mm;
    await get().addExclusion({ x0: x0 - 0.5, y0: y0 - 0.5, x1: x1 + 0.5, y1: y1 + 0.5 });
  },

  clearExclusions: async () => {
    if (get().exclusions.length === 0) return;
    get().pushHistory();
    set({ exclusions: [] });
    await get().runAnalysis({ silent: true, openEditor: false });
    get().pushToast('Исключения сброшены', 'info');
  },

  setShowVectorCallouts: (show) => set({ showVectorCallouts: show }),

  removeDocument: async (role) => {
    const doc = get()[role];
    if (!doc) return;
    try {
      const docs = await api.deleteDocument(doc.document_id);
      set({
        blank: docs.blank,
        filled: docs.filled,
        activePage: 0,
        analysis: null,
        selectedBlockId: null,
        exclusions: [],
      });
    } catch (err) {
      get().pushToast(errorMessage(err), 'error');
    }
  },

  openProjectFile: async (file) => {
    set({ uploadingRole: 'project' });
    try {
      const result = await api.openProject(file);
      useEditorStore.getState().loadDocument(result.editor ?? null);
      set({
        blank: result.documents.blank,
        filled: result.documents.filled,
        settings: normalizeSettings(result.manifest.settings),
        resolvedTheme: applyThemeToDom(result.manifest.settings.theme),
        projectName: result.manifest.name,
        activePage: 0,
        activeTab: 'editor',
        analysis: null,
        selectedBlockId: null,
        exclusions: [],
      });
      get().pushToast(`Проект «${result.manifest.name}» открыт`, 'success');
      void import('./usePipelineStore').then((m) => m.usePipelineStore.getState().afterProjectOpen());
      void import('./useHandwritingStore').then((m) => m.useHandwritingStore.getState().refreshState(false));
      return true;
    } catch (err) {
      get().pushToast(errorMessage(err), 'error');
      return false;
    } finally {
      set({ uploadingRole: null });
    }
  },

  saveProjectFile: async () => {
    set({ exporting: true });
    try {
      await api.downloadProject(get().projectName, useEditorStore.getState().history.present);
      get().pushToast('Проект .inkflow сохранён', 'success');
    } catch (err) {
      get().pushToast(errorMessage(err), 'error');
    } finally {
      set({ exporting: false, exportMenuOpen: false });
    }
  },

  exportSvg: async (includeSafeZone) => {
    set({ exporting: true });
    try {
      await api.exportPageSvg(get().activePage, includeSafeZone);
      get().pushToast('SVG в реальных миллиметрах экспортирован', 'success');
    } catch (err) {
      get().pushToast(errorMessage(err), 'error');
    } finally {
      set({ exporting: false, exportMenuOpen: false });
    }
  },

  setActivePage: (page) => set({ activePage: Math.max(0, page) }),
  setZoom: (zoom) => set({ zoom: clamp(zoom, 0.25, 4) }),
  requestFit: () => set((s) => ({ fitRequestId: s.fitRequestId + 1 })),
  setHoldingOriginal: (holding) => set({ holdingOriginal: holding }),
  setWipeEnabled: (enabled) => set({ wipeEnabled: enabled, holdingOriginal: false }),
  setWipePercent: (percent) => set({ wipePercent: clamp(percent, 0, 100) }),
  setCursorMm: (pos) => set({ cursorMm: pos }),
  setActiveTool: (tool) => set({ activeTool: tool }),
  setArrowLiveliness: (value) => set({ arrowLiveliness: clamp(value, 0, 1) }),
  toggleLayer: (id) =>
    set((s) => ({
      layers: { ...s.layers, [id]: { ...s.layers[id], visible: !s.layers[id].visible } },
    })),
  setLayerOpacity: (id, opacity) =>
    set((s) => ({
      layers: { ...s.layers, [id]: { ...s.layers[id], opacity: clamp(opacity, 0, 1) } },
    })),

  addStroke: (pageIndex, points) => {
    if (points.length < 2) return;
    get().pushHistory();
    const stroke: DrawnStroke = {
      id: `stroke-${++strokeCounter}`,
      pageIndex,
      kind: 'callout',
      points,
    };
    set((s) => ({ strokes: [...s.strokes, stroke] }));
  },

  clearStrokes: () => {
    if (get().strokes.length === 0) return;
    get().pushHistory();
    set({ strokes: [] });
  },
}));

if (typeof window !== 'undefined' && window.matchMedia) {
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
    const { settings } = useAppStore.getState();
    if (settings.theme === 'system') {
      useAppStore.setState({ resolvedTheme: applyThemeToDom('system') });
    }
  });
}
