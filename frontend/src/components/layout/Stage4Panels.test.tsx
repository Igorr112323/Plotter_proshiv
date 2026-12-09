import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { GravityInspector } from './GravityInspector';
import { OcrSettingsPanel } from './OcrSettingsPanel';
import { ProofreadDrawer } from './ProofreadDrawer';
import { AnalysisInfoSection, SelectedBlockSection } from './AnalysisSections';
import { ExportMenu } from './ExportMenu';
import { SheetCanvas } from '../canvas/SheetCanvas';
import { useAppStore } from '../../store/useAppStore';
import { usePipelineStore } from '../../store/usePipelineStore';
import { useEditorStore } from '../../store/useEditorStore';
import { useHandwritingStore } from '../../store/useHandwritingStore';
import { krnAnalysisFixture } from '../../test/fixtures/krnAnalysis';
import { makeHwState } from '../../test/fixtures/handwritingFixtures';
import {
  makeOcrPresets,
  makeOcrSettings,
  makePipelinePage,
} from '../../test/fixtures/pipelineFixtures';
import { DEFAULT_GRAVITY, type BlockPatchRequest } from '../../lib/types';

const { apiMock } = vi.hoisted(() => ({
  apiMock: {
    updateSettings: vi.fn().mockResolvedValue({}),
    exportProjectPage: vi.fn().mockResolvedValue(undefined),
    getOcrSettings: vi.fn(),
    updateOcrSettings: vi.fn(),
    getOcrPresets: vi.fn(),
    testOcrConnection: vi.fn(),
    clearOcrCache: vi.fn(),
    patchPipelineBlock: vi.fn(),
    rebuildPipelinePage: vi.fn(),
  },
}));

vi.mock('../../lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../lib/api')>();
  return { ...actual, api: { ...actual.api, ...apiMock } };
});

