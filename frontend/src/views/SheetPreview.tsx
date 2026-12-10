import { useState } from 'react';
import { api } from '../lib/api';
import type { EditorDocument } from '../lib/editor/model';
import { useEditorStore } from '../store/useEditorStore';
import { useWritingModeStore } from '../store/useWritingModeStore';

type Preview = {document: EditorDocument; continuous: boolean; strokes: number[][][]};
export function SheetPreview() {
  const continuous = useWritingModeStore(s => s.continuous);
  const editor = useEditorStore(s => s.history.present);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const current = preview?.document === editor && preview.continuous === continuous ? preview : null;
  return <section className="rounded-card border border-hairline bg-surface p-5 shadow-card">
    <h2 className="text-lg font-semibold">Предпросмотр страницы A4</h2>
    <p className="mt-2 text-xs text-warning">Это только офлайн-превью; соответствие физическому листу не проверено.</p>
    {error && <p role="alert" className="mt-2 text-xs text-warning">{error}</p>}
    <button className="mt-3 rounded-lg border border-hairline px-3 py-2 text-sm disabled:opacity-40" disabled={busy} onClick={() => {
      setBusy(true); setError(''); const doc = editor;
      void api.plotterSheetPreview(doc, continuous).then(result => setPreview({document:doc, continuous, strokes:result.strokes})).catch(e => {setPreview(null); setError(e instanceof Error ? e.message : 'Ошибка предпросмотра');}).finally(() => setBusy(false));
    }}>Обновить предпросмотр</button>
    {preview && !current && <p className="mt-2 text-xs text-warning">Страница изменилась — обновите предпросмотр.</p>}
    <svg viewBox="0 0 210 297" role="img" aria-label="Предпросмотр страницы A4" className="mx-auto mt-4 h-72 rounded border border-hairline bg-white">
      {current?.strokes.map((stroke, index) => <polyline key={index} points={stroke.map(p => p.join(',')).join(' ')} fill="none" stroke="#28429C" strokeWidth="0.225" strokeOpacity="0.88" strokeLinecap="round" strokeLinejoin="round" />)}
      {[[3,3], [207,3], [3,294], [207,294]].map(([x,y]) => <circle key={`${x}-${y}`} cx={x} cy={y} r="1.5" fill="#94a3b8" />)}
    </svg>
  </section>;
}
