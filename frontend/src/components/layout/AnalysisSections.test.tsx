import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { AnalysisInfoSection, SelectedBlockSection } from './AnalysisSections';
import { useAppStore } from '../../store/useAppStore';
import { krnAnalysisFixture } from '../../test/fixtures/krnAnalysis';
import { BLOCK_KIND_META, blockStrokeLengthMm } from '../../lib/blockMeta';
import type { DocumentInfo } from '../../lib/types';

const runAnalysisMock = vi.fn();

vi.mock('../../lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../lib/api')>();
  return {
    ...actual,
    api: {
      ...actual.api,
      runAnalysis: (...args: unknown[]) => runAnalysisMock(...args),
    },
  };
});

describe('Stage 2 analysis panels (real KRN-2.1 fixture)', () => {
  beforeEach(() => {
    runAnalysisMock.mockReset();
    const firstLined = krnAnalysisFixture.pages[0].blocks.find((b) => b.kind === 'lined_text')!;
    useAppStore.setState({
      blank: { document_id: 'test-blank' } as DocumentInfo,
      filled: { document_id: 'test-filled' } as DocumentInfo,
      analysis: krnAnalysisFixture,
      activePage: 0,
      selectedBlockId: firstLined.id,
      analyzing: false,
      exclusions: [],
      past: [],
      future: [],
      toasts: [],
      showVectorCallouts: true,
    });
  });

  it('shows measured baseline float and target printed line for lined_text', () => {
    render(<SelectedBlockSection />);
    expect(screen.getByTestId('selected-block-panel')).toBeInTheDocument();
    expect(screen.getByText('Текст на линейке')).toBeInTheDocument();
    expect(screen.getByText('Зависание над строкой')).toBeInTheDocument();
    expect(screen.getByText('+1,14 мм')).toBeInTheDocument();
    expect(screen.getByText(/y = 31,18 мм/)).toBeInTheDocument();
  });

  it('excludes selected block with 0.5 mm padding via re-analysis', async () => {
    runAnalysisMock.mockResolvedValue({ ...krnAnalysisFixture, summary: { ...krnAnalysisFixture.summary } });
    const firstLined = krnAnalysisFixture.pages[0].blocks.find((b) => b.kind === 'lined_text')!;
    render(<SelectedBlockSection />);

    fireEvent.click(screen.getByRole('button', { name: /Исключить этот блок как лишний/ }));

    await waitFor(() => expect(runAnalysisMock).toHaveBeenCalledTimes(1));
    const payload = runAnalysisMock.mock.calls[0][0] as { exclusions: Array<Record<string, number>> };
    const [x0, y0, x1, y1] = firstLined.bbox_mm;
    expect(payload.exclusions).toEqual([
      { x0: x0 - 0.5, y0: y0 - 0.5, x1: x1 + 0.5, y1: y1 + 0.5 },
    ]);
    expect(useAppStore.getState().past).toHaveLength(1);
  });

  it('renders registration, line pitch and vector callout summary', () => {
    render(<AnalysisInfoSection />);
    expect(screen.getByTestId('analysis-info-panel')).toBeInTheDocument();
    expect(screen.getByText('Вычитание пустого шаблона (filled − blank)')).toBeInTheDocument();
    expect(screen.getByText('5,69 мм')).toBeInTheDocument();
    expect(screen.getByText('Точное совпадение (0,0)')).toBeInTheDocument();
    expect(screen.getByText('76, 98, 175')).toBeInTheDocument();
  });

  it('computes vectorized callout lengths in mm and has Russian labels for all kinds', () => {
    const callouts = krnAnalysisFixture.pages[0].blocks.filter((b) => b.kind === 'callout_drawing');
    expect(callouts.length).toBe(3);
    for (const c of callouts) {
      expect(blockStrokeLengthMm(c)).toBeGreaterThan(8);
    }
    expect(Object.keys(BLOCK_KIND_META).sort()).toEqual(
      ['callout_drawing', 'lined_text', 'short_label', 'table_text'].sort(),
    );
  });
});
