import { useEffect, useRef, useState } from 'react';
import { api, type PhotoMatch } from '../../lib/api';
import { useHandwritingStore } from '../../store/useHandwritingStore';

export function PhotoMatcherStudio({ locked }: { locked: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [match, setMatch] = useState<PhotoMatch | null>(null);
  const [name, setName] = useState('Манера по фото');
  const [base, setBase] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [cloneSvg, setCloneSvg] = useState('');
  const [preview, setPreview] = useState('');
  useEffect(() => { if (!file || file.type === 'application/pdf') { setPreview(''); return; } const url = URL.createObjectURL(file); setPreview(url); return () => URL.revokeObjectURL(url); }, [file]);
  const packs = useHandwritingStore((s) => s.packs);
  const select = useHandwritingStore((s) => s.selectProfile);
  const load = useHandwritingStore((s) => s.loadProfiles);
  const choose = (files: FileList | null) => {
    const next = files?.[0]; setMatch(null); setCloneSvg(''); setNotice('');
    if (!next || files?.length !== 1 || !/\.(jpg|jpeg|png|pdf)$/i.test(next.name)) { setError('Выберите один JPG, PNG или PDF.'); setFile(null); return; }
    setFile(next); setError('');
  };
  const perform = async (action: () => Promise<void>) => {
    setBusy(true); setError('');
    try { await action(); } catch (err) { setError(err instanceof Error ? err.message : 'Ошибка обработки фото'); }
    finally { setBusy(false); }
  };
  return <section className="mt-3 border-t border-hairline pt-3 text-xs">
    <h4 className="text-[13px] font-semibold text-primary">Найти по фото</h4>
    <p className="mt-1 text-secondary">Загрузите фото, скан или PDF старой работы. Оценка сходства не подтверждает личность.</p>
    <div role="button" tabIndex={0} aria-label="Выбрать фото почерка" onClick={() => input.current?.click()} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') input.current?.click(); }} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); choose(e.dataTransfer.files); }} className="mt-2 cursor-pointer rounded-lg border border-dashed border-hairline px-3 py-3 text-secondary">
      {file?.name ?? 'Перетащите JPG, PNG или PDF либо нажмите'}
      <input ref={input} type="file" accept=".jpg,.jpeg,.png,.pdf" className="hidden" onChange={(e) => { choose(e.target.files); e.target.value = ''; }} />
    </div>
    {preview && <img src={preview} alt="Загруженный образец" className="mt-2 max-h-36 max-w-full rounded-lg object-contain" />}
    <button disabled={!file || busy} className="mt-2 rounded-lg bg-accent px-3 py-1.5 text-white disabled:opacity-50" onClick={() => void perform(async () => { if (file) setMatch(await api.matchPhoto(file)); })}>{busy ? 'Обработка…' : 'Найти совпадения'}</button>
    {error && <p role="alert" className="mt-2 text-danger">{error}</p>}{notice && <p className="mt-2 text-secondary">{notice}</p>}
    {match && <div className="mt-3 space-y-2">
      <p>Наклон {match.features.slant_deg.toFixed(1)}° · высота {match.features.x_height_px.toFixed(1)} px · пропорции {match.features.aspect_ratio.toFixed(2)} · ритм {match.features.spacing_ratio.toFixed(2)}</p>
      {match.warnings.map((w) => <p key={w} className="text-secondary">{w}</p>)}
      {match.candidates.map((c) => <div key={c.profile_id} className="rounded-lg border border-hairline p-2"><b>{c.name} · {c.confidence_pct}%</b><span className="ml-2 text-secondary">{c.status === 'unknown' ? 'Слабое сходство' : 'Возможное совпадение'}</span><p className="text-secondary">{c.explanation}</p><div className="overflow-hidden bg-white" dangerouslySetInnerHTML={{ __html: c.preview_svg }} /><button disabled={busy || locked} className="text-accent disabled:opacity-50" onClick={() => void perform(async () => { await api.selectPhotoReuse(c.profile_id); await select(c.profile_id); setNotice('Повтор по запросу'); })}>Использовать этот почерк</button></div>)}
    </div>}
    <div className="mt-3 rounded-lg border border-hairline p-2"><b>Клонировать манеру в новый профиль</b><p className="mt-1 text-secondary">Формы букв берутся из базы; точный почерк можно создать <a className="text-accent" href="#worksheet-studio">с бланка A4</a>.</p>
      <input aria-label="Название клона" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} className="mt-2 w-full rounded-lg border border-hairline bg-surface px-2 py-1.5" />
      <select aria-label="База клона" value={base} onChange={(e) => setBase(e.target.value)} className="mt-2 w-full rounded-lg border border-hairline bg-surface px-2 py-1.5"><option value="">Стандартная база · библиотека {packs.length} / 30</option>{packs.map((p) => <option key={p.info.pack_id} value={p.info.pack_id}>{p.info.name_ru}</option>)}</select>
      <button disabled={!file || !name.trim() || busy} className="mt-2 text-accent disabled:opacity-50" onClick={() => void perform(async () => { if (!file) return; const r = await api.clonePhoto(file, name, base); setCloneSvg(r.preview_svg); setNotice(r.warnings.join(' ')); await load(); })}>Создать профиль</button>
      {cloneSvg && <div className="mt-2 bg-white" dangerouslySetInnerHTML={{ __html: cloneSvg }} />}
    </div>
  </section>;
}
