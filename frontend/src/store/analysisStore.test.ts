import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useAppStore } from './useAppStore';
import { krnAnalysisFixture } from '../test/fixtures/krnAnalysis';
import type { DocumentInfo } from '../lib/types';

const runAnalysisMock = vi.fn();

vi.mock('../lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../lib/api')>();
  return {
    ...actual,
    api: {
      ...actual.api,
      runAnalysis: (...args: unknown[]) => runAnalysisMock(...args),
      updateSettings: vi.fn().mockResolvedValue({}),
    },
  };
});

describe('analysis store exclusions & undo/redo', () => {
  beforeEach(() => {
    runAnalysisMock.mockReset().mockResolvedValue(krnAnalysisFixture);
    useAppStore.setState({
      blank: { document_id: 'test-blank' } as DocumentInfo,
      filled: { document_id: 'test-filled' } as DocumentInfo,
      analysis: krnAnalysisFixture,
      exclusions: [],
      past: [],
      future: [],
      toasts: [],
      analyzing: false,
    });
  });

  it('normalizes exclusion rectangles and supports undo/redo with re-analysis', async () => {
    await useAppStore.getState().addExclusion({ x0: 70, y0: 80, x1: 50, y1: 60 });
    expect(useAppStore.getState().exclusions).toEqual([{ x0: 50, y0: 60, x1: 70, y1: 80 }]);
    expect(runAnalysisMock).toHaveBeenLastCalledWith({
      exclusions: [{ x0: 50, y0: 60, x1: 70, y1: 80 }],
    });

    useAppStore.getState().undo();
    expect(useAppStore.getState().exclusions).toEqual([]);
    await vi.waitFor(() =>
      expect(runAnalysisMock).toHaveBeenLastCalledWith({ exclusions: [] }),
    );

    useAppStore.getState().redo();
    expect(useAppStore.getState().exclusions).toEqual([{ x0: 50, y0: 60, x1: 70, y1: 80 }]);
  });

  it('ignores degenerate sub-millimetre exclusion drags', async () => {
    await useAppStore.getState().addExclusion({ x0: 10, y0: 10, x1: 10.4, y1: 12 });
    expect(useAppStore.getState().exclusions).toEqual([]);
    expect(runAnalysisMock).not.toHaveBeenCalled();
  });
});
