import { useRef, useState } from 'react';
import { Download, FileUp, Loader2 } from 'lucide-react';
import { api } from '../../lib/api';
import type { WorksheetImportResult } from '../../lib/types';
import { useHandwritingStore } from '../../store/useHandwritingStore';

export function WorksheetStudio({ locked }: { locked: boolean }) {
  const [enhance, setEnhance] = useState(true);
  const [mode, setMode] = useState<'compact' | 'full'>('compact');
  const [name, setName] = useState('Мой почерк');
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<WorksheetImportResult | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const loadPacks = useHandwritingStore((s) => s.loadPacks);

  const choose = (incoming: FileList | File[]) => {
    const selected = Array.from(incoming);
    setResult(null);
    if (!selected.length || selected.length > 2 || selected.some((file) => !/\.(jpg|jpeg|png|pdf)$/i.test(file.name))) {
      setError('Выберите один или два файла JPG, PNG или PDF.');
      setFiles([]);
      return;
    }
    setError('');
    setFiles(selected);
  };
  const submit = async () => {
    if (!files.length || !name.trim()) {
      setError('Укажите название и выберите фото или скан бланка.');
      return;
    }
    setBusy(true);
    setError('');
    setResult(null);
    try {
      const next = await api.importHandwritingWorksheet(files, name.trim(), mode, enhance);
      setResult(next);
      await loadPacks(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось обработать бланк.');
    } finally {
      setBusy(false);
    }
  };
  const pdfUrl = `/api/handwriting/worksheet/pdf?${new URLSearchParams({ mode, title: name.trim() || 'Мой почерк' })}`;
  return (
    <section id="worksheet-studio" className="mt-3 border-t border-hairline pt-3" data-testid="worksheet-studio">
      <h4 className="text-[13px] font-semibold text-primary">Создать с бланка A4</h4>
      <p className="mt-1 text-[11px] text-secondary">1 · Выберите бланк и заполните его синей или чёрной ручкой.</p>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
        <select aria-label="Режим бланка" value={mode} onChange={(e) => { setMode(e.target.value as 'compact' | 'full'); setFiles([]); setResult(null); }} className="rounded-lg border border-hairline bg-surface px-2 py-1.5">
          <option value="compact">Быстрый · 1 лист</option>
          <option value="full">Полный · 2 листа, 4 варианта</option>
        </select>
        <a href={pdfUrl} download className="inline-flex items-center gap-1 rounded-lg border border-hairline px-2 py-1.5 text-accent"><Download size={13} /> Скачать PDF-бланк</a>
      </div>
      <p className="mt-3 text-[11px] text-secondary">2 · Укажите название и загрузите фото или скан целого листа с четырьмя маркерами.</p>
      <input aria-label="Название почерка с бланка" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} className="mt-2 w-full rounded-lg border border-hairline bg-surface px-2 py-1.5 text-xs" />
      <div role="button" tabIndex={locked || busy ? -1 : 0} aria-label="Выбрать фото или скан бланка"
        onClick={() => !locked && !busy && input.current?.click()}
        onKeyDown={(e) => { if (!locked && !busy && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); input.current?.click(); } }}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); if (!locked && !busy) choose(e.dataTransfer.files); }}
        className="mt-2 flex cursor-pointer items-center gap-2 rounded-lg border border-dashed border-hairline bg-app/40 px-3 py-3 text-xs text-secondary">
        <FileUp size={16} /> {files.length ? files.map((file) => file.name).join(', ') : 'Перетащите JPG, PNG или PDF либо нажмите'}
        <input ref={input} type="file" accept=".jpg,.jpeg,.png,.pdf" multiple className="hidden" onChange={(e) => { if (e.target.files) choose(e.target.files); e.target.value = ''; }} />
      </div>
      <label className="mt-2 flex items-center gap-2 text-xs text-secondary"><input type="checkbox" checked={enhance} disabled={busy} onChange={(e) => setEnhance(e.target.checked)} /> Улучшить качество снимков низкого разрешения</label>
      <button type="button" disabled={locked || busy || !files.length} onClick={() => void submit()} className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs text-white disabled:opacity-50">
        {busy && <Loader2 size={13} className="animate-spin" />} {busy ? 'Оцифровка клеток…' : '3 · Создать почерк'}
      </button>
      {error && <p role="alert" className="mt-2 text-xs text-danger">{error}</p>}
      {result && <div className="mt-3 text-xs text-secondary" aria-live="polite">
        <p className="font-medium text-primary">Готово: {result.extracted_chars} знаков · {result.total_variants} вариантов · кириллица {result.cyrillic_coverage_pct}%</p>
        {result.substituted?.length > 0 && <p className="mt-1">Подставлены из scan_student: {result.substituted.join(', ')}</p>}
        {result.missing_chars?.length > 0 && <p className="mt-1">Не найдены: {result.missing_chars.join(', ')}</p>}
        {result.warnings.map((warning) => <p key={warning} className="mt-1">{warning}</p>)}
        <div className="mt-2 overflow-hidden rounded-lg border border-hairline bg-white" dangerouslySetInnerHTML={{ __html: result.preview.svg }} />
      </div>}
    </section>
  );
}
