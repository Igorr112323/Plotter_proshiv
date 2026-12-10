import { create } from 'zustand';
import { persist } from 'zustand/middleware';

type WritingMode = { continuous: boolean; setContinuous: (value: boolean) => void };
export const useWritingModeStore = create<WritingMode>()(persist(
  set => ({ continuous: false, setContinuous: value => set({continuous:value}) }),
  {name: 'inkflow-writing-mode'},
));
