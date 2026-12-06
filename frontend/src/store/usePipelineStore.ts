import { create } from 'zustand';
import { api, ApiError } from '../lib/api';
import type {
  BlockPatchRequest,
  DocumentPagePipeline,
  OcrPresetsResponse,
  OcrRunRequest,
  OcrRunResponse,
  OcrSettingsPublic,
  OcrSettingsUpdate,
  OcrTestRequest,
  OcrTestResponse,
  SourceMode,
} from '../lib/types';
import { useAppStore } from './useAppStore';
import { useHandwritingStore } from './useHandwritingStore';

function errorText(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof TypeError) return 'Нет связи с локальным ядром InkFlow';
  return err instanceof Error ? err.message : 'Неизвестная ошибка';
}

export type ProofreadFilter = 'all' | 'needs_review' | 'edited' | 'warnings';

let reloadTimer: ReturnType<typeof setTimeout> | null = null;
let appUnsubscribe: (() => void) | null = null;
let requestSeq = 0;

interface PipelineStore {
  initialized: boolean;
  loading: boolean;
  rebuilding: boolean;
  runningOcr: boolean;
  savingBlockId: string | null;
  page: DocumentPagePipeline | null;
  ocrSettings: OcrSettingsPublic | null;
  ocrPresets: OcrPresetsResponse | null;
  lastOcrRun: OcrRunResponse | null;
  lastTest: OcrTestResponse | null;
  testing: boolean;
  autoRanKey: string | null;

  proofreadOpen: boolean;
  proofreadFilter: ProofreadFilter;

  init: () => void;
  ensurePage: (pageIndex: number, opts?: { autoOcr?: boolean; force?: boolean }) => Promise<void>;
  reloadPage: (pageIndex?: number) => Promise<void>;
  scheduleReload: (delay?: number) => void;
  afterProjectOpen: () => Promise<void>;

  refreshOcrMeta: () => Promise<void>;
  saveOcrSettings: (patch: OcrSettingsUpdate) => Promise<OcrSettingsPublic | null>;
  testConnection: (req: OcrTestRequest) => Promise<OcrTestResponse | null>;
  clearCache: () => Promise<void>;
  runOcr: (req?: OcrRunRequest) => Promise<OcrRunResponse | null>;
  cancelOcr: () => Promise<void>;

  patchBlock: (
    blockId: string,
    patch: BlockPatchRequest,
  ) => Promise<{ ok: boolean; conflict: boolean }>;
  setAllModes: (mode: SourceMode) => Promise<void>;
  rebuild: () => Promise<void>;
  resetPage: (force?: boolean) => Promise<{ ok: boolean; conflict: boolean }>;

  setProofreadOpen: (open: boolean) => void;
  setProofreadFilter: (filter: ProofreadFilter) => void;
}

export function blockNeedsReview(b: { kind: string; text: string; is_user_edited: boolean; ocr_confidence: number | null; source_mode: string; ink_area_mm2: number }): boolean {
  if (b.kind === 'callout_drawing' || b.source_mode === 'skip' || b.is_user_edited) return false;
  if (b.ink_area_mm2 > 0 && !b.text.trim() && b.source_mode === 'synthesize') return true;
  return b.ocr_confidence !== null && b.ocr_confidence < 0.8;
}

