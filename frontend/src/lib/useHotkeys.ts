import { useEffect } from 'react';
import { useAppStore } from '../store/useAppStore';

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target.tagName === 'INPUT' ||
    target.tagName === 'TEXTAREA' ||
    target.tagName === 'SELECT' ||
    target.isContentEditable
  );
}

export function useHotkeys(): void {
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const store = useAppStore.getState();
      const mod = e.ctrlKey || e.metaKey;

      if (mod && e.key.toLowerCase() === 's') {
        e.preventDefault();
        if (!store.exporting) void store.saveProjectFile();
        return;
      }

      if (isEditableTarget(e.target) || store.settingsOpen || store.overlayOpen) return;

      if (mod && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        if (e.shiftKey) store.redo();
        else store.undo();
        return;
      }
      if (mod && e.key.toLowerCase() === 'y') {
        e.preventDefault();
        store.redo();
        return;
      }

      if (store.activeTab === 'editor') {
        if (mod && (e.key === '=' || e.key === '+')) {
          e.preventDefault();
          store.setZoom(store.zoom * 1.15);
          return;
        }
        if (mod && e.key === '-') {
          e.preventDefault();
          store.setZoom(store.zoom / 1.15);
          return;
        }
        if (mod && e.key === '0') {
          e.preventDefault();
          store.requestFit();
          return;
        }

        if ((e.key === ' ' || e.key === 'Tab') && store.filled) {
          e.preventDefault();
          if (!e.repeat) store.setHoldingOriginal(true);
          return;
        }

        if (!mod && !e.altKey) {
          const key = e.key.toLowerCase();
          if (key === 'v' || key === 'м') store.setActiveTool('select');
          else if (key === 'a' || key === 'ф') store.setActiveTool('arrow');
          else if (key === 'h' || key === 'р') store.setActiveTool('pan');
          else if (key === 'e' || key === 'у') store.setActiveTool('exclude');
          else if (e.key === 'Escape') {
            store.setActiveTool('select');
            store.setWipeEnabled(false);
          }
        }
      }
    };

    const onKeyUp = (e: KeyboardEvent) => {
      if (e.key === ' ' || e.key === 'Tab') {
        useAppStore.getState().setHoldingOriginal(false);
      }
    };

    const onBlur = () => useAppStore.getState().setHoldingOriginal(false);

    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('keyup', onKeyUp);
    window.addEventListener('blur', onBlur);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('keyup', onKeyUp);
      window.removeEventListener('blur', onBlur);
    };
  }, []);
}
