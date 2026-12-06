import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useHandwritingStore } from './useHandwritingStore';
import { useAppStore } from './useAppStore';
import {
  makeHwState,
  makeProfile,
  makeRenderResponse,
  makeSheetResponse,
} from '../test/fixtures/handwritingFixtures';
import { DEFAULT_GRAVITY, type ProfilePatchRequest } from '../lib/types';
import { krnAnalysisFixture } from '../test/fixtures/krnAnalysis';
import { makePipelinePage } from '../test/fixtures/pipelineFixtures';
import { usePipelineStore } from './usePipelineStore';

const { apiMock } = vi.hoisted(() => ({
  apiMock: {
    updateSettings: vi.fn().mockResolvedValue({}),
    getHandwritingState: vi.fn(),
    patchHandwritingState: vi.fn(),
    listHandwritingProfiles: vi.fn(),
    generateHandwritingProfile: vi.fn(),
    getHandwritingProfile: vi.fn(),
    patchHandwritingProfile: vi.fn(),
    forkHandwritingProfile: vi.fn(),
    commitHandwritingProfile: vi.fn(),
    deleteHandwritingProfile: vi.fn(),
    getHandwritingUsage: vi.fn().mockResolvedValue([]),
    renderHandwritingText: vi.fn(),
    previewDemoSheet: vi.fn(),
    buildPipeline: vi.fn(),
    getPipelinePage: vi.fn(),
    rebuildPipelinePage: vi.fn(),
    restoreHandwritingBackup: vi.fn(),
    downloadHandwritingBackup: vi.fn().mockResolvedValue(undefined),
  },
}));

vi.mock('../lib/api', () => ({
  ApiError: class ApiError extends Error {},
  api: apiMock,
}));

