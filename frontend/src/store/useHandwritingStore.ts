import { create } from 'zustand';
import { api, ApiError } from '../lib/api';
import { INK_PRESETS, PEN_PRESETS, resolvePen, type ResolvedPen } from '../lib/ink';
import type {
  DemoSheetResponse,
  DemoStatePatch,
  HandwritingProfile,
  HandwritingStateResponse,
  PackSummary,
  PenPresetId,
  ProfileBackup,
  ProfilePatchRequest,
  ProfileStatus,
  ProfileUsageEntry,
  RenderTextResponse,
  StyleParams,
  UniquenessInfo,
} from '../lib/types';
import { useAppStore } from './useAppStore';
import { useWritingModeStore } from './useWritingModeStore';

export type ProfileFilter = 'all' | ProfileStatus;

export const DEFAULT_PREVIEW_TEXT =
  'Косилка предназначена для скашивания высокоурожайных\nи полеглых трав. ВОМ 540 об/мин, 111 2,1 кг — ам-ал-им-оя-шл';

function errorText(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof TypeError) return 'Нет связи с локальным ядром InkFlow';
  return err instanceof Error ? err.message : 'Неизвестная ошибка';
}

function upsertProfile(list: HandwritingProfile[], profile: HandwritingProfile): HandwritingProfile[] {
  const idx = list.findIndex((p) => p.id === profile.id);
  if (idx === -1) return [profile, ...list];
  const next = [...list];
  next[idx] = profile;
  return next;
}

const MIX_BY_DONOR_COUNT: Record<number, number[]> = {
  0: [],
  1: [0.28],
  2: [0.28, 0.22],
  3: [0.28, 0.22, 0.16],
};

export interface PackDraftPatch {
  base_pack_id?: string;
  donor_pack_ids?: string[];
  hybrid_mix?: number[];
  personal_letter_bias?: Record<string, number>;
  pen_preset?: PenPresetId;
  ink_color?: string;
  pen_width_mm?: number;
}

function visualSnapshot(p: HandwritingProfile): string {
  return JSON.stringify({
    name: p.name,
    style: p.style,
    allograph_signature: p.allograph_signature,
    allograph_weights: p.allograph_weights,
    base_pack_id: p.base_pack_id ?? '',
    donor_pack_ids: p.donor_pack_ids ?? [],
    hybrid_mix: p.hybrid_mix ?? [],
    personal_letter_bias: p.personal_letter_bias ?? {},
    pen_preset: p.pen_preset ?? 'ballpoint',
    ink_color: p.ink_color ?? '',
    pen_width_mm: p.pen_width_mm ?? 0.27,
  });
}

let persistTimer: ReturnType<typeof setTimeout> | null = null;
let previewTimer: ReturnType<typeof setTimeout> | null = null;
let sheetTimer: ReturnType<typeof setTimeout> | null = null;
let searchTimer: ReturnType<typeof setTimeout> | null = null;
let demoSyncTimer: ReturnType<typeof setTimeout> | null = null;
let renderSeq = 0;
let sheetSeq = 0;
let saveSeq = 0;
let appUnsubscribe: (() => void) | null = null;
let pipelineRebuildTimer: ReturnType<typeof setTimeout> | null = null;

/** Re-render real document blocks with the updated active profile when pipeline mode is on. */
function schedulePipelineRebuild(delay = 220): void {
  if (pipelineRebuildTimer) clearTimeout(pipelineRebuildTimer);
  pipelineRebuildTimer = setTimeout(() => {
    pipelineRebuildTimer = null;
    const st = useHandwritingStore.getState().state;
    if (!st?.use_pipeline || st.demo_enabled) return;
    void import('./usePipelineStore').then((m) => {
      if (m.usePipelineStore.getState().page) void m.usePipelineStore.getState().rebuild();
    });
  }, delay);
}

interface HandwritingStore {
  initialized: boolean;
  loading: boolean;
  generating: boolean;
  saving: boolean;
  previewLoading: boolean;
  sheetLoading: boolean;

