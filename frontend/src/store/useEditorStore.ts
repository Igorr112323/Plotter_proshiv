import { create } from 'zustand';
import { createDocument, createHistory, type EditorDocument, type EditorHistory } from '../lib/editor/model';

type EditorStore = {
  history: EditorHistory;
  setHistory: (update: EditorHistory | ((history: EditorHistory) => EditorHistory)) => void;
  loadDocument: (document: EditorDocument | null) => void;
};
export const useEditorStore = create<EditorStore>((set) => ({
  history: createHistory(createDocument('a4-page')),
  setHistory: (update) => set((state) => ({ history: typeof update === 'function' ? update(state.history) : update })),
  loadDocument: (document) => set({ history: createHistory(document ?? createDocument('a4-page')) }),
}));