describe('useHandwritingStore (Stage 3)', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    const state = makeHwState();
    const draft = state.active_profile!;
    apiMock.getHandwritingState.mockResolvedValue(state);
    apiMock.patchHandwritingState.mockImplementation(async (patch) => ({ ...state, ...patch }));
    apiMock.listHandwritingProfiles.mockResolvedValue({
      profiles: [draft],
      total: 1,
      committed_count: 0,
    });
    apiMock.renderHandwritingText.mockImplementation(async (req) =>
      makeRenderResponse(req.profile?.id ?? req.profile_id ?? 'prof-1'),
    );
    apiMock.previewDemoSheet.mockImplementation(async (req) =>
      makeSheetResponse(req.profile_id ?? req.profile?.id ?? 'prof-1'),
    );
    apiMock.patchHandwritingProfile.mockImplementation(
      async (id: string, patch: ProfilePatchRequest) => {
        const base = useHandwritingStore.getState().profiles.find((p) => p.id === id) ?? draft;
        return {
          ...base,
          ...patch,
          id,
          style: { ...base.style, ...(patch.style ?? {}) },
          updated_at: '2026-12-05T11:00:00Z',
        };
      },
    );

    useAppStore.setState({
      projectName: 'КРН лабораторная 2',
      toasts: [],
      analysis: null,
      activePage: 0,
      settings: { ...useAppStore.getState().settings, gravity: { ...DEFAULT_GRAVITY } },
    });
    usePipelineStore.setState({ page: null, ocrSettings: null, autoRanKey: null });
    useHandwritingStore.setState({
      initialized: true,
      loading: false,
      generating: false,
      saving: false,
      state,
      profiles: [draft],
      totalProfiles: 1,
      committedCount: 0,
      filterStatus: 'all',
      search: '',
      selectedProfileId: draft.id,
      draft: structuredClone(draft),
      dirty: false,
      usage: [],
      lastUniqueness: null,
      livePreview: null,
      sheetPreview: null,
      seedSalt: 0,
      pendingArchetype: null,
    });
  });

  afterEach(() => {
    vi.clearAllTimers();
    vi.useRealTimers();
  });

  it('coalesces rapid slider drags into one SQLite patch and renders live preview with latest style', async () => {
    const hw = useHandwritingStore.getState();
    hw.patchStyle({ slant_deg: 18 });
    hw.patchStyle({ slant_deg: 19.5 });
    hw.patchStyle({ slant_deg: 21 });
    expect(useHandwritingStore.getState().draft?.style.slant_deg).toBe(21);
    expect(useHandwritingStore.getState().dirty).toBe(true);
    expect(apiMock.patchHandwritingProfile).not.toHaveBeenCalled();

    await vi.advanceTimersByTimeAsync(100);
    expect(apiMock.renderHandwritingText).toHaveBeenCalledTimes(1);
    const renderReq = apiMock.renderHandwritingText.mock.calls[0][0];
    expect(renderReq.profile.style.slant_deg).toBe(21);

    await vi.advanceTimersByTimeAsync(800);
    expect(apiMock.patchHandwritingProfile).toHaveBeenCalledTimes(1);
    expect(apiMock.patchHandwritingProfile.mock.calls[0][1].style.slant_deg).toBe(21);
    expect(useHandwritingStore.getState().dirty).toBe(false);
  });

  it('forks a committed profile into a new draft before applying visual edits', async () => {
    const committed = makeProfile({
      id: 'comm-1',
      status: 'committed',
      uniqueness_score: 96,
    });
    const forked = makeProfile({
      id: 'fork-1',
      name: 'Почерк №1 · Школьный · вариант',
      status: 'draft',
      has_collision_warning: true,
      nearest_profile_id: 'comm-1',
      nearest_profile_name: committed.name,
      nearest_distance: 0.05,
      uniqueness_score: 18,
    });
    apiMock.forkHandwritingProfile.mockResolvedValue(forked);
    useHandwritingStore.setState({
      state: makeHwState({ active_profile_id: committed.id, active_profile: committed }),
      draft: structuredClone(committed),
      selectedProfileId: committed.id,
      profiles: [committed],
      dirty: false,
    });

    useHandwritingStore.getState().patchStyle({ slant_deg: 23 });
    await useHandwritingStore.getState().saveDraft();

    expect(apiMock.forkHandwritingProfile).toHaveBeenCalledWith('comm-1');
    expect(apiMock.patchHandwritingProfile).toHaveBeenCalledTimes(1);
    expect(apiMock.patchHandwritingProfile.mock.calls[0][0]).toBe('fork-1');
    expect(useHandwritingStore.getState().draft?.id).toBe('fork-1');
    expect(useHandwritingStore.getState().draft?.status).toBe('draft');
    expect(useHandwritingStore.getState().draft?.style.slant_deg).toBe(23);
    expect(useHandwritingStore.getState().dirty).toBe(false);
  });

  it('forces chosen allograph weights while preserving repeat alternation signature', () => {
    useHandwritingStore.getState().setAllograph('т', 't_bar');
    const d = useHandwritingStore.getState().draft!;
    expect(d.allograph_signature['т']).toBe('t_bar');
    expect(d.allograph_weights['т']).toEqual({ t_cursive_m: 0, t_bar: 1, t_high: 0 });
    expect(useHandwritingStore.getState().dirty).toBe(true);
  });

  it('applyToSheet saves, commits with project name, enables demo and fills sheetPreview', async () => {
    const committed = makeProfile({ id: 'prof-1', status: 'committed', uniqueness_score: 100 });
    apiMock.commitHandwritingProfile.mockResolvedValue(committed);

    useHandwritingStore.getState().patchStyle({ x_height_mm: 2.2 });
    await useHandwritingStore.getState().applyToSheet();

    expect(apiMock.commitHandwritingProfile).toHaveBeenCalledWith('prof-1', {
      project_name: 'КРН лабораторная 2',
      pages_count: 1,
      action: 'apply',
    });
    expect(apiMock.patchHandwritingState).toHaveBeenCalledWith({
      demo_enabled: true,
      project_name: 'КРН лабораторная 2',
    });
    expect(apiMock.previewDemoSheet).toHaveBeenCalledWith(
      expect.objectContaining({ profile_id: 'prof-1', include_table: true }),
      true,
    );
    const s = useHandwritingStore.getState();
    expect(s.state?.demo_enabled).toBe(true);
    expect(s.draft?.status).toBe('committed');
    expect(s.sheetPreview?.strokes_mm).toHaveLength(3);
  });

  it('rerollSheet increments seed_salt without regenerating profile', async () => {
    useHandwritingStore.setState({
      state: makeHwState({ demo_enabled: true }),
    });
    await useHandwritingStore.getState().rerollSheet();
    await useHandwritingStore.getState().rerollSheet();
    expect(useHandwritingStore.getState().seedSalt).toBe(2);
    expect(apiMock.previewDemoSheet).toHaveBeenLastCalledWith(
      expect.objectContaining({ seed_salt: 2 }),
      true,
    );
    expect(apiMock.generateHandwritingProfile).not.toHaveBeenCalled();
  });
