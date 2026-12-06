import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../lib/api';
import { blockNeedsReview, usePipelineStore } from './usePipelineStore';
import { useAppStore } from './useAppStore';
import { useHandwritingStore } from './useHandwritingStore';
import { krnAnalysisFixture } from '../test/fixtures/krnAnalysis';
import { makeHwState } from '../test/fixtures/handwritingFixtures';
import {
  makeOcrPresets,
  makeOcrRun,
  makeOcrSettings,
  makePipelineBlock,
  makePipelinePage,
} from '../test/fixtures/pipelineFixtures';
import type { BlockPatchRequest } from '../lib/types';

const { apiMock } = vi.hoisted(() => ({
  apiMock: {
    updateSettings: vi.fn().mockResolvedValue({}),
    buildPipeline: vi.fn(),
    getPipelinePage: vi.fn(),
    patchPipelineBlock: vi.fn(),
    rebuildPipelinePage: vi.fn(),
    resetPipelinePage: vi.fn(),
    getOcrSettings: vi.fn(),
    updateOcrSettings: vi.fn(),
    getOcrPresets: vi.fn(),
    testOcrConnection: vi.fn(),
    runOcr: vi.fn(),
    cancelOcr: vi.fn(),
    clearOcrCache: vi.fn(),
  },
}));

vi.mock('../lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../lib/api')>();
  return { ...actual, api: { ...actual.api, ...apiMock } };
});

describe('blockNeedsReview', () => {
  it('flags un-OCR-ed non-empty synthesize blocks and low-confidence OCR, but not user edits or empty slots', () => {
    expect(
      blockNeedsReview(makePipelineBlock({ text: '', ocr_confidence: null, ink_area_mm2: 50 })),
    ).toBe(true);
    expect(blockNeedsReview(makePipelineBlock({ ocr_confidence: 0.55 }))).toBe(true);
    expect(
      blockNeedsReview(makePipelineBlock({ text: '', ocr_confidence: null, is_user_edited: true })),
    ).toBe(false);
    expect(
      blockNeedsReview(makePipelineBlock({ text: '', ocr_confidence: null, ink_area_mm2: 0 })),
    ).toBe(false);
    expect(
      blockNeedsReview(
        makePipelineBlock({ kind: 'callout_drawing', text: '', ocr_confidence: null }),
      ),
    ).toBe(false);
    expect(blockNeedsReview(makePipelineBlock({ ocr_confidence: 0.95 }))).toBe(false);
  });
});

