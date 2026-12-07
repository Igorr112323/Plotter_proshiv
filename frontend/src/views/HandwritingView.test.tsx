import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { HandwritingView } from './HandwritingView';
import { SheetCanvas } from '../components/canvas/SheetCanvas';
import { useHandwritingStore } from '../store/useHandwritingStore';
import { useAppStore } from '../store/useAppStore';
import {
  makeHwState,
  makePackList,
  makePackSummary,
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
    listHandwritingPacks: vi.fn(),
    previewHandwritingPack: vi.fn(),
    importHandwritingPack: vi.fn(),
    importHandwritingPackBatch: vi.fn(),
    deleteHandwritingPack: vi.fn(),
    sampleLetterBias: vi.fn(),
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
    apiMock.listHandwritingPacks.mockResolvedValue(makePackList());
    apiMock.sampleLetterBias.mockResolvedValue({ а: -0.05, н: 0.06 });
    apiMock.importHandwritingPack.mockResolvedValue(
      makePackSummary('uploaded_font', 'Загруженный шрифт', { builtin: false }),
    );
    apiMock.importHandwritingPackBatch.mockImplementation(async (files: File[]) => [{
      filename: files[0].name, summary: makePackSummary('uploaded_font', 'Загруженный шрифт', { builtin: false }),
      cyrillic_coverage: 33, cyrillic_total: 33, preview: makeRenderResponse('prof-1'), warning: null, error: null,
    }]);
    apiMock.deleteHandwritingPack.mockResolvedValue({ pack_id: 'my_hand', result: 'deleted' });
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
      packs: makePackList().packs,
      packsLoaded: true,
      importingPack: false,
    });
  });

  afterEach(() => {
    vi.clearAllTimers();
  });

  it('uses the document pen for saved profile-card geometry', async () => {
    const state = makeHwState({ ink_color: '#28429C', pen_width_mm: 0.225, ink_opacity: 0.88 });
    const profile = makeProfile({
      sample_preview_svg: '<svg><g id="preview-ink" stroke="#000000"><path d="M0 0L1 1"/></g></svg>',
    });
    useHandwritingStore.setState({ state, profiles: [profile], draft: profile });
    const { container } = render(<HandwritingView />);
    const preview = container.querySelector<HTMLElement>('.profile-card-preview');
    expect(preview?.style.getPropertyValue('--preview-ink-color')).toBe('#28429C');
    expect(preview?.style.getPropertyValue('--preview-ink-width')).toBe('0.225');
    expect(preview?.style.getPropertyValue('--preview-ink-opacity')).toBe('0.88');
    await waitFor(() => expect(apiMock.renderHandwritingText).toHaveBeenCalled());
  });

  it('renders live strokes, edits slant slider, switches allograph and applies to sheet', async () => {
    render(<HandwritingView />);

    await waitFor(() => expect(apiMock.renderHandwritingText).toHaveBeenCalled());
    await waitFor(() =>
      expect(screen.getByTestId('handwriting-live-preview').querySelectorAll('path').length).toBe(2),
    );
    expect(screen.getByTestId('uniqueness-panel')).toHaveTextContent('Уникален среди сохранённых');
    expect(screen.getByTestId('profile-list').querySelectorAll('[data-profile-id]')).toHaveLength(1);

    // Slant slider (min -6, max 28) lives in «Форма букв»
    fireEvent.click(screen.getByRole('button', { name: 'Форма букв' }));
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

  it('Stage 4.5: kinematics v2 sliders, base pack + donor mix, pen preset and drag-and-drop import', async () => {
    render(<HandwritingView />);
    await waitFor(() => expect(apiMock.renderHandwritingText).toHaveBeenCalled());

    // Kinematics v2 is the default tab: AR(1) hurry & variability sliders pass physical pen params
    const hurry = screen.getByRole('slider', { name: 'Спешка письма' });
    fireEvent.change(hurry, { target: { value: '65' } });
    expect(useHandwritingStore.getState().draft?.style.hurry).toBeCloseTo(0.65, 4);
    const taper = screen.getByRole('slider', { name: 'Конверт слова (старт → хвост)' });
    fireEvent.change(taper, { target: { value: '14' } });
    expect(useHandwritingStore.getState().draft?.style.word_taper).toBeCloseTo(0.14, 4);

    await waitFor(() => {
      expect(apiMock.renderHandwritingText).toHaveBeenLastCalledWith(
        expect.objectContaining({
          pen_preset: 'ballpoint',
          ink_color: '#1D3C96',
          pen_width_mm: 0.27,
          ink_opacity: 0.92,
        }),
      );
    });

    // Switch base to Caveat and add compatible Scan donor (auto 28% mix); GOST print is incompatible
    const baseSelect = screen.getByTestId('base-pack-select');
    expect(baseSelect).toHaveValue('bellota_italic');
    fireEvent.change(baseSelect, { target: { value: 'caveat' } });
    const chips = screen.getByTestId('donor-chips');
    const gostBtn = Array.from(chips.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('ГОСТ А'),
    )!;
    expect(gostBtn).toBeDisabled();
    const scanBtn = Array.from(chips.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('Скан ученика'),
    )!;
    fireEvent.click(scanBtn);
    expect(useHandwritingStore.getState().draft?.base_pack_id).toBe('caveat');
    expect(useHandwritingStore.getState().draft?.donor_pack_ids).toEqual(['scan_student']);
    expect(useHandwritingStore.getState().draft?.hybrid_mix).toEqual([0.28]);

    // Reroll personal letter habits from server distribution
    fireEvent.click(screen.getByTestId('reroll-bias'));
    await waitFor(() => expect(apiMock.sampleLetterBias).toHaveBeenCalled());
    expect(useHandwritingStore.getState().draft?.personal_letter_bias).toEqual({ а: -0.05, н: 0.06 });

    // Explicitly unlock physical pen before changing it.
    fireEvent.click(screen.getByLabelText('Разблокировать перо'));
    // Gel pen preset updates width 0.38 mm & opacity 0.94 on session + preview
    const gelPreset = Array.from(screen.getByTestId('pen-presets').querySelectorAll('button')).find(
      (b) => b.textContent?.includes('Гелевая'),
    )!;
    fireEvent.click(gelPreset);
    await waitFor(() =>
      expect(apiMock.patchHandwritingState).toHaveBeenCalledWith(
        expect.objectContaining({ pen_preset: 'gel' }),
      ),
    );

    // Multiple files are processed independently and progress is reported.
    const dz = screen.getByTestId('pack-dropzone');
    const ttf = new File([new Uint8Array([0, 1, 0, 0])], 'my_cursive.ttf', { type: 'font/ttf' });
    const second = new File(['font'], 'second.svg', { type: 'image/svg+xml' });
    fireEvent.drop(dz, { dataTransfer: { files: [ttf, second] } });
    await waitFor(() => expect(apiMock.importHandwritingPackBatch).toHaveBeenCalledTimes(2));
    expect(apiMock.importHandwritingPackBatch.mock.calls[0][0][0].name).toBe('my_cursive.ttf');
    await screen.findByText(/Обработано файлов: 2 \/ 2/);

    // Two-step delete of user pack (builtin packs have no delete button)
    const delBtn = screen.getByRole('button', { name: 'Удалить базу Моя рука' });
    fireEvent.click(delBtn);
    fireEvent.click(screen.getByRole('button', { name: 'Удалить?' }));
    await waitFor(() => expect(apiMock.deleteHandwritingPack).toHaveBeenCalledWith('my_hand'));
  });
});