export const usePipelineStore = create<PipelineStore>((set, get) => {
  const markPipelineActive = (active: boolean) => {
    useHandwritingStore.setState((s) =>
      s.state ? { state: { ...s.state, use_pipeline: active, has_pipeline_page: active } } : s,
    );
  };

  const adoptPage = (page: DocumentPagePipeline) => {
    set({ page });
    markPipelineActive(true);
  };

  const ensureOcrMeta = async (): Promise<OcrSettingsPublic | null> => {
    if (get().ocrSettings) return get().ocrSettings;
    try {
      const [settings, presets] = await Promise.all([
        api.getOcrSettings(),
        get().ocrPresets ? Promise.resolve(get().ocrPresets) : api.getOcrPresets(),
      ]);
      set({ ocrSettings: settings, ocrPresets: presets });
      return settings;
    } catch {
      return null;
    }
  };

  return {
    initialized: false,
    loading: false,
    rebuilding: false,
    runningOcr: false,
    savingBlockId: null,
    page: null,
    ocrSettings: null,
    ocrPresets: null,
    lastOcrRun: null,
    lastTest: null,
    testing: false,
    autoRanKey: null,

    proofreadOpen: false,
    proofreadFilter: 'all',

    init: () => {
      if (get().initialized) return;
      set({ initialized: true });
      void ensureOcrMeta();
      if (!appUnsubscribe) {
        let prevAnalysisId = useAppStore.getState().analysis?.analysis_id ?? null;
        let prevPage = useAppStore.getState().activePage;
        appUnsubscribe = useAppStore.subscribe((app) => {
          const aid = app.analysis?.analysis_id ?? null;
          if (aid !== prevAnalysisId) {
            prevAnalysisId = aid;
            if (aid) {
              set({ autoRanKey: null });
              void get().ensurePage(app.activePage, { autoOcr: true });
            } else if (!app.blank && !app.filled) {
              set({ page: null });
            }
          }
          if (app.activePage !== prevPage) {
            prevPage = app.activePage;
            if (aid) void get().ensurePage(app.activePage, { autoOcr: true });
            else set({ page: null });
          }
        });
      }
      // Restore persisted session pipeline on startup (if an analysis or saved page exists)
      const app = useAppStore.getState();
      if (app.analysis) {
        void get().ensurePage(app.activePage, { autoOcr: true });
      } else {
        void api
          .getPipelinePage(app.activePage, false)
          .then((page) => {
            if (page?.blocks?.length) adoptPage(page);
          })
          .catch(() => undefined);
      }
    },

    ensurePage: async (pageIndex, opts) => {
      const app = useAppStore.getState();
      const analysis = app.analysis;
      if (!analysis && !opts?.force) return;
      if (useHandwritingStore.getState().state?.demo_enabled && !opts?.force) return;
      const seq = ++requestSeq;
      set({ loading: true });
      try {
        let page = await api.buildPipeline({
          page_index: pageIndex,
          run_ocr: false,
          force: opts?.force ?? false,
        });
        const autoOcr = opts?.autoOcr ?? false;
        const key = `${page.analysis_id}:${pageIndex}`;
        const untouched = page.blocks.every((b) => !b.ocr_provider && !b.is_user_edited);
        if (autoOcr && untouched && get().autoRanKey !== key) {
          set({ autoRanKey: key });
          const ocr = await ensureOcrMeta();
          if (ocr?.provider === 'manual_edit' && ocr.auto_run_preset_for_krn) {
            await api.runOcr({
              scope: 'page',
              page_index: pageIndex,
              provider: 'manual_edit',
              rebuild: true,
            });
            page = (await api.getPipelinePage(pageIndex, false)) ?? page;
          }
        }
        if (seq === requestSeq) {
          adoptPage(page);
          set({ loading: false });
        }
      } catch (err) {
        if (seq === requestSeq) set({ loading: false });
        if (opts?.force) useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    reloadPage: async (pageIndex) => {
      const idx = pageIndex ?? useAppStore.getState().activePage;
      try {
        const page = await api.getPipelinePage(idx, false);
        if (useAppStore.getState().activePage === idx && page?.blocks) adoptPage(page);
      } catch {
        // Pipeline not built yet for this page — canvas shows Stage 2 layers
      }
    },

    scheduleReload: (delay = 450) => {
      if (reloadTimer) clearTimeout(reloadTimer);
      reloadTimer = setTimeout(() => {
        reloadTimer = null;
        if (get().page) void get().reloadPage();
      }, delay);
    },

    afterProjectOpen: async () => {
      const app = useAppStore.getState();
      set({ autoRanKey: null });
      try {
        const restored = await api.getPipelinePage(app.activePage, false).catch(() => null);
        if (restored?.blocks?.length) adoptPage(restored);
        const current = await api.getCurrentAnalysis().catch(() => null);
        const docs = useAppStore.getState();
        const matches =
          current &&
          (!docs.blank || current.blank_document_id === docs.blank.document_id) &&
          (!docs.filled || current.filled_document_id === docs.filled.document_id);
        if (matches) {
          useAppStore.setState({ analysis: current });
        } else if (docs.blank || docs.filled) {
          // Rebuild Stage 2 artifacts (crops/aligned RGB); backend preserves restored edits by geo key
          await useAppStore.getState().runAnalysis({ silent: true, openEditor: false });
        }
        await get().reloadPage(app.activePage);
      } catch {
        // Restored strokes already on canvas even if re-analysis unavailable
      }
    },

    refreshOcrMeta: async () => {
      try {
        const [ocrSettings, ocrPresets] = await Promise.all([
          api.getOcrSettings(),
          api.getOcrPresets(),
        ]);
        set({ ocrSettings, ocrPresets });
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    saveOcrSettings: async (patch) => {
      try {
        const saved = await api.updateOcrSettings(patch);
        set((s) => ({
          ocrSettings: saved,
          ocrPresets: s.ocrPresets
            ? { ...s.ocrPresets, vault_backend: saved.vault_backend }
            : s.ocrPresets,
        }));
        return saved;
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
        return null;
      }
    },

    testConnection: async (req) => {
      set({ testing: true });
      try {
        const res = await api.testOcrConnection(req);
        set({ lastTest: res, testing: false });
        return res;
      } catch (err) {
        const fail: OcrTestResponse = {
          ok: false,
          message: errorText(err),
          latency_ms: 0,
          model: req.model ?? get().ocrSettings?.model ?? '',
        };
        set({ lastTest: fail, testing: false });
        return fail;
      }
    },

    clearCache: async () => {
      try {
        const res = await api.clearOcrCache();
        set((s) => ({
          ocrSettings: s.ocrSettings ? { ...s.ocrSettings, cached_entries: res.cached_entries } : null,
        }));
        useAppStore.getState().pushToast(`Кэш OCR очищен (${res.removed} записей)`, 'info');
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    runOcr: async (req) => {
      if (get().runningOcr) return null;
      const app = useAppStore.getState();
      await ensureOcrMeta();
      set({ runningOcr: true });
      try {
        const res = await api.runOcr({
          scope: 'page',
          page_index: app.activePage,
          rebuild: true,
          ...req,
        });
        set({ lastOcrRun: res });
        await get().reloadPage(
          res.pages.includes(app.activePage) ? app.activePage : (res.pages[0] ?? app.activePage),
        );
        await get().refreshOcrMeta();
        const parts = [`Распознано ${res.recognized} из ${res.requested}`];
        if (res.cache_hits > 0) parts.push(`из кэша: ${res.cache_hits}`);
        if (res.skipped_user_edited > 0) parts.push(`ручные правки сохранены: ${res.skipped_user_edited}`);
        if (res.pending_manual.length > 0) parts.push(`нужна вычитка: ${res.pending_manual.length}`);
        useAppStore.getState().pushToast(parts.join(' · '), res.pending_manual.length > 0 ? 'warning' : 'success');
        if (res.pending_manual.length > 0) {
          set({ proofreadOpen: true, proofreadFilter: 'needs_review' });
        }
        return res;
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
        return null;
      } finally {
        set({ runningOcr: false });
      }
    },

    cancelOcr: async () => {
      try {
        const res = await api.cancelOcr();
        useAppStore.getState().pushToast(res.message, 'info');
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    patchBlock: async (blockId, patch) => {
      const app = useAppStore.getState();
      const idx = get().page?.page_index ?? app.activePage;
      set({ savingBlockId: blockId });
      try {
        const page = await api.patchPipelineBlock(idx, blockId, patch);
        adoptPage(page);
        return { ok: true, conflict: false };
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          return { ok: false, conflict: true };
        }
        useAppStore.getState().pushToast(errorText(err), 'error');
        return { ok: false, conflict: false };
      } finally {
        set({ savingBlockId: null });
      }
    },

    setAllModes: async (mode) => {
      const page = get().page;
      if (!page) return;
      set({ rebuilding: true });
      try {
        for (const b of page.blocks) {
          const target: SourceMode =
            b.kind === 'callout_drawing' ? (mode === 'skip' ? 'skip' : 'vectorize') : mode;
          if (b.source_mode !== target) {
            await api.patchPipelineBlock(page.page_index, b.id, {
              source_mode: target,
              rebuild: false,
            });
          }
        }
        const rebuilt = await api.rebuildPipelinePage(page.page_index);
        adoptPage(rebuilt);
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      } finally {
        set({ rebuilding: false });
      }
    },

    rebuild: async () => {
      const page = get().page;
      if (!page) return;
      set({ rebuilding: true });
      try {
        const rebuilt = await api.rebuildPipelinePage(page.page_index);
        adoptPage(rebuilt);
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      } finally {
        set({ rebuilding: false });
      }
    },

    resetPage: async (force = false) => {
      const page = get().page;
      if (!page) return { ok: false, conflict: false };
      set({ rebuilding: true });
      try {
        const fresh = await api.resetPipelinePage(page.page_index, force);
        adoptPage(fresh);
        set({ autoRanKey: null });
        useAppStore.getState().pushToast('Страница сброшена к результатам анализа PDF', 'info');
        return { ok: true, conflict: false };
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) return { ok: false, conflict: true };
        useAppStore.getState().pushToast(errorText(err), 'error');
        return { ok: false, conflict: false };
      } finally {
        set({ rebuilding: false });
      }
    },

    setProofreadOpen: (proofreadOpen) => set({ proofreadOpen }),
    setProofreadFilter: (proofreadFilter) => set({ proofreadFilter }),
  };
});