it('bridges legacy patchDemo float_above_line_mm into unified settings.gravity', async () => {
    await useHandwritingStore.getState().patchDemo({ float_above_line_mm: 0.35 });
    expect(useAppStore.getState().settings.gravity.baseline_offset_mm).toBe(0.35);
    expect(useHandwritingStore.getState().state?.float_above_line_mm).toBe(0.35);
  });

  it('applyToSheet with analysed document activates pipeline mode instead of demo sheet', async () => {
    const committed = makeProfile({ id: 'prof-1', status: 'committed', uniqueness_score: 100 });
    apiMock.commitHandwritingProfile.mockResolvedValue(committed);
    useAppStore.setState({ analysis: krnAnalysisFixture });
    useHandwritingStore.setState({
      state: makeHwState({ demo_enabled: true, use_pipeline: false }),
    });
    const built = makePipelinePage();
    apiMock.buildPipeline.mockResolvedValue(built);
    apiMock.getPipelinePage.mockResolvedValue(built);
    apiMock.rebuildPipelinePage.mockResolvedValue({ ...built, revision: 2 });

    await useHandwritingStore.getState().applyToSheet();

    expect(apiMock.patchHandwritingState).toHaveBeenCalledWith({
      demo_enabled: false,
      use_pipeline: true,
      project_name: 'КРН лабораторная 2',
    });
    expect(apiMock.previewDemoSheet).not.toHaveBeenCalled();
    expect(apiMock.buildPipeline).toHaveBeenCalledWith({
      page_index: 0,
      run_ocr: false,
      force: true,
    });
    expect(apiMock.rebuildPipelinePage).toHaveBeenCalledWith(0);
    expect(useHandwritingStore.getState().state?.use_pipeline).toBe(true);
    expect(useHandwritingStore.getState().state?.demo_enabled).toBe(false);
    expect(usePipelineStore.getState().page?.revision).toBe(2);
  });
it('selectProfile activates profile on backend and reloads pipeline page when use_pipeline is on', async () => {
    const other = makeProfile({ id: 'prof-2', name: 'Почерк №2' });
    useHandwritingStore.setState({
      profiles: [...useHandwritingStore.getState().profiles, other],
      state: makeHwState({ demo_enabled: false, use_pipeline: true }),
    });
    apiMock.patchHandwritingState.mockImplementation(async (patch) => ({
      ...makeHwState({ demo_enabled: false, use_pipeline: true }),
      ...patch,
      active_profile: other,
    }));
    const rebuilt = makePipelinePage({ revision: 4 });
    usePipelineStore.setState({ page: makePipelinePage() });
    apiMock.getPipelinePage.mockResolvedValue(rebuilt);

    await useHandwritingStore.getState().selectProfile('prof-2');

    expect(apiMock.patchHandwritingState).toHaveBeenCalledWith({ active_profile_id: 'prof-2' });
    expect(useHandwritingStore.getState().state?.active_profile_id).toBe('prof-2');
    expect(usePipelineStore.getState().page?.revision).toBe(4);
  });
});