describe('usePipelineStore (Stage 4)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAppStore.setState({
      analysis: krnAnalysisFixture,
      activePage: 0,
      toasts: [],
      past: [],
      future: [],
    });
    useHandwritingStore.setState({
      state: makeHwState({ demo_enabled: false, use_pipeline: false }),
    });
    usePipelineStore.setState({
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
    });
    apiMock.getOcrSettings.mockResolvedValue(makeOcrSettings());
    apiMock.getOcrPresets.mockResolvedValue(makeOcrPresets());
  });

  it('auto-runs manual_edit KRN preset once per analysis_id:page on untouched pages and enables pipeline mode', async () => {
    const untouched = makePipelinePage({
      blocks: [
        makePipelineBlock({ text: '', ocr_text: '', ocr_provider: null, ocr_confidence: null }),
      ],
    });
    const afterOcr = makePipelinePage();
    apiMock.buildPipeline.mockResolvedValue(untouched);
    apiMock.runOcr.mockResolvedValue(makeOcrRun());
    apiMock.getPipelinePage.mockResolvedValue(afterOcr);

    await usePipelineStore.getState().ensurePage(0, { autoOcr: true });
    expect(usePipelineStore.getState().page?.blocks[0].text).toBe('Назначение.');
    expect(useHandwritingStore.getState().state?.use_pipeline).toBe(true);

    apiMock.buildPipeline.mockResolvedValue(afterOcr);
    await usePipelineStore.getState().ensurePage(0, { autoOcr: true });

    expect(apiMock.runOcr).toHaveBeenCalledTimes(1);
    expect(apiMock.runOcr).toHaveBeenCalledWith({
      scope: 'page',
      page_index: 0,
      provider: 'manual_edit',
      rebuild: true,
    });
  });

  it('skips auto-OCR when page already has OCR results or user edits', async () => {
    apiMock.buildPipeline.mockResolvedValue(makePipelinePage());
    await usePipelineStore.getState().ensurePage(0, { autoOcr: true });
    expect(apiMock.runOcr).not.toHaveBeenCalled();
  });

  it('saves edited block text and surfaces 409 conflict when applying OCR over user edits', async () => {
    const page = makePipelinePage();
    usePipelineStore.setState({ page });
    const edited = makePipelinePage({
      revision: 2,
      blocks: page.blocks.map((b) =>
        b.id === 'p0-lined-0' ? { ...b, text: 'Назначение и устройство.', is_user_edited: true } : b,
      ),
    });
    apiMock.patchPipelineBlock.mockImplementation(
      async (_idx: number, _id: string, patch: BlockPatchRequest) => {
        if (patch.apply_ocr && !patch.force_overwrite) {
          throw new ApiError('Блок отредактирован вручную', 409);
        }
        return edited;
      },
    );

    const ok = await usePipelineStore
      .getState()
      .patchBlock('p0-lined-0', { text: 'Назначение и устройство.', mark_user_edited: true });
    expect(ok).toEqual({ ok: true, conflict: false });
    expect(usePipelineStore.getState().page?.revision).toBe(2);
    expect(usePipelineStore.getState().savingBlockId).toBeNull();

    const conflict = await usePipelineStore.getState().patchBlock('p0-lined-0', { apply_ocr: true });
    expect(conflict).toEqual({ ok: false, conflict: true });

    const forced = await usePipelineStore
      .getState()
      .patchBlock('p0-lined-0', { apply_ocr: true, force_overwrite: true });
    expect(forced.ok).toBe(true);
    expect(useAppStore.getState().toasts).toHaveLength(0);
  });

  it('requires force=true to reset a page with user edits (409)', async () => {
    usePipelineStore.setState({ page: makePipelinePage() });
    apiMock.resetPipelinePage.mockImplementation(async (_idx: number, force: boolean) => {
      if (!force) throw new ApiError('Есть ручные правки', 409);
      return makePipelinePage({ revision: 3 });
    });

    expect(await usePipelineStore.getState().resetPage()).toEqual({ ok: false, conflict: true });
    expect(await usePipelineStore.getState().resetPage(true)).toEqual({
      ok: true,
      conflict: false,
    });
    expect(apiMock.resetPipelinePage).toHaveBeenLastCalledWith(0, true);
    expect(usePipelineStore.getState().page?.revision).toBe(3);
  });

  it('setAllModes vectorize keeps callouts vectorized and rebuilds once at the end', async () => {
    const page = makePipelinePage();
    usePipelineStore.setState({ page });
    apiMock.patchPipelineBlock.mockResolvedValue(page);
    apiMock.rebuildPipelinePage.mockResolvedValue(makePipelinePage({ revision: 9 }));

    await usePipelineStore.getState().setAllModes('vectorize');

    for (const call of apiMock.patchPipelineBlock.mock.calls) {
      expect(call[2]).toEqual({ source_mode: 'vectorize', rebuild: false });
    }
    expect(apiMock.rebuildPipelinePage).toHaveBeenCalledTimes(1);
    expect(usePipelineStore.getState().page?.revision).toBe(9);
  });

  it('reloads page after gravity settings have been persisted to backend', async () => {
    vi.useFakeTimers();
    try {
      usePipelineStore.setState({ page: makePipelinePage() });
      const delayed = makePipelinePage({ revision: 5 });
      const resolvers: Array<() => void> = [];
      apiMock.updateSettings.mockImplementation(
        () =>
          new Promise<void>((res) => {
            resolvers.push(res);
          }),
      );
      apiMock.getPipelinePage.mockResolvedValue(delayed);

      useAppStore.getState().patchGravity({ baseline_offset_mm: 0.4 });
      // First bootstrap sync (if any) + gravity change: advance debounce timer
      await vi.advanceTimersByTimeAsync(350);
      expect(apiMock.getPipelinePage).not.toHaveBeenCalled();
      resolvers.forEach((fn) => fn());
      await vi.advanceTimersByTimeAsync(100);

      expect(apiMock.getPipelinePage).toHaveBeenCalledWith(0, false);
      expect(usePipelineStore.getState().page?.revision).toBe(5);
      expect(useAppStore.getState().settings.gravity.baseline_offset_mm).toBe(0.4);
    } finally {
      vi.useRealTimers();
    }
  });
});