describe('Stage 4 UI panels', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAppStore.setState({
      analysis: krnAnalysisFixture,
      activePage: 0,
      selectedBlockId: null,
      settings: { ...useAppStore.getState().settings, gravity: { ...DEFAULT_GRAVITY } },
      past: [],
      future: [],
      toasts: [],
      exportMenuOpen: true,
      showVectorCallouts: true,
    });
    useHandwritingStore.setState({
      initialized: true,
      sheetPreview: null,
      state: makeHwState({ demo_enabled: false, use_pipeline: true }),
    });
    usePipelineStore.setState({
      page: makePipelinePage(),
      ocrSettings: makeOcrSettings(),
      ocrPresets: makeOcrPresets(),
      proofreadOpen: false,
      proofreadFilter: 'all',
      savingBlockId: null,
      loading: false,
      rebuilding: false,
      runningOcr: false,
      lastTest: null,
    });
    apiMock.updateSettings.mockResolvedValue({});
    apiMock.getOcrSettings.mockResolvedValue(makeOcrSettings());
    apiMock.getOcrPresets.mockResolvedValue(makeOcrPresets());
  });

  afterEach(() => {
    cleanup();
  });

  it('GravityInspector edits unified baseline offset and resets to +0.15 mm defaults', () => {
    render(<GravityInspector />);
    expect(screen.getByTestId('baseline-preview')).toBeInTheDocument();
    expect(screen.getByText(/По умолчанию \+0,15 мм/)).toBeInTheDocument();

    fireEvent.change(screen.getByRole('slider', { name: 'Отступ от нижней линии' }), {
      target: { value: '0.45' },
    });
    expect(useAppStore.getState().settings.gravity.baseline_offset_mm).toBe(0.45);

    fireEvent.click(screen.getByRole('button', { name: 'Сбросить посадку на строку' }));
    expect(useAppStore.getState().settings.gravity).toEqual(DEFAULT_GRAVITY);
    expect(useAppStore.getState().past.length).toBeGreaterThan(0);
  });

  it('SelectedBlockSection uses PipelineBlockEditor with aligned crop, context toggle and per-block offset', async () => {
    const page = makePipelinePage();
    page.blocks[0] = { ...page.blocks[0], rendered_text: 'Назначение. Перенесённое слово' };
    usePipelineStore.setState({ page });
    useAppStore.setState({ selectedBlockId: 'p0-lined-0' });
    apiMock.patchPipelineBlock.mockResolvedValue({
      ...page,
      blocks: page.blocks.map((b) =>
        b.id === 'p0-lined-0' ? { ...b, baseline_override_mm: 0.3 } : b,
      ),
    });

    render(<SelectedBlockSection />);
    const editor = screen.getByTestId('pipeline-block-editor');
    expect(within(editor).getByTestId('section-flow-note')).toHaveTextContent(
      'На листе в этой строке: Назначение. Перенесённое слово',
    );
    const img = within(editor).getByAltText('Кроп блока p0-lined-0') as HTMLImageElement;
    expect(img.src).toContain('/api/ocr/blocks/p0-lined-0/crop?page_index=0');
    expect(img.src).not.toContain('pad_mm=');

    fireEvent.click(within(editor).getByRole('button', { name: 'Показать контекст вокруг блока' }));
    await waitFor(() => {
      const wide = within(editor).getByAltText('Кроп блока p0-lined-0') as HTMLImageElement;
      expect(wide.src).toContain('pad_mm=6');
    });

    fireEvent.change(within(editor).getByRole('slider', { name: 'Отступ блока' }), {
      target: { value: '0.3' },
    });
    await waitFor(() =>
      expect(apiMock.patchPipelineBlock).toHaveBeenCalledWith(0, 'p0-lined-0', {
        baseline_override_mm: 0.3,
      }),
    );
  });

  it('AnalysisInfoSection shows pipeline review/edit/warning counts and opens ProofreadDrawer', () => {
    render(
      <>
        <AnalysisInfoSection />
        <ProofreadDrawer />
      </>,
    );
    const card = screen.getByTestId('pipeline-summary-card');
    expect(within(card).getByText('7 блок.')).toBeInTheDocument();
    expect(within(card).getByText('Проверить: 1')).toBeInTheDocument();
    expect(within(card).getByText('Правки: 1')).toBeInTheDocument();
    expect(within(card).getByText('⚠ 1')).toBeInTheDocument();
    expect(screen.queryByTestId('proofread-drawer')).not.toBeInTheDocument();

    fireEvent.click(within(card).getByRole('button', { name: 'Вычитка' }));
    expect(screen.getByTestId('proofread-drawer')).toBeInTheDocument();
  });

  it('ProofreadDrawer filters blocks and confirms before overwriting user edits on per-row OCR (409)', async () => {
    usePipelineStore.setState({ proofreadOpen: true });
    apiMock.patchPipelineBlock.mockImplementation(
      async (_idx: number, id: string, patch: BlockPatchRequest) => {
        if (patch.apply_ocr && !patch.force_overwrite) {
          return Promise.reject(
            new (await import('../../lib/api')).ApiError('Есть ручная правка', 409),
          );
        }
        const page = makePipelinePage();
        return {
          ...page,
          blocks: page.blocks.map((b) =>
            b.id === id ? { ...b, text: 'Распознано заново.', is_user_edited: false } : b,
          ),
        };
      },
    );
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true);

    render(<ProofreadDrawer />);
    fireEvent.click(screen.getByRole('button', { name: /Правки · 1/ }));
    expect(screen.getByLabelText('Текст блока p0-table-r1c0')).toBeInTheDocument();
    expect(screen.queryByLabelText('Текст блока p0-lined-0')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /⚠ · 1/ }));
    expect(screen.getByLabelText('Текст блока p0-table-r1c1')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Правки · 1/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Распознать блок p0-table-r1c0' }));

    await waitFor(() => expect(confirmSpy).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(apiMock.patchPipelineBlock).toHaveBeenLastCalledWith(0, 'p0-table-r1c0', {
        apply_ocr: true,
        force_overwrite: true,
      }),
    );
    // Block lost is_user_edited, so it leaves the active "Правки" filter
    await waitFor(() =>
      expect(screen.getByText('Нет блоков в этой категории.')).toBeInTheDocument(),
    );
    confirmSpy.mockRestore();
  });

  it('OcrSettingsPanel wipes plaintext key on save/test, shows non-DPAPI warning and never stores key in store', async () => {
    const vision = makeOcrSettings({ provider: 'vision_api', vault_backend: 'fallback' });
    usePipelineStore.setState({ ocrSettings: vision });
    apiMock.getOcrSettings.mockResolvedValue(vision);
    apiMock.updateOcrSettings.mockResolvedValue(
      makeOcrSettings({
        provider: 'vision_api',
        vault_backend: 'fallback',
        has_api_key: true,
        masked_api_key: 'sk-••••abcd',
      }),
    );
    apiMock.testOcrConnection.mockResolvedValue({
      ok: true,
      message: 'Подключено',
      latency_ms: 210,
      model: 'gpt-4o-mini',
    });

    render(<OcrSettingsPanel />);
    await waitFor(() => expect(screen.getByTestId('ocr-settings-panel')).toBeInTheDocument());
    expect(screen.getByText(/Windows DPAPI недоступен/)).toBeInTheDocument();

    const keyInput = screen.getByLabelText('Новый API-ключ') as HTMLInputElement;
    fireEvent.change(keyInput, { target: { value: 'sk-secret-stage4-key' } });
    fireEvent.click(screen.getByRole('button', { name: 'Сохранить' }));

    await waitFor(() =>
      expect(apiMock.updateOcrSettings).toHaveBeenCalledWith({ api_key: 'sk-secret-stage4-key' }),
    );
    await waitFor(() => expect(keyInput.value).toBe(''));
    expect(JSON.stringify(usePipelineStore.getState())).not.toContain('sk-secret-stage4-key');
    expect(screen.getByText(/Сохранён: sk-••••abcd/)).toBeInTheDocument();

    fireEvent.change(keyInput, { target: { value: 'sk-test-only-key' } });
    fireEvent.click(screen.getByRole('button', { name: 'Проверить подключение' }));
    await waitFor(() =>
      expect(apiMock.testOcrConnection).toHaveBeenCalledWith(
        expect.objectContaining({ api_key: 'sk-test-only-key', protocol: 'openai_compatible' }),
      ),
    );
    await waitFor(() => expect(keyInput.value).toBe(''));
    expect(screen.getByTestId('ocr-test-result')).toHaveTextContent('Подключено');
  });

  it('ExportMenu warns about pipeline overflow/collision blocks and documents the archive', () => {
    render(<ExportMenu />);
    expect(screen.getByTestId('export-pipeline-warning')).toHaveTextContent(
      '1 блок. с предупреждением',
    );
    expect(screen.getByText(/Архив с документами/)).toBeInTheDocument();
  });