  state: HandwritingStateResponse | null;
  profiles: HandwritingProfile[];
  totalProfiles: number;
  committedCount: number;
  filterStatus: ProfileFilter;
  search: string;

  selectedProfileId: string | null;
  draft: HandwritingProfile | null;
  dirty: boolean;
  usage: ProfileUsageEntry[];
  lastUniqueness: UniquenessInfo | null;

  previewText: string;
  livePreview: RenderTextResponse | null;
  previewError: string;
  sheetPreview: DemoSheetResponse | null;
  seedSalt: number;
  pendingArchetype: string | null;
  packs: PackSummary[];
  packsLoaded: boolean;
  importingPack: boolean;

  loadPacks: (force?: boolean) => Promise<void>;
  importPack: (
    file: File,
    opts?: { name_ru?: string; connected?: boolean; deslant?: boolean },
  ) => Promise<PackSummary | null>;
  deletePack: (packId: string) => Promise<boolean>;
  patchPackConfig: (patch: PackDraftPatch) => void;
  rerollLetterBias: () => Promise<void>;

  init: () => Promise<void>;
  refreshState: (ensureProfile?: boolean) => Promise<void>;
  loadProfiles: () => Promise<void>;
  setFilterStatus: (filter: ProfileFilter) => void;
  setSearch: (search: string) => void;
  setPendingArchetype: (archetype: string | null) => void;
  selectProfile: (id: string | null) => Promise<void>;
  generateNew: (archetype?: string | null) => Promise<HandwritingProfile | null>;
  ensureProfile: () => Promise<HandwritingProfile | null>;

  setPreviewText: (text: string) => void;
  patchStyle: (patch: Partial<StyleParams>) => void;
  setAllograph: (ch: string, allographId: string) => void;
  renameSelected: (name: string) => void;
  setNotes: (notes: string) => Promise<void>;
  toggleLockSelected: () => Promise<void>;
  deleteSelected: (hard?: boolean) => Promise<void>;
  forkSelected: () => Promise<HandwritingProfile | null>;
  saveDraft: () => Promise<HandwritingProfile | null>;
  renderLivePreview: () => Promise<void>;

  patchDemo: (patch: DemoStatePatch) => Promise<void>;
  applyToSheet: () => Promise<void>;
  renderSheetById: (profileId?: string | null) => Promise<void>;
  rerollSheet: () => Promise<void>;

  downloadBackup: () => Promise<void>;
  restoreBackup: (file: File, mode: 'merge' | 'replace') => Promise<void>;
}

