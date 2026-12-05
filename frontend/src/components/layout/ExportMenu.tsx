import { useEffect, useRef } from 'react';
import { FileArchive, FileCode2, Loader2, ShieldAlert } from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';

export function ExportMenu() {
  const open = useAppStore((s) => s.exportMenuOpen);
  const setOpen = useAppStore((s) => s.setExportMenuOpen);
  const exporting = useAppStore((s) => s.exporting);
  const saveProject = useAppStore((s) => s.saveProjectFile);
  const exportSvg = useAppStore((s) => s.exportSvg);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    window.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey);
    };
  }, [open, setOpen]);

  if (!open) return null;

  return (
    <div
      ref={ref}
      className="animate-fade-up absolute right-0 top-[42px] z-40 w-[288px] rounded-[14px] border border-hairline glass p-1.5 shadow-popover"
    >
      <div className="px-2.5 pb-1.5 pt-1.5">
        <p className="text-[11px] font-semibold uppercase tracking-[0.05em] text-secondary">Экспорт</p>
      </div>
      <button
        type="button"
        disabled={exporting}
        onClick={() => void exportSvg(false)}
        className="flex w-full items-start gap-3 rounded-control px-2.5 py-2 text-left transition-colors hover:bg-[var(--bg-hover)] disabled:opacity-50"
      >
        <FileCode2 size={17} strokeWidth={1.65} className="mt-0.5 shrink-0 text-accent" />
        <span>
          <span className="block text-[13px] font-medium text-primary">Однолинейный SVG (мм)</span>
          <span className="block text-[11.5px] leading-snug text-secondary">Лист в реальном масштабе 210 × 297 мм</span>
        </span>
      </button>
      <button
        type="button"
        disabled={exporting}
        onClick={() => void exportSvg(true)}
        className="flex w-full items-start gap-3 rounded-control px-2.5 py-2 text-left transition-colors hover:bg-[var(--bg-hover)] disabled:opacity-50"
      >
        <ShieldAlert size={17} strokeWidth={1.65} className="mt-0.5 shrink-0 text-warning" />
        <span>
          <span className="block text-[13px] font-medium text-primary">SVG с зоной клипсы</span>
          <span className="block text-[11.5px] leading-snug text-secondary">Добавляет контур безопасной области</span>
        </span>
      </button>
      <div className="my-1 h-px bg-hairline" />
      <button
        type="button"
        disabled={exporting}
        onClick={() => void saveProject()}
        className="flex w-full items-start gap-3 rounded-control px-2.5 py-2 text-left transition-colors hover:bg-[var(--bg-hover)] disabled:opacity-50"
      >
        {exporting ? (
          <Loader2 size={17} strokeWidth={1.65} className="animate-spin-slow mt-0.5 shrink-0 text-accent" />
        ) : (
          <FileArchive size={17} strokeWidth={1.65} className="mt-0.5 shrink-0 text-primary" />
        )}
        <span>
          <span className="block text-[13px] font-medium text-primary">Сохранить проект (.inkflow)</span>
          <span className="block text-[11.5px] leading-snug text-secondary">ZIP с manifest, настройками и PDF</span>
        </span>
      </button>
      <div className="mt-1 px-2.5 pb-1.5 pt-1 text-[11px] leading-snug text-secondary">
        G-code, HPGL и PDF поверх бланка появятся вместе с оптимизатором маршрута на Этапе 7.
      </div>
    </div>
  );
}
