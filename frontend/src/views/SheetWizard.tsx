import { useEffect, useState } from 'react';
import { api, type SheetCorner, type SheetState } from '../lib/api';

const order: SheetCorner[] = ['bl', 'br', 'tl', 'tr'];
const directions = ['левому нижнему', 'правому нижнему', 'левому верхнему', 'правому верхнему'];
const coords: Record<SheetCorner, [number, number]> = {br:[190, 277], bl:[20,277], tl:[20,20], tr:[190,20]};
const button = 'rounded-lg border border-hairline bg-surface px-3 py-2 text-sm hover:bg-app disabled:opacity-40';

export function SheetWizard({connected, ready, reason, penCalibrated, onJogDone, onStateChange}: {connected: boolean; ready: boolean; reason?: string; penCalibrated: boolean; onJogDone?: () => Promise<void>; onStateChange?: (sheet: SheetState) => void}) {
  const [sheet, setSheet] = useState<SheetState | null>(null);
  const [step, setStep] = useState(1);
  const [chosen, setChosen] = useState<SheetCorner | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { void api.plotterSheet().then(result => {setSheet(result); onStateChange?.(result);}).catch(() => setError('Не удалось загрузить калибровку листа')); }, [connected, onStateChange]);
  const run = async (fn: () => Promise<SheetState>) => {
    setBusy(true); setError('');
    try { const result = await fn(); setSheet(result); onStateChange?.(result); } catch (e) { setError(e instanceof Error ? e.message : 'Ошибка калибровки'); }
    finally { setBusy(false); }
  };
  const draft = sheet?.draft;
  const next = draft ? order.find(name => !draft.corners[name]) : undefined;
  const current = chosen ?? next;
  const validDraft = !!draft?.session_valid && connected;
  const date = sheet?.saved ? new Date(sheet.saved.createdAt).toLocaleDateString('ru-RU') : '';
  return <section className="rounded-card border border-hairline bg-surface p-5 shadow-card" aria-label="Калибровка листа">
    <h2 className="text-lg font-semibold">Калибровка листа</h2>
    <p className="mt-2 text-xs text-secondary">{sheet?.saved ? `Калибровка: готова · лист ${sheet.saved.sheetWidthMm}×${sheet.saved.sheetHeightMm} · от ${date} · ${sheet.saved.port}` : 'Калибровка: не выполнена'}</p>
    {!ready && reason && <p className="mt-2 text-xs text-warning">{reason}</p>}
    {error && <p role="alert" className="mt-2 text-sm text-warning">{error}</p>}
    {!draft && <button className={`${button} mt-3`} disabled={!ready || busy} title={!ready ? 'Подключите плоттер и проверьте отчёт в миллиметрах' : ''} onClick={() => void run(api.plotterSheetStart)}>Калибровать лист</button>}
    {draft && <div className="mt-4 space-y-3">
      {!validDraft && <p className="text-warning">Подключение изменилось. Начните калибровку заново.</p>}
      {current ? <><p className="text-xs text-secondary">Угол {order.indexOf(current)+1} из 4</p><h3 className="text-lg font-semibold">Подведите перо к {directions[order.indexOf(current)]} углу листа</h3></> : <h3 className="text-lg font-semibold">Все углы отмечены</h3>}
      <svg viewBox="0 0 210 297" role="img" aria-label="Углы листа, верх дальше от оператора" className="mx-auto h-48 rounded border border-hairline bg-white">
        {order.map(c => <g key={c}><circle cx={coords[c][0]} cy={coords[c][1]} r="9" fill={draft.corners[c] ? '#22a06b' : 'white'} stroke={c === current ? '#2563eb' : '#94a3b8'} strokeWidth="3" className={c === current ? 'animate-pulse' : ''}/>{draft.corners[c] && <text x={coords[c][0]} y={coords[c][1]+4} textAnchor="middle" fill="white" fontSize="13">✓</text>}</g>)}
      </svg>
      <p className="text-xs text-warning">Во время калибровки действует отступ 1 мм от машинных границ. Перед печатью подтвердите левый нижний угол листа.</p>
      {!penCalibrated && <p className="text-xs text-warning">Для перемещения сначала выполните калибровку пера Z0/Z5.</p>}
      <label className="block text-xs">Шаг, мм <select className="rounded border border-hairline p-1" value={step} onChange={e => setStep(Number(e.target.value))}><option value={0.1}>0.1</option><option value={1}>1</option><option value={10}>10</option></select></label>
      <div className="flex gap-2">{([['↑',0,step],['↓',0,-step],['←',-step,0],['→',step,0]] as const).map(([v,x,y]) => <button className={button} key={v} disabled={!validDraft || !ready || !penCalibrated || busy} title={!penCalibrated ? 'Сначала калибруйте перо' : 'Перемещение в пределах проверенных границ'} aria-label={`Перемещение ${v}`} onClick={() => void run(async () => { const result = await api.plotterSheetJog(x,y); await onJogDone?.(); return result; })}>{v}</button>)}</div>
      {current && <button className={`${button} w-full`} disabled={!validDraft || !ready || busy} onClick={() => {if (window.confirm(current === 'bl' ? 'Перо поднято и находится у левого нижнего угла? Команда G92 установит здесь рабочий ноль XY.' : 'Подтвердите: перо поднято и находится у нужного угла.')) void run(async () => {const result = await api.plotterSheetCapture(current); setChosen(null); return result;});}}>{current === 'bl' ? 'Это левый нижний угол' : 'Запомнить угол'}</button>}
      <div className="flex flex-wrap gap-2">{order.filter(c => !!draft.corners[c]).map(c => <button key={c} className={button} disabled={!validDraft || busy} onClick={() => setChosen(c)}>Перезаписать {c.toUpperCase()}</button>)}</div>
      {draft.fit && <p className="text-xs">Поворот {draft.fit.angleDegrees.toFixed(1)}° · габариты {draft.fit.widthMm.toFixed(1)}×{draft.fit.heightMm.toFixed(1)} мм · {draft.fit.fits ? 'в пределах 300×300' : 'вне пределов'}</p>}
      {draft.errors.map(e => <p key={e} className="text-xs text-warning">{e}</p>)}
      {!next && <button className={button} disabled={!validDraft || !!draft.errors.length || busy} onClick={() => void run(api.plotterSheetFinish)}>Сохранить</button>}
      <button className={button} disabled={!ready || busy} onClick={() => {setChosen(null); void run(api.plotterSheetStart);}}>Начать заново</button>
    </div>}
    {sheet?.saved && <button className={`${button} mt-3`} disabled={busy} onClick={() => {if (window.confirm('Удалить калибровку листа?')) void run(api.plotterSheetReset);}}>Сбросить калибровку</button>}
  </section>;
}
