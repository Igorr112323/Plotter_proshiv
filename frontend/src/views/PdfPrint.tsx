import { useRef, useState, type MouseEvent } from 'react';
import { api, type PdfTrace } from '../lib/api';

const button = 'rounded-lg border border-hairline bg-surface px-3 py-2 text-xs hover:bg-app disabled:opacity-40';

export function PdfPrint({ disabled, canPrepare, onPrepared, onInvalidated }: {disabled: boolean; canPrepare: boolean; onPrepared: () => void; onInvalidated: () => void}) {
  const input = useRef<HTMLInputElement>(null);
  const imageRef = useRef<HTMLImageElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [pages, setPages] = useState<number[]>([]);
  const [selected, setSelected] = useState<number[]>([]);
  const [page, setPage] = useState(1);
  const [mode, setMode] = useState<'vector' | 'scan'>('vector');
  const [ink, setInk] = useState('');
  const [tolerance, setTolerance] = useState(0.2);
  const [trace, setTrace] = useState<PdfTrace | null>(null);
  const [reviewed, setReviewed] = useState(false);
  const [only, setOnly] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [pick, setPick] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const invalidate = () => { setTrace(null); setReviewed(false); onInvalidated(); };
  const act = async (work: () => Promise<void>) => { setBusy(true); setError(''); try { await work(); } catch (e) { setError(e instanceof Error ? e.message : 'Не удалось обработать PDF'); } finally { setBusy(false); } };
  const choose = (next: File | null) => { invalidate(); setFile(null); setPages([]); setSelected([]); if (!next) return; void act(async () => { const info = await api.plotterPdfInfo(next); const list = Array.from({length:info.pages}, (_, i) => i + 1); setFile(next); setPages(list); setSelected(list); setPage(1); }); };
  const sample = (e: MouseEvent<HTMLImageElement>) => {
    if (!pick || !imageRef.current) return;
    const img = imageRef.current; const rect = img.getBoundingClientRect(); const canvas = document.createElement('canvas'); canvas.width = img.naturalWidth; canvas.height = img.naturalHeight;
    const ctx = canvas.getContext('2d'); if (!ctx) return; ctx.drawImage(img,0,0);
    const x = Math.min(canvas.width - 1, Math.max(0, Math.floor((e.clientX-rect.left)*canvas.width/rect.width)));
    const y = Math.min(canvas.height - 1, Math.max(0, Math.floor((e.clientY-rect.top)*canvas.height/rect.height)));
    const color = Array.from(ctx.getImageData(x,y,1,1).data.slice(0,3), n => n.toString(16).padStart(2,'0')).join('');
    setInk(`#${color}`); setPick(false); invalidate();
  };
  return <div className="mt-4 border-t border-hairline pt-4">
    <button className={button} disabled={busy || disabled} onClick={() => input.current?.click()}>Писать как в PDF</button>
    <input ref={input} type="file" accept="application/pdf,.pdf" className="hidden" onChange={e => { choose(e.target.files?.[0] ?? null); e.target.value = ''; }}/>
    <p className="mt-2 text-xs text-warning">Только собственные или разрешённые материалы; не имитируйте подписи и не выдавайте печать за ручную работу.</p>
    {error && <p role="alert" className="mt-2 text-xs text-warning">{error}</p>}
    {file && <fieldset disabled={busy || disabled} className="mt-3 space-y-3 text-xs">
      <p>{file.name} · выбрано страниц: {selected.length}. Для каждой страницы отдельно просмотрите трассировку и подтвердите BL.</p>
      <div className="max-h-24 overflow-auto">{pages.map(n => <label key={n} className="mr-3 inline-flex gap-1"><input type="checkbox" checked={selected.includes(n)} onChange={e => {invalidate(); setSelected(s => {const next = e.target.checked ? [...s,n].sort((a,b)=>a-b) : s.filter(v=>v!==n); if (!next.includes(page) && next.length) setPage(next[0]); return next;});}}/> {n}</label>)}</div>
      <label>Страница <select value={page} onChange={e => { invalidate(); setPage(Number(e.target.value)); }} className="rounded border border-hairline p-1">{selected.map(n => <option value={n} key={n}>{n}</option>)}</select></label>{' '}
      <label>Обработка <select value={mode} onChange={e => {invalidate(); setMode(e.target.value as 'vector'|'scan');}} className="rounded border border-hairline p-1"><option value="vector">Векторные линии</option><option value="scan">Скан, 600 точек на дюйм</option></select></label>
      <p>Автоматический синий диапазон не отличает почерк от синей печати. Проверьте изображение целиком.</p>
      <div className="flex flex-wrap items-center gap-2"><button className={button} disabled={!trace || busy} onClick={() => {setOnly(false); setPick(true);}}>Выбрать цвет чернил</button><button className={button} onClick={() => {setInk(''); invalidate();}}>Автоматический синий</button><span>{ink || 'Автоматически'}</span><label>Допуск <input type="range" min="0" max="1" step="0.01" value={tolerance} onChange={e => {setTolerance(Number(e.target.value)); invalidate();}}/> {tolerance.toFixed(2)}</label></div>
      {pick && <p className="text-warning">Нажмите на цвет чернил на изображении страницы.</p>}
      <button className={button} disabled={busy || !selected.includes(page)} onClick={() => void act(async () => {invalidate(); setTrace(await api.plotterPdfTrace(file,page,mode,ink,tolerance));})}>Найти линии и показать превью</button>
      {trace && <>
        <p>Найдено линий: {trace.count} · страница {trace.width_mm.toFixed(1)} × {trace.height_mm.toFixed(1)} мм · без масштабирования</p><p className="text-warning">{trace.warning}</p>
        <label><input type="checkbox" checked={only} onChange={e=>setOnly(e.target.checked)}/> Показывать только трассировку</label>{' '}<label>Масштаб <input type="range" min="0.5" max="2" step="0.1" value={zoom} onChange={e=>setZoom(Number(e.target.value))}/></label>
        <div className="max-h-96 overflow-auto border border-hairline"><div className="relative bg-white" style={{width:`${Math.round(500*zoom)}px`, aspectRatio:`${trace.width_mm}/${trace.height_mm}`}}><img ref={imageRef} src={`data:image/png;base64,${trace.image}`} alt="Исходная страница PDF" onClick={sample} className={`absolute h-full w-full ${only ? 'opacity-0' : ''}`}/><svg viewBox={`0 0 ${trace.width_mm} ${trace.height_mm}`} className="pointer-events-none absolute h-full w-full">{trace.strokes.map((s,i)=><polyline key={i} points={s.map(p=>p.join(',')).join(' ')} fill="none" stroke="#e53e3e" strokeWidth="0.2"/>)}</svg></div></div>
        <label className="block"><input type="checkbox" checked={reviewed} onChange={e=>setReviewed(e.target.checked)}/> Я просмотрел эту страницу и подтверждаю трассировку</label>
        <button className={button} disabled={busy || disabled || !canPrepare || !reviewed || !trace.count} onClick={() => void act(async () => {await api.plotterPdfPrepare(trace.id); onPrepared();})}>Подготовить эту страницу к печати</button>
        {!trace.count && <p className="text-warning">Линии не найдены: печать невозможна. Измените цвет или допуск.</p>}
      </>}
    </fieldset>}
  </div>;
}
