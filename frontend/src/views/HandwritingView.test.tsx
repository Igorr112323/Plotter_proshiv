import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { HandwritingView } from './HandwritingView';
import { SheetCanvas } from '../components/canvas/SheetCanvas';
import { useHandwritingStore } from '../store/useHandwritingStore';
import { useAppStore } from '../store/useAppStore';
import {
  makeHwState,
  makeProfile,
  makeRenderResponse,
  makeSheetResponse,
} from '../test/fixtures/handwritingFixtures';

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
    restoreHandwritingBackup: vi.fn(),
    downloadHandwritingBackup: vi.fn().mockResolvedValue(undefined),
  },
}));

vi.mock('../lib/api', () => ({
  ApiError: class ApiError extends Error {},
  api: apiMock,
}));

describe('Stage 3 UI: HandwritingView & SheetCanvas demo layers', () => {
  beforeEach(() => {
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
    apiMock.renderHandwritingText.mockResolvedValue(makeRenderResponse('prof-1'));
    apiMock.previewDemoSheet.mockResolvedValue(makeSheetResponse('prof-1'));
    apiMock.commitHandwritingProfile.mockImplementation(async (id: string) =>
      makeProfile({ id, status: 'committed' }),
    );
    apiMock.patchHandwritingProfile.mockImplementation(async (id: string, patch) =>
      makeProfile({ ...draft, ...patch, id, style: { ...draft.style, ...(patch.style ?? {}) } }),
    );

    useAppStore.setState({
      activeTab: 'handwriting',
      blank: null,
      filled: null,
      activePage: 0,
      activeTool: 'select',
      holdingOriginal: false,
      strokes: [],
      layers: {
        ...useAppStore.getState().layers,
        handwriting: { visible: true, opacity: 1 },
        trajectory: { visible: false, opacity: 0.75 },
      },
    });
    useHandwritingStore.setState({
      initialized: true,
      loading: false,
      generating: false,
      saving: false,
      previewLoading: false,
      sheetLoading: false,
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
  });

  it('renders live strokes, edits slant slider, switches allograph and applies to sheet', async () => {
    render(<HandwritingView />);

    await waitFor(() => expect(apiMock.renderHandwritingText).toHaveBeenCalled());
    await waitFor(() =>
      expect(screen.getByTestId('handwriting-live-preview').querySelectorAll('path').length).toBe(2),
    );
    expect(screen.getByTestId('uniqueness-panel')).toHaveTextContent('Уникален среди сохранённых');
    expect(screen.getByTestId('profile-list').querySelectorAll('[data-profile-id]')).toHaveLength(1);

    // Slant slider (min -6, max 28)
    const slant = screen.getByRole('slider', { name: 'Наклон' });
    fireEvent.change(slant, { target: { value: '22' } });
    expect(useHandwritingStore.getState().draft?.style.slant_deg).toBe(22);
    expect(useHandwritingStore.getState().dirty).toBe(true);

    // Switch to allographs tab and pick t_bar
    fireEvent.click(screen.getByRole('button', { name: 'Аллографы' }));
    const tSelect = screen.getByLabelText('Аллограф буквы т');
    fireEvent.change(tSelect, { target: { value: 't_bar' } });
    expect(useHandwritingStore.getState().draft?.allograph_signature['т']).toBe('t_bar');

    // Apply commits draft & activates demo sheet
    fireEvent.click(screen.getByTestId('apply-to-sheet'));
    await waitFor(() => expect(apiMock.commitHandwritingProfile).toHaveBeenCalledWith('prof-1', expect.anything()));
    await waitFor(() => expect(apiMock.previewDemoSheet).toHaveBeenCalled());
    expect(useHandwritingStore.getState().state?.demo_enabled).toBe(true);
    expect(useHandwritingStore.getState().draft?.status).toBe('committed');
  });

  it('honors Pen Down and Pen Up layer visibility for synthesized KRN strokes on SheetCanvas', async () => {
    const committed = makeProfile({ id: 'prof-1', status: 'committed' });
    useHandwritingStore.setState({
      state: makeHwState({ demo_enabled: true, active_profile: committed }),
      draft: structuredClone(committed),
      sheetPreview: makeSheetResponse('prof-1'),
    });
    useAppStore.setState({ activeTab: 'editor' });

    const { container } = render(<SheetCanvas />);
    expect(container.querySelectorAll('#layer-handwriting [data-demo-stroke]')).toHaveLength(3);
    expect(screen.getByTestId('demo-sheet-panel')).toBeInTheDocument();
    expect(container.querySelector('#layer-trajectory')).toBeNull();

    // Pen Up trajectory layer shows 2 pen-lift transitions between the 3 synthesized strokes
    act(() => useAppStore.getState().toggleLayer('trajectory'));
    expect(container.querySelectorAll('#layer-trajectory line')).toHaveLength(2);

    // Hiding handwriting layer removes demo strokes AND trajectory overlay
    act(() => useAppStore.getState().toggleLayer('handwriting'));
    expect(container.querySelector('#layer-handwriting')).toBeNull();
    expect(container.querySelector('#layer-trajectory')).toBeNull();

    // Closing demo panel disables demo on backend and hides sheet strokes
    act(() => useAppStore.getState().toggleLayer('handwriting'));
    fireEvent.click(screen.getByRole('button', { name: 'Скрыть демо-заполнение' }));
    await waitFor(() =>
      expect(apiMock.patchHandwritingState).toHaveBeenCalledWith({ demo_enabled: false }),
    );
  });
});
