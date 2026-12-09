import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useAppStore } from './useAppStore';
import { useEditorStore } from './useEditorStore';
import { api } from '../lib/api';

vi.mock('../lib/api', () => ({
  ApiError: class ApiError extends Error {},
  api: {
    updateSettings: vi.fn().mockResolvedValue({}),
    downloadProject: vi.fn().mockResolvedValue(undefined),
    health: vi.fn(),
    getSettings: vi.fn(),
    getCurrentDocuments: vi.fn(),
  },
}));

describe('useAppStore undo/redo & tools', () => {
  beforeEach(() => {
    useAppStore.setState({
      strokes: [],
      past: [],
      future: [],
      activeTab: 'editor',
      activeTool: 'select',
    });
  });

  it('supports undo/redo for drawn strokes', () => {
    const store = useAppStore.getState();
    store.addStroke(0, [
      [10, 30],
      [40, 50],
    ]);
    expect(useAppStore.getState().strokes).toHaveLength(1);
    expect(useAppStore.getState().past).toHaveLength(1);

    useAppStore.getState().undo();
    expect(useAppStore.getState().strokes).toHaveLength(0);
    expect(useAppStore.getState().future).toHaveLength(1);

    useAppStore.getState().redo();
    expect(useAppStore.getState().strokes).toHaveLength(1);
    expect(useAppStore.getState().future).toHaveLength(0);
  });

  it('coalesces slider drags into one history entry', () => {
    const s = useAppStore.getState();
    const initialClip = s.settings.clip_top_mm;
    s.beginTransient();
    s.patchSettings({ clip_top_mm: 21 }, { history: false, persist: false });
    s.patchSettings({ clip_top_mm: 22.5 }, { history: false, persist: false });
    expect(useAppStore.getState().past).toHaveLength(1);
    useAppStore.getState().undo();
    expect(useAppStore.getState().settings.clip_top_mm).toBe(initialClip);
  });

  it('передаёт редактор в сохранение проекта', async () => {
    useEditorStore.getState().loadDocument({ pages: [{ id:'a4-page', name:'Лист', guides:[50], layers:[] }], activePageId:'a4-page' });
    await useAppStore.getState().saveProjectFile();
    expect(api.downloadProject).toHaveBeenCalledWith(expect.any(String), expect.objectContaining({ pages: [expect.objectContaining({ guides: [50] })] }));
  });

  it('clamps zoom between 25% and 400%', () => {
    useAppStore.getState().setZoom(0.01);
    expect(useAppStore.getState().zoom).toBe(0.25);
    useAppStore.getState().setZoom(99);
    expect(useAppStore.getState().zoom).toBe(4);
  });
});
