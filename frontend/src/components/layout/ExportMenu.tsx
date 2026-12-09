import { useEffect, useRef } from 'react';
import { AlertTriangle, FileArchive, FileCode2, Loader2, ShieldAlert } from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import { usePipelineStore } from '../../store/usePipelineStore';
import { useHandwritingStore } from '../../store/useHandwritingStore';
import { useEditorStore } from '../../store/useEditorStore';
import { api } from '../../lib/api';

export function ExportMenu() {
  const open = useAppStore((s) => s.exportMenuOpen);
  const setOpen = useAppStore((s) => s.setExportMenuOpen);
  const exporting = useAppStore((s) => s.exporting);
  const saveProject = useAppStore((s) => s.saveProjectFile);
  const exportSvg = useAppStore((s) => s.exportSvg);
  const analysis = useAppStore((s) => s.analysis);
  const pipelinePage = usePipelineStore((s) => s.page);
  const demoEnabled = useHandwritingStore((s) => s.state?.demo_enabled ?? false);
  const pipelineWarnings =
    pipelinePage && !demoEnabled
      ? pipelinePage.blocks.filter((b) => b.overflow_warning || b.collision_warning).length
      : 0;

  const handleExportSvg = async (safeZone: boolean) => {
    if (analysis && !demoEnabled) {
      await usePipelineStore
        .getState()
        .ensurePage(useAppStore.getState().activePage, { autoOcr: false });
    }
    await exportSvg(safeZone);
  };
  const handleProjectExport = async (format: 'png' | 'pdf' | 'commands') => {
    try {
      if (analysis && !demoEnabled) await usePipelineStore.getState().ensurePage(useAppStore.getState().activePage, { autoOcr: false });
      await api.exportProjectPage(useEditorStore.getState().history.present, useAppStore.getState().activePage, format);
      useAppStore.getState().pushToast('Экспорт завершён', 'success');
    } catch (err) {
      useAppStore.getState().pushToast(err instanceof Error ? err.message : 'Ошибка экспорта', 'error');
    }
  };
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
        onClick={() => void handleExportSvg(false)}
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
        onClick={() => void handleExportSvg(true)}
        className="flex w-full items-start gap-3 rounded-control px-2.5 py-2 text-left transition-colors hover:bg-[var(--bg-hover)] disabled:opacity-50"
      >
        <ShieldAlert size={17} strokeWidth={1.65} className="mt-0.5 shrink-0 text-warning" />
        <span>
          <span className="block text-[13px] font-medium text-primary">SVG с зоной клипсы</span>
          <span className="block text-[11.5px] leading-snug text-secondary">Добавляет контур безопасной области</span>
        </span>
      </button>
      {(['png', 'pdf', 'commands'] as const).map(format => (
        <button key={format} type="button" disabled={exporting} onClick={() => void handleProjectExport(format)}
          className="block w-full rounded-control px-2.5 py-2 text-left text-[13px] hover:bg-[var(--bg-hover)] disabled:opacity-50">
          {format === 'png' ? 'Проект PNG · 300 dpi' : format === 'pdf' ? 'Проект PDF · вектор' : 'Команды пера · JSON'}
          <span className="block text-[11px] text-secondary">{format === 'commands' ? 'Траектории без подложки; не драйвер' : 'Подложка, почерк и объекты холста'}</span>
        </button>
      ))}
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
          <span className="block text-[11.5px] leading-snug text-secondary">Архив с документами и объектами холста</span>
        </span>
      </button>
      {pipelineWarnings > 0 && (
        <div data-testid="export-pipeline-warning" className="mx-1 mb-1 flex items-start gap-1.5 rounded-[8px] border border-warning/30 bg-warning/10 px-2.5 py-1.5 text-[11px] leading-snug text-warning">
          <AlertTriangle size={13} strokeWidth={1.9} className="mt-px shrink-0" />
          <span>
            {pipelineWarnings} блок. с предупреждением (переполнение/касание). Проверьте «Вычитку и
            OCR» перед печатью.
          </span>
        </div>
      )}
      <div className="mt-1 px-2.5 pb-1.5 pt-1 text-[11px] leading-snug text-secondary">
        G-code, HPGL и PDF поверх бланка появятся вместе с оптимизатором маршрута на Этапе 7.
      </div>
    </div>
  );
}