it('exports the current editor and document page from the main menu', async () => {
    useAppStore.setState({analysis: null, activePage: 2});
    render(<ExportMenu />);
    fireEvent.click(screen.getByRole('button', {name: /Проект PDF/}));
    await waitFor(() => expect(apiMock.exportProjectPage).toHaveBeenCalledWith(useEditorStore.getState().history.present, 2, 'pdf'));
    fireEvent.click(screen.getByRole('button', {name: /Команды пера/}));
    await waitFor(() => expect(apiMock.exportProjectPage).toHaveBeenCalledWith(useEditorStore.getState().history.present, 2, 'commands'));
  });
it('SheetCanvas renders pipeline strokes, clickable empty 8th slot and warning frames without demo strokes', async () => {
    const { container } = render(<SheetCanvas />);
    expect(screen.getByTestId('pipeline-canvas-panel')).toBeInTheDocument();
    expect(screen.queryByTestId('demo-sheet-panel')).not.toBeInTheDocument();
    // 5 synthesize blocks with 1 stroke each; empty slot & vectorized callout have 1 stroke in fixture
    expect(
      container.querySelectorAll('#layer-handwriting [data-pipeline-stroke]').length,
    ).toBeGreaterThan(0);
    expect(container.querySelectorAll('#layer-handwriting [data-demo-stroke]')).toHaveLength(0);
    // All 7 pipeline blocks (including empty slot-p0-line-10) are selectable on canvas
    expect(container.querySelectorAll('#layer-blocks [data-block-id]')).toHaveLength(7);

    const warnRect = container.querySelector('#layer-blocks [data-block-id="p0-table-r1c1"]');
    expect(warnRect?.getAttribute('stroke')).toBe('#FF9500');

    fireEvent.pointerDown(
      container.querySelector('#layer-blocks [data-block-id="p0-lined-10"]')!,
      { button: 0, clientX: 100, clientY: 100 },
    );
    await waitFor(() =>
      expect(useAppStore.getState().selectedBlockId).toBe('p0-lined-10'),
    );
  });
});