export const useHandwritingStore = create<HandwritingStore>((set, get) => {
  const currentPen = (): ResolvedPen => {
    const { draft, state } = get();
    const inkPreset = useAppStore.getState().settings.ink_preset;
    const base = resolvePen(inkPreset, state?.pen_preset ?? draft?.pen_preset ?? 'pdf_ballpoint');
    return {
      color: state?.ink_color || draft?.ink_color || base.color,
      widthMm: state?.pen_width_mm ?? draft?.pen_width_mm ?? base.widthMm,
      opacity: state?.ink_opacity ?? base.opacity,
      penPreset: base.penPreset,
    };
  };

  const scheduleSheet = (delay = 200) => {
    if (sheetTimer) clearTimeout(sheetTimer);
    sheetTimer = setTimeout(() => {
      sheetTimer = null;
      const s = get();
      if (s.state?.demo_enabled) void s.renderSheetById(s.draft?.id ?? s.state.active_profile_id);
    }, delay);
  };

  const schedulePersist = (delay = 650) => {
    if (persistTimer) clearTimeout(persistTimer);
    persistTimer = setTimeout(() => {
      persistTimer = null;
      void get().saveDraft();
    }, delay);
  };

  const schedulePreview = (delay = 70) => {
    if (previewTimer) clearTimeout(previewTimer);
    previewTimer = setTimeout(() => {
      previewTimer = null;
      void get().renderLivePreview();
    }, delay);
  };

  const adoptProfile = (profile: HandwritingProfile) => {
    set((s) => ({
      selectedProfileId: profile.id,
      draft: structuredClone(profile),
      dirty: false,
      profiles: upsertProfile(s.profiles, profile),
    }));
    void api
      .getHandwritingUsage(profile.id)
      .then((usage) => {
        if (get().selectedProfileId === profile.id) set({ usage });
      })
      .catch(() => set({ usage: [] }));
    schedulePreview(0);
  };

  return {
    initialized: false,
    loading: false,
    generating: false,
    saving: false,
    previewLoading: false,
    sheetLoading: false,

    state: null,
    profiles: [],
    totalProfiles: 0,
    committedCount: 0,
    filterStatus: 'all',
    search: '',

    selectedProfileId: null,
    draft: null,
    dirty: false,
    usage: [],
    lastUniqueness: null,

    previewText: DEFAULT_PREVIEW_TEXT,
    livePreview: null,
    previewError: '',
    sheetPreview: null,
    seedSalt: 0,
    pendingArchetype: null,
    packs: [],
    packsLoaded: false,
    importingPack: false,

    loadPacks: async (force = false) => {
      if (get().packsLoaded && !force) return;
      try {
        const res = await api.listHandwritingPacks();
        if (res && Array.isArray(res.packs)) {
          set({ packs: res.packs, packsLoaded: true });
        }
      } catch {
        // Backend offline or older Stage 3 kernel: keep v1 UI working
      }
    },

    importPack: async (file, opts = {}) => {
      if (get().importingPack) return null;
      set({ importingPack: true });
      try {
        const summary = await api.importHandwritingPack(file, opts);
        set((s) => ({
          importingPack: false,
          packsLoaded: true,
          packs: [...s.packs.filter((p) => p.info.pack_id !== summary.info.pack_id), summary],
        }));
        if (summary.missing_krn.length > 0) {
          useAppStore
            .getState()
            .pushToast(
              `База «${summary.info.name_ru}» импортирована (${summary.krn_coverage}/${summary.krn_total} КРН); недостающие буквы добраны из донора`,
              'warning',
            );
        } else {
          useAppStore
            .getState()
            .pushToast(`База «${summary.info.name_ru}» готова: все 101 знаков КРН на месте`, 'success');
        }
        get().patchPackConfig({ base_pack_id: summary.info.pack_id, donor_pack_ids: [] });
        return summary;
      } catch (err) {
        set({ importingPack: false });
        useAppStore.getState().pushToast(errorText(err), 'error');
        return null;
      }
    },

    deletePack: async (packId) => {
      try {
        await api.deleteHandwritingPack(packId);
        set((s) => ({ packs: s.packs.filter((p) => p.info.pack_id !== packId) }));
        const draft = get().draft;
        if (draft && (draft.base_pack_id === packId || draft.donor_pack_ids?.includes(packId))) {
          get().patchPackConfig({
            base_pack_id: draft.base_pack_id === packId ? 'bellota_italic' : draft.base_pack_id,
            donor_pack_ids: (draft.donor_pack_ids ?? []).filter((id) => id !== packId),
          });
        }
        useAppStore.getState().pushToast('Импортированная база удалена', 'info');
        return true;
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
        return false;
      }
    },

    patchPackConfig: (patch) => {
      const draft = get().draft;
      if (!draft || draft.is_locked) return;
      const next: HandwritingProfile = {
        ...draft,
        ...patch,
        engine_version: 2,
        has_collision_warning: false,
      };
      if (patch.donor_pack_ids) {
        next.donor_pack_ids = patch.donor_pack_ids.slice(0, 3);
        if (!patch.hybrid_mix) {
          next.hybrid_mix = MIX_BY_DONOR_COUNT[next.donor_pack_ids.length] ?? [];
        }
      }
      if (patch.pen_preset) {
        next.pen_width_mm = PEN_PRESETS[patch.pen_preset].pen_width_mm;
      }
      set({ draft: next, dirty: true });
      if (patch.pen_preset || patch.ink_color || patch.pen_width_mm !== undefined) {
        set((s) =>
          s.state
            ? {
                state: {
                  ...s.state,
                  pen_preset: next.pen_preset ?? s.state.pen_preset,
                  ink_color: next.ink_color ?? s.state.ink_color,
                  pen_width_mm: next.pen_width_mm ?? s.state.pen_width_mm,
                  ink_opacity: PEN_PRESETS[(next.pen_preset ?? 'ballpoint') as PenPresetId]?.ink_opacity ?? s.state.ink_opacity,
                },
              }
            : s,
        );
        void api
          .patchHandwritingState({
            pen_preset: next.pen_preset ?? 'ballpoint',
            ink_color: next.ink_color,
            pen_width_mm: next.pen_width_mm,
            ink_opacity: PEN_PRESETS[(next.pen_preset ?? 'ballpoint') as PenPresetId]?.ink_opacity,
          })
          .catch(() => undefined);
      }
      schedulePreview(50);
      schedulePersist(600);
    },

    rerollLetterBias: async () => {
      const draft = get().draft;
      if (!draft || draft.is_locked) return;
      try {
        const bias = await api.sampleLetterBias();
        get().patchPackConfig({ personal_letter_bias: bias });
        useAppStore.getState().pushToast('Личные привычки к 16 ключевым буквам обновлены', 'info');
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    init: async () => {
      if (get().initialized || get().loading) return;
      if (!appUnsubscribe) {
        let prevInk = useAppStore.getState().settings.ink_preset;
        let prevPage = useAppStore.getState().activePage;
        appUnsubscribe = useAppStore.subscribe((app) => {
          if (app.settings.ink_preset !== prevInk) {
            prevInk = app.settings.ink_preset;
            const ink = INK_PRESETS[prevInk];
            set((s) => ({
              state: s.state ? { ...s.state, ink_color: ink.color } : s.state,
              draft: s.draft && !s.draft.is_locked ? { ...s.draft, ink_color: ink.color } : s.draft,
              dirty: s.draft && !s.draft.is_locked ? true : s.dirty,
            }));
            if (get().dirty) schedulePersist(650);
            schedulePreview(0);
            scheduleSheet(160);
          }
          if (app.activePage !== prevPage) {
            prevPage = app.activePage;
            scheduleSheet(60);
          }
        });
      }
      set({ loading: true });
      try {
        await Promise.all([get().refreshState(false), get().loadPacks()]);
        await get().loadProfiles();
        set({ initialized: true });
        const { state, draft } = get();
        if (state?.demo_enabled && state.active_profile_id) {
          void get().renderSheetById(state.active_profile_id);
        }
        if (!draft && state?.active_profile) {
          set({ draft: structuredClone(state.active_profile), selectedProfileId: state.active_profile.id });
        }
      } finally {
        set({ loading: false });
      }
    },

    refreshState: async (ensureProfile = false) => {
      try {
        const state = await api.getHandwritingState(ensureProfile);
        if (!state || typeof state !== 'object' || !state.style_defaults) return;
        set((s) => {
          const keepLocal =
            s.dirty && s.draft && s.draft.id === state.active_profile_id;
          const profiles = state.active_profile
            ? upsertProfile(s.profiles, state.active_profile)
            : s.profiles;
          return {
            state: { ...state, active_profile: keepLocal ? s.draft : state.active_profile },
            draft: keepLocal ? s.draft : state.active_profile ? structuredClone(state.active_profile) : s.draft,
            selectedProfileId: keepLocal
              ? s.selectedProfileId
              : (s.selectedProfileId ?? state.active_profile_id),
            profiles,
            sheetPreview: state.demo_enabled ? s.sheetPreview : null,
          };
        });
      } catch {
        // Backend offline: toolbar falls back to neutral badge
      }
    },

    loadProfiles: async () => {
      const { filterStatus, search } = get();
      try {
        const [filtered, all] = await Promise.all([
          api.listHandwritingProfiles({
            status: filterStatus === 'all' ? undefined : filterStatus,
            search: search.trim() || undefined,
            limit: 200,
          }),
          api.listHandwritingProfiles({ limit: 1 }),
        ]);
        set({
          profiles: Array.isArray(filtered?.profiles) ? filtered.profiles : [],
          totalProfiles: all?.total ?? 0,
          committedCount: all?.committed_count ?? 0,
        });
      } catch {
        // ignore transient offline
      }
    },

    setFilterStatus: (filterStatus) => {
      set({ filterStatus });
      void get().loadProfiles();
    },

    setSearch: (search) => {
      set({ search });
      if (searchTimer) clearTimeout(searchTimer);
      searchTimer = setTimeout(() => void get().loadProfiles(), 180);
    },

    setPendingArchetype: (pendingArchetype) => set({ pendingArchetype }),

    selectProfile: async (id) => {
      if (!id) return;
      if (get().dirty) await get().saveDraft();
      try {
        const profile =
          get().profiles.find((p) => p.id === id) ?? (await api.getHandwritingProfile(id));
        adoptProfile(profile);
        // Activate on backend too so demo sheets, pipeline rebuilds and SVG export use this hand
        const nextState = await api.patchHandwritingState({ active_profile_id: id });
        set((s) => ({
          state: {
            ...nextState,
            active_profile: s.dirty ? s.draft : (nextState.active_profile ?? profile),
          },
        }));
        if (nextState.demo_enabled) {
          await get().renderSheetById();
        } else if (nextState.use_pipeline) {
          const { usePipelineStore } = await import('./usePipelineStore');
          await usePipelineStore.getState().reloadPage();
        }
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    generateNew: async (archetype) => {
      if (get().generating) return null;
      if (get().dirty) await get().saveDraft();
      set({ generating: true });
      try {
        const arch = archetype !== undefined ? archetype : get().pendingArchetype;
        const resp = await api.generateHandwritingProfile({
          archetype: arch || null,
          candidates: 96,
        });
        set((s) => ({
          lastUniqueness: resp.uniqueness,
          state: s.state
            ? { ...s.state, active_profile_id: resp.profile.id, active_profile: resp.profile }
            : s.state,
        }));
        adoptProfile(resp.profile);
        void get().loadProfiles();
        scheduleSheet(120);
        schedulePipelineRebuild(160);
        return resp.profile;
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
        return null;
      } finally {
        set({ generating: false });
      }
    },

    ensureProfile: async () => {
      const existing = get().state?.active_profile;
      if (existing) {
        if (!get().draft) adoptProfile(existing);
        return existing;
      }
      return get().generateNew();
    },

    setPreviewText: (previewText) => {
      set({ previewText });
      schedulePreview(80);
    },

    patchStyle: (patch) => {
      const draft = get().draft;
      if (!draft || draft.is_locked) return;
      set({
        draft: { ...draft, style: { ...draft.style, ...patch }, has_collision_warning: false },
        dirty: true,
      });
      schedulePreview(60);
      schedulePersist(650);
    },

    setAllograph: (ch, allographId) => {
      const { draft, state } = get();
      if (!draft || draft.is_locked) return;
      const options = state?.allograph_options[ch] ?? [];
      const weights = Object.fromEntries(options.map((o) => [o.id, o.id === allographId ? 1.0 : 0.0]));
      set({
        draft: {
          ...draft,
          allograph_signature: { ...draft.allograph_signature, [ch]: allographId },
          allograph_weights: { ...draft.allograph_weights, [ch]: weights },
        },
        dirty: true,
      });
      schedulePreview(40);
      schedulePersist(550);
    },

    renameSelected: (name) => {
      const draft = get().draft;
      if (!draft) return;
      set({ draft: { ...draft, name }, dirty: true });
      schedulePersist(700);
    },

    setNotes: async (notes) => {
      const draft = get().draft;
      if (!draft) return;
      set({ draft: { ...draft, notes } });
      try {
        const saved = await api.patchHandwritingProfile(draft.id, { notes });
        set((s) => ({ profiles: upsertProfile(s.profiles, saved) }));
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    toggleLockSelected: async () => {
      const draft = get().draft;
      if (!draft) return;
      try {
        const saved = await api.patchHandwritingProfile(draft.id, { is_locked: !draft.is_locked });
        set((s) => ({
          draft: get().dirty && s.draft ? { ...s.draft, is_locked: saved.is_locked } : saved,
          profiles: upsertProfile(s.profiles, saved),
        }));
        useAppStore
          .getState()
          .pushToast(saved.is_locked ? 'Почерк защищён от изменений' : 'Защита снята', 'info');
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    deleteSelected: async (hard = false) => {
      const draft = get().draft;
      if (!draft) return;
      try {
        const { result } = await api.deleteHandwritingProfile(draft.id, hard);
        useAppStore
          .getState()
          .pushToast(result === 'archived' ? 'Почерк перенесён в архив' : 'Почерк удалён', 'info');
        if (result === 'deleted') {
          set((s) => ({
            draft: null,
            selectedProfileId: null,
            livePreview: null,
            profiles: s.profiles.filter((p) => p.id !== draft.id),
            state: s.state?.active_profile_id === draft.id ? { ...s.state, active_profile_id: null, active_profile: null } : s.state,
          }));
          await get().refreshState(false);
        }
        await get().loadProfiles();
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    forkSelected: async () => {
      const current = get().draft;
      if (!current) return null;
      try {
        const forked = await api.forkHandwritingProfile(current.id);
        set((s) => ({
          state: s.state ? { ...s.state, active_profile_id: forked.id, active_profile: forked } : s.state,
        }));
        adoptProfile(forked);
        await get().loadProfiles();
        useAppStore.getState().pushToast('Создан редактируемый вариант — оригинал сохранён', 'success');
        return forked;
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
        return null;
      }
    },

    saveDraft: async () => {
      if (persistTimer) {
        clearTimeout(persistTimer);
        persistTimer = null;
      }
      const current = get().draft;
      if (!current) return null;
      if (!get().dirty) return current;
      const mySeq = ++saveSeq;
      const snapshot = visualSnapshot(current);
      set({ saving: true });
      try {
        let target = current;
        if (target.status !== 'draft') {
          const forked = await api.forkHandwritingProfile(target.id);
          target = {
            ...forked,
            name: current.name,
            style: structuredClone(current.style),
            allograph_signature: { ...current.allograph_signature },
            allograph_weights: structuredClone(current.allograph_weights),
            base_pack_id: current.base_pack_id ?? '',
            donor_pack_ids: [...(current.donor_pack_ids ?? [])],
            hybrid_mix: [...(current.hybrid_mix ?? [])],
            personal_letter_bias: { ...(current.personal_letter_bias ?? {}) },
            pen_preset: current.pen_preset ?? 'ballpoint',
            ink_color: current.ink_color ?? forked.ink_color,
            pen_width_mm: current.pen_width_mm ?? forked.pen_width_mm,
          };
          if (mySeq === saveSeq) {
            set((s) => ({
              draft: s.draft ? { ...s.draft, id: target.id, status: 'draft', is_locked: false } : s.draft,
              selectedProfileId: target.id,
              state: s.state ? { ...s.state, active_profile_id: target.id, active_profile: target } : s.state,
            }));
          }
        }
        const patch: ProfilePatchRequest = {
          name: target.name.trim() || target.name,
          style: target.style,
          allograph_signature: target.allograph_signature,
          allograph_weights: target.allograph_weights,
          base_pack_id: target.base_pack_id ?? '',
          donor_pack_ids: target.donor_pack_ids ?? [],
          hybrid_mix: target.hybrid_mix ?? [],
          personal_letter_bias: target.personal_letter_bias ?? {},
          pen_preset: target.pen_preset ?? 'ballpoint',
          ink_color: target.ink_color,
          pen_width_mm: target.pen_width_mm,
        };
        const saved = await api.patchHandwritingProfile(target.id, patch);
        if (mySeq === saveSeq) {
          set((s) => {
            const unchanged = Boolean(s.draft && visualSnapshot(s.draft) === snapshot);
            const merged: HandwritingProfile = s.draft
              ? {
                  ...s.draft,
                  id: saved.id,
                  status: saved.status,
                  is_locked: saved.is_locked,
                  updated_at: saved.updated_at,
                  sample_preview_svg: saved.sample_preview_svg,
                  uniqueness_score: saved.uniqueness_score,
                  nearest_profile_id: saved.nearest_profile_id,
                  nearest_profile_name: saved.nearest_profile_name,
                  nearest_distance: saved.nearest_distance,
                  has_collision_warning: saved.has_collision_warning,
                }
              : saved;
            const activeMatches =
              s.state?.active_profile_id === saved.id || s.state?.active_profile_id === target.id;
            return {
              draft: merged,
              dirty: !unchanged,
              saving: false,
              profiles: upsertProfile(s.profiles, merged),
              state:
                s.state && (activeMatches || saved.status === 'draft')
                  ? { ...s.state, active_profile_id: saved.id, active_profile: merged }
                  : s.state,
            };
          });
          if (get().dirty) schedulePersist(500);
          else if (get().state?.demo_enabled) scheduleSheet(120);
          if (!get().dirty) schedulePipelineRebuild(220);
          void get().loadProfiles();
        } else {
          set({ saving: false });
        }
        return saved;
      } catch (err) {
        if (mySeq === saveSeq) set({ saving: false });
        useAppStore.getState().pushToast(errorText(err), 'error');
        return null;
      }
    },

    renderLivePreview: async () => {
      if (previewTimer) {
        clearTimeout(previewTimer);
        previewTimer = null;
      }
      const profile = get().draft;
      if (!profile) {
        set({ livePreview: null });
        return;
      }
      const seq = ++renderSeq;
      set({ previewLoading: true, livePreview: null, previewError: '' });
      const pen = currentPen();
      try {
        const res = await api.renderHandwritingText({
          profile,
          continuous: useWritingModeStore.getState().continuous,
          text: get().previewText,
          x_mm: 6.0,
          baseline_y_mm: 13.5,
          max_width_mm: 168.0,
          line_pitch_mm: Math.max(6.4, profile.style.x_height_mm * 3.1),
          max_lines: 5,
          ink_color: pen.color,
          pen_width_mm: pen.widthMm,
          pen_preset: pen.penPreset,
          ink_opacity: pen.opacity,
        });
        if (seq === renderSeq) set({ livePreview: res, previewError: '', previewLoading: false });
      } catch (err) {
        if (seq === renderSeq) set({ livePreview: null, previewError: errorText(err), previewLoading: false });
      }
    },

    patchDemo: async (patch) => {
      const keys = Object.keys(patch);
      if (keys.length === 1 && keys[0] === 'float_above_line_mm' && patch.float_above_line_mm !== undefined) {
        const val = patch.float_above_line_mm;
        useAppStore.getState().patchGravity({ baseline_offset_mm: val }, { history: false });
        set((s) =>
          s.state
            ? {
                state: {
                  ...s.state,
                  float_above_line_mm: val,
                  gravity: s.state.gravity
                    ? { ...s.state.gravity, baseline_offset_mm: val }
                    : s.state.gravity,
                },
              }
            : s,
        );
        if (demoSyncTimer) clearTimeout(demoSyncTimer);
        demoSyncTimer = setTimeout(() => {
          demoSyncTimer = null;
          void api.patchHandwritingState({ float_above_line_mm: val }).catch(() => undefined);
          void get().renderSheetById();
        }, 240);
        return;
      }
      try {
        const state = await api.patchHandwritingState(patch);
        if (!state || typeof state !== 'object' || !state.style_defaults) return;
        set((s) => {
          const keepLocal = s.dirty && s.draft && s.draft.id === state.active_profile_id;
          return {
            state: { ...state, active_profile: keepLocal ? s.draft : state.active_profile },
            draft: keepLocal || !state.active_profile ? s.draft : structuredClone(state.active_profile),
            selectedProfileId: keepLocal ? s.selectedProfileId : (s.selectedProfileId ?? state.active_profile_id),
            sheetPreview: state.demo_enabled ? s.sheetPreview : null,
            profiles: state.active_profile ? upsertProfile(s.profiles, state.active_profile) : s.profiles,
          };
        });
        if (state.demo_enabled) {
          if (!get().draft && state.active_profile) adoptProfile(state.active_profile);
          schedulePreview(0);
          void get().renderSheetById(state.active_profile_id);
          void get().loadProfiles();
        }
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    applyToSheet: async () => {
      const saved = (await get().saveDraft()) ?? get().draft;
      if (!saved) return;
      const app = useAppStore.getState();
      try {
        const committed = await api.commitHandwritingProfile(saved.id, {
          project_name: app.projectName,
          pages_count: (app.blank ?? app.filled)?.page_count ?? 1,
          action: 'apply',
        });
        if (app.analysis) {
          // Stage 4: real analysed document — render OCR/edited blocks onto printed rules
          const state = await api.patchHandwritingState({
            demo_enabled: false,
            use_pipeline: true,
            project_name: app.projectName,
          });
          set((s) => ({
            draft: structuredClone(committed),
            selectedProfileId: committed.id,
            dirty: false,
            profiles: upsertProfile(s.profiles, committed),
            state: {
              ...state,
              demo_enabled: false,
              use_pipeline: true,
              active_profile_id: committed.id,
              active_profile: committed,
            },
          }));
          const { usePipelineStore } = await import('./usePipelineStore');
          await usePipelineStore.getState().ensurePage(app.activePage, { autoOcr: true, force: true });
          await usePipelineStore.getState().rebuild();
          await get().loadProfiles();
          app.pushToast(
            `Почерк «${committed.name}» применён к странице ${app.activePage + 1} документа`,
            'success',
          );
          return;
        }
        await api.patchHandwritingState({ demo_enabled: true, project_name: app.projectName });
        set((s) => ({
          draft: structuredClone(committed),
          selectedProfileId: committed.id,
          dirty: false,
          profiles: upsertProfile(s.profiles, committed),
          state: s.state
            ? { ...s.state, demo_enabled: true, active_profile_id: committed.id, active_profile: committed }
            : s.state,
        }));
        await get().loadProfiles();
        await get().renderSheetById(committed.id);
        app.pushToast(`Почерк «${committed.name}» применён к листу КРН-2.1`, 'success');
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    renderSheetById: async (profileId) => {
      if (sheetTimer) {
        clearTimeout(sheetTimer);
        sheetTimer = null;
      }
      const st = get().state;
      const id = profileId ?? st?.active_profile_id;
      if (!id || !st?.demo_enabled) return;
      const seq = ++sheetSeq;
      set({ sheetLoading: true });
      const app = useAppStore.getState();
      const pen = currentPen();
      try {
        const res = await api.previewDemoSheet(
          {
            profile_id: id,
            page_index: app.activePage,
            include_table: st.include_table,
            float_above_line_mm: st.float_above_line_mm,
            ink_color: pen.color,
            pen_width_mm: pen.widthMm,
            pen_preset: pen.penPreset,
            ink_opacity: pen.opacity,
            seed_salt: get().seedSalt,
          },
          true,
        );
        if (seq === sheetSeq) set({ sheetPreview: res, sheetLoading: false });
      } catch (err) {
        if (seq === sheetSeq) set({ sheetLoading: false });
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    rerollSheet: async () => {
      const next = get().seedSalt + 1;
      set({ seedSalt: next });
      await get().renderSheetById();
    },

    downloadBackup: async () => {
      try {
        if (get().dirty) await get().saveDraft();
        await api.downloadHandwritingBackup();
        useAppStore.getState().pushToast('Резервная копия базы почерков скачана', 'success');
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },

    restoreBackup: async (file, mode) => {
      try {
        const raw = JSON.parse(await file.text()) as ProfileBackup;
        if (raw.format !== 'inkflow-profiles-backup' || !Array.isArray(raw.profiles)) {
          throw new ApiError('Это не резервная копия почерков InkFlow', 422);
        }
        const res = await api.restoreHandwritingBackup(raw, mode);
        await Promise.all([get().refreshState(false), get().loadPacks()]);
        await get().loadProfiles();
        useAppStore
          .getState()
          .pushToast(
            `Восстановлено: новых ${res.imported}, обновлено ${res.updated} · в базе ${res.total_committed}`,
            'success',
          );
      } catch (err) {
        useAppStore.getState().pushToast(errorText(err), 'error');
      }
    },
  };
});
