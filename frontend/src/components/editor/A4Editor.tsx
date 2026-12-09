import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../../lib/api';
import { deleteLayer, moveLayer, moveVertex, redo, reorderLayer, resizeLine, resizeText, snapBaseline, transact, undo, type EditorDocument, type EditorLayer, type TextLayer } from '../../lib/editor/model';
import type { PointMm } from '../../lib/types';
import { useEditorStore } from '../../store/useEditorStore';
import { useAppStore } from '../../store/useAppStore';
import { useHandwritingStore } from '../../store/useHandwritingStore';

const pen = { stroke: '#28429C', strokeWidth: .225, opacity: .88, fill: 'none', strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };
const id = () => crypto.randomUUID();
const inputClass = 'w-full rounded-lg border border-hairline bg-surface px-2 py-1.5 text-xs';
const buttonClass = 'rounded-lg border border-hairline bg-surface px-2 py-1.5 text-xs hover:bg-app disabled:opacity-40';

function HandText({ layer }: { layer: TextLayer }) {
  const [strokes, setStrokes] = useState<PointMm[][]>([]);
  const [problem, setProblem] = useState('');
  useEffect(() => {
    let current = true;
    if (!layer.profileId || !layer.text) { setStrokes([]); setProblem('Выберите почерк'); return; }
    const timer = setTimeout(() => {
      api.renderHandwritingText({ profile_id: layer.profileId, text: layer.text, x_mm: 0, baseline_y_mm: 6,
        max_width_mm: Math.max(11, layer.width), max_lines: 20, line_pitch_mm: layer.linePitch ?? 5.69,
        style_override: { x_height_mm: layer.xHeight, letter_spacing: layer.letterSpacing ?? .14, word_spacing: layer.wordSpacing ?? .85 }, pen_width_mm: .225, ink_color: '#28429C', ink_opacity: .88 })
        .then((result) => { if (current) { setStrokes(result.strokes_mm.map((stroke, index) => {
        const line = result.lines?.find(item => item.stroke_indices.includes(index));
        const free = line ? Math.max(0, layer.width - (line.x1_mm - line.x0_mm)) : 0;
        const shift = layer.align === 'center' ? free / 2 : layer.align === 'right' ? free : 0;
        return stroke.map(([x,y]) => [x + shift, y] as PointMm);
      })); setProblem(result.missing_chars.length ? `Не найдены: ${result.missing_chars.join(', ')}` : result.truncated ? 'Текст не поместился' : ''); } })
        .catch(() => { if (current) { setStrokes([]); setProblem('Не удалось отрисовать текст'); } });
    }, 200);
    return () => { current = false; clearTimeout(timer); };
  }, [layer.text, layer.profileId, layer.width, layer.xHeight, layer.linePitch, layer.letterSpacing, layer.wordSpacing, layer.align]);
  return <g transform={`translate(${layer.x} ${layer.baseline - 6})`}>
    {strokes.map((points, i) => <polyline key={i} points={points.map(p => p.join(',')).join(' ')} {...pen} />)}
    {problem && <text x="0" y="4" fontSize="2.5" fill="#ae534c">{problem}</text>}
  </g>;
}

export function A4Editor() {
  const history = useEditorStore(s => s.history);
  const setHistory = useEditorStore(s => s.setHistory);
  const [selected, setSelected] = useState<string | null>(null);
  const [zoom, setZoom] = useState(1);
  const [grid, setGrid] = useState(false);
  const [snap, setSnap] = useState(true);
  const [offset, setOffset] = useState(0);
  const [guide, setGuide] = useState('50');
  const [opacity, setOpacity] = useState(.75);
  const [highlight, setHighlight] = useState<number | null>(null);
  const [message, setMessage] = useState('');
  const [drawing, setDrawing] = useState(false);
  const [draftPoints, setDraftPoints] = useState<{x: number; y: number}[]>([]);
  const svg = useRef<SVGSVGElement>(null);
  const viewport = useRef<HTMLElement>(null);
  const pan = useRef<{ x: number; y: number; left: number; top: number } | null>(null);
  const drag = useRef<{ id: string; x: number; y: number; dx: number; dy: number; kind: 'move' | 'vertex' | 'resize'; index?: number } | null>(null);
  const page = history.present.pages[0];
  const layer = page.layers.find(l => l.id === selected);
  const blank = useAppStore(s => s.blank);
  const filled = useAppStore(s => s.filled);
  const pageIndex = useAppStore(s => s.activePage);
  const runAnalysis = useAppStore(s => s.runAnalysis);
  const analyzing = useAppStore(s => s.analyzing);
  const analysis = useAppStore(s => s.analysis);
  const profiles = useHandwritingStore(s => s.profiles);
  const loadProfiles = useHandwritingStore(s => s.loadProfiles);
  const background = (blank ?? filled)?.pages[pageIndex]?.preview_url;
  const detected = (analysis?.pages[pageIndex]?.lines ?? []).filter(l => !l.is_table_border).map(l => l.y_bottom_mm);
  const guides = [...page.guides, ...detected];
  useEffect(() => { void loadProfiles(); }, [loadProfiles]);
  const change = useCallback((fn: (d: EditorDocument) => void) => setHistory(h => transact(h, fn)), [setHistory]);
  const mutate = (fn: (l: EditorLayer) => void) => change(d => { const target = d.pages[0].layers.find(l => l.id === selected); if (target && !target.locked) fn(target); });
  const addText = () => { const key = id(); change(d => d.pages[0].layers.push({ id: key, type: 'text', name: 'Текст', visible: true, locked: false, x: 20, baseline: 50, width: 80, text: 'Введите текст', profileId: '', xHeight: 1.9, ascender: 1, descender: .8 })); setSelected(key); };
  const addLine = () => { const key = id(); change(d => d.pages[0].layers.push({ id: key, type: 'line', name: 'Линия', visible: true, locked: false, points: [{ x: 30, y: 65 }, { x: 85, y: 65 }], arrow: false })); setSelected(key); };
  const finishPolyline = () => {
    if (draftPoints.length >= 2) { const key = id(); const points = draftPoints; change(d => d.pages[0].layers.push({ id: key, type: 'line', name: 'Полилиния', visible: true, locked: false, points, arrow: false })); setSelected(key); }
    setDraftPoints([]); setDrawing(false);
  };
  const remove = () => { if (selected) change(d => deleteLayer(d, d.pages[0].id, selected)); };
  const duplicate = () => { if (!layer || layer.locked) return; const next = structuredClone(layer); next.id = id(); next.name += ' — копия'; if (next.type === 'text') { next.x += 3; next.baseline += 3; } else next.points = next.points.map(p => ({ x: p.x + 3, y: p.y + 3 })); change(d => d.pages[0].layers.push(next)); setSelected(next.id); };
  const position = (event: React.PointerEvent<SVGElement>) => { const point = svg.current?.createSVGPoint(); const matrix = svg.current?.getScreenCTM(); if (!point || !matrix) return null; point.x = event.clientX; point.y = event.clientY; const p = point.matrixTransform(matrix.inverse()); return { x: p.x, y: p.y }; };
  const chooseProfile = async (profileId: string) => {
    if (!profileId) { mutate(l => { if (l.type === 'text') l.profileId = ''; }); return; }
    try { await api.selectPhotoReuse(profileId); mutate(l => { if (l.type === 'text') l.profileId = profileId; }); setMessage('Профиль использован по запросу.'); }
    catch (err) { setMessage(err instanceof Error ? err.message : 'Не удалось выбрать профиль'); }
  };
  return <div className="flex h-full min-h-0 flex-col bg-app text-primary" onKeyDownCapture={(e) => {
    if (e.target instanceof HTMLElement && ['INPUT','TEXTAREA','SELECT'].includes(e.target.tagName)) return;
    const mod = e.ctrlKey || e.metaKey;
    if (e.key === 'Escape' && drawing) { e.preventDefault(); e.stopPropagation(); finishPolyline(); }
    else if (mod && e.key.toLowerCase() === 'z') { e.preventDefault(); e.stopPropagation(); setHistory(h => e.shiftKey ? redo(h) : undo(h)); }
    else if (mod && e.key.toLowerCase() === 'd') { e.preventDefault(); e.stopPropagation(); duplicate(); }
    else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); e.stopPropagation(); remove(); }
    else if (selected && ['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key)) { e.preventDefault(); e.stopPropagation(); const step = e.shiftKey ? 1 : .1; change(d => moveLayer(d, d.pages[0].id, selected, e.key === 'ArrowLeft' ? -step : e.key === 'ArrowRight' ? step : 0, e.key === 'ArrowUp' ? -step : e.key === 'ArrowDown' ? step : 0)); }
  }}>
    <div className="flex flex-wrap items-center gap-2 border-b border-hairline bg-surface px-3 py-2">
      <strong className="mr-2 text-xs">Холст A4 · предварительная версия</strong>
      <button className={buttonClass} onClick={addText}>+ Текст</button><button className={buttonClass} onClick={addLine}>+ Линия</button><button className={buttonClass} onClick={() => { setDrawing(true); setDraftPoints([]); setSelected(null); }}>+ Полилиния</button><button className={buttonClass} disabled={analyzing || !background} onClick={() => void runAnalysis({openEditor: false})}>{analyzing ? 'Анализ…' : 'Анализировать подложку'}</button>
      <button className={buttonClass} disabled={!history.past.length} onClick={() => setHistory(undo)}>Отменить ({history.past.length})</button><button className={buttonClass} disabled={!history.future.length} onClick={() => setHistory(redo)}>Повторить</button>
      <button className={buttonClass} onClick={() => setZoom(z => Math.max(.4, z / 1.2))}>−</button><span className="text-xs">{Math.round(zoom * 100)}%</span><button className={buttonClass} onClick={() => setZoom(z => Math.min(3, z * 1.2))}>+</button><button className={buttonClass} onClick={() => setZoom(Math.max(.4, Math.min(3, ((viewport.current?.clientWidth ?? 744) - 64) / 680)))}>По ширине</button>
      {(['png', 'pdf', 'jsonl'] as const).map(format => <button key={format} className={buttonClass} onClick={() => void api.exportEditor(history.present, format).catch(err => setMessage(err instanceof Error ? err.message : 'Ошибка экспорта'))}>Экспорт холста {format.toUpperCase()}</button>)}
      <label className="text-xs"><input type="checkbox" checked={grid} onChange={e => setGrid(e.target.checked)} /> Сетка 1 мм</label>
      <label className="text-xs"><input type="checkbox" checked={snap} onChange={e => setSnap(e.target.checked)} /> Прижать к линии</label>
    </div>
    <p className="border-b border-hairline bg-surface px-3 py-1 text-[11px] text-secondary">Объекты холста сохраняются в проект. Экспорт холста отдельно от основного листа: без подложки и команд плоттера; обычный экспорт их не включает. Выбор профиля фиксируется как повтор по запросу.</p>
    <div className="flex min-h-0 flex-1">
      <aside className="w-52 shrink-0 overflow-auto border-r border-hairline bg-surface p-3"><h3 className="text-sm font-semibold">Слои</h3><p className="mt-1 text-[11px] text-secondary">Перетащите слой для изменения порядка</p>
        {[...page.layers].reverse().map((l) => <div key={l.id} draggable onDragStart={e => e.dataTransfer.setData('text/plain',l.id)} onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); const source = e.dataTransfer.getData('text/plain'); change(d => reorderLayer(d, d.pages[0].id, source, d.pages[0].layers.findIndex(v => v.id === l.id))); }} className={`mt-2 flex items-center gap-1 rounded-lg border p-1 ${selected === l.id ? 'border-accent' : 'border-hairline'}`}>
          <button className="min-w-0 flex-1 truncate text-left text-xs" onClick={() => setSelected(l.id)}>{l.name}</button><button aria-label={`${l.visible ? 'Скрыть' : 'Показать'} ${l.name}`} onClick={() => change(d => { const v = d.pages[0].layers.find(a => a.id === l.id); if (v) v.visible = !v.visible; })}>{l.visible ? '◉' : '○'}</button><button aria-label={`${l.locked ? 'Разблокировать' : 'Заблокировать'} ${l.name}`} onClick={() => change(d => { const v = d.pages[0].layers.find(a => a.id === l.id); if (v) v.locked = !v.locked; })}>{l.locked ? '🔒' : '🔓'}</button>
        </div>)}<div className="mt-3 flex gap-1"><button className={buttonClass} onClick={duplicate} disabled={!layer || layer.locked}>Дублировать</button><button className={buttonClass} onClick={remove} disabled={!layer || layer.locked}>Удалить</button></div>
        <div className="mt-4 border-t border-hairline pt-3 text-xs"><label>Направляющая, мм<input className={inputClass} type="number" value={guide} min="0" max="297" onChange={e => setGuide(e.target.value)} /></label><button className={`${buttonClass} mt-1`} onClick={() => { const n = Number(guide); if (Number.isFinite(n) && n >= 0 && n <= 297) change(d => d.pages[0].guides.push(n)); }}>Добавить</button><p className="mt-2 text-secondary">Автолиний: {detected.length} · ручных: {page.guides.length}</p><button className="mt-1 text-accent" onClick={() => change(d => { d.pages[0].guides = []; })}>Очистить ручные</button></div>
      </aside>
      <main ref={viewport} className="min-w-0 flex-1 overflow-auto bg-canvas p-8" tabIndex={0} aria-label="Холст редактора" onWheel={e => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); setZoom(z => Math.min(3, Math.max(.4, z * Math.exp(-e.deltaY * .001)))); } }} onPointerDown={e => { if (e.button !== 1) return; e.preventDefault(); pan.current = { x: e.clientX, y: e.clientY, left: e.currentTarget.scrollLeft, top: e.currentTarget.scrollTop }; e.currentTarget.setPointerCapture(e.pointerId); }} onPointerMove={e => { const p = pan.current; if (p) { e.currentTarget.scrollLeft = p.left - (e.clientX - p.x); e.currentTarget.scrollTop = p.top - (e.clientY - p.y); } }} onPointerUp={() => { pan.current = null; }} onPointerCancel={() => { pan.current = null; }}>
        <svg ref={svg} viewBox="0 0 210 297" onClick={e => { if (!drawing || e.detail > 1) return; const p = position(e as unknown as React.PointerEvent<SVGElement>); if (p) setDraftPoints(v => [...v, p]); }} onDoubleClick={e => { if (drawing) { e.preventDefault(); finishPolyline(); } }} width={`${Math.round(680*zoom)}px`} className="mx-auto block max-w-none bg-white shadow-sheet" style={{ touchAction: 'none' }} onPointerMove={e => { if (!drag.current) return; const p=position(e); if (p) { drag.current.dx=p.x-drag.current.x; drag.current.dy=p.y-drag.current.y; } }} onPointerUp={e => { const active=drag.current; drag.current=null; if (!active) return; const found=page.layers.find(l => l.id===active.id); if (!found) return; if (active.kind === 'vertex' && found.type === 'line') { change(d => { const item=d.pages[0].layers.find(v => v.id===active.id); if (item?.type === 'line') moveVertex(item, active.index ?? 0, { x: active.x + active.dx, y: active.y + active.dy }); }); return; } if (active.kind === 'resize') { change(d => { const item=d.pages[0].layers.find(v => v.id===active.id); if (item?.type === 'text') resizeText(item, item.width + active.dx, e.shiftKey); else if (item?.type === 'line') resizeLine(item, { x: active.x + active.dx, y: active.y + active.dy }, e.shiftKey); }); return; } let dy=active.dy; if (found.type==='text') { const result=snapBaseline(found.baseline+dy, guides, snap, 1, offset); dy=result.baseline-found.baseline; setHighlight(result.guide); } change(d => moveLayer(d, d.pages[0].id, active.id, active.dx, dy)); if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId); }} onPointerCancel={() => { drag.current=null; }}>
          <defs><marker id="a4-arrow" markerWidth="4" markerHeight="4" refX="3" refY="2" orient="auto" markerUnits="userSpaceOnUse"><path d="M 0 0 L 3 2 L 0 4" {...pen} /></marker><pattern id="a4-grid" width="1" height="1" patternUnits="userSpaceOnUse"><path d="M 1 0 L 0 0 0 1" fill="none" stroke="#b4bec6" strokeWidth=".035" /></pattern></defs>
          {background && <image href={background} x="0" y="0" width="210" height="297" opacity={opacity} preserveAspectRatio="none" />}{grid && <rect width="210" height="297" fill="url(#a4-grid)" pointerEvents="none" />}
          {guides.map((g,i) => <line key={i} x1="0" x2="210" y1={g} y2={g} stroke={g===highlight ? '#3683df' : '#88a6b5'} strokeWidth={g===highlight ? .3 : .09} opacity=".7" pointerEvents="none" />)}
          {drawing && <polyline points={draftPoints.map(p => `${p.x},${p.y}`).join(' ')} {...pen} pointerEvents="none" />}
          {page.layers.filter(l => l.visible).map(l => <g key={l.id} onPointerDown={e => { e.stopPropagation(); setSelected(l.id); if (l.locked || drawing || e.button !== 0) return; const p=position(e); if (!p) return; drag.current={id:l.id,x:p.x,y:p.y,dx:0,dy:0,kind:'move'}; svg.current?.setPointerCapture(e.pointerId); }} style={{ cursor: l.locked ? 'default' : 'move' }}>
            {l.type==='text' ? <><rect x={l.x} y={l.baseline-l.xHeight-l.ascender} width={l.width} height={l.xHeight+l.ascender+l.descender} fill="transparent" stroke={selected===l.id?'#8aafce':'none'} strokeWidth=".15" /><HandText layer={l} /></> : <><polyline points={l.points.map(p => `${p.x},${p.y}`).join(' ')} {...pen} markerEnd={l.arrow ? 'url(#a4-arrow)' : undefined} /><polyline points={l.points.map(p => `${p.x},${p.y}`).join(' ')} fill="none" stroke="transparent" strokeWidth="3" /></>}
          </g>)}
          {layer && !layer.locked && layer.visible && !drawing && (layer.type === 'text' ? <circle aria-label="Изменить ширину текста" cx={layer.x+layer.width} cy={layer.baseline} r="1.4" fill="#fff" stroke="#3683df" strokeWidth=".3" onPointerDown={e => { e.stopPropagation(); const p=position(e); if (p) { drag.current={id:layer.id,x:p.x,y:p.y,dx:0,dy:0,kind:'resize'}; svg.current?.setPointerCapture(e.pointerId); } }} /> : <>{layer.points.map((point,index) => <circle key={index} aria-label={`Вершина ${index+1}`} cx={point.x} cy={point.y} r="1.4" fill="#fff" stroke="#3683df" strokeWidth=".3" onPointerDown={e => { e.stopPropagation(); const p=position(e); if (p) { drag.current={id:layer.id,x:point.x,y:point.y,dx:0,dy:0,kind:'vertex',index}; svg.current?.setPointerCapture(e.pointerId); } }} />)}<circle aria-label="Масштабировать линию" cx={layer.points[layer.points.length-1].x+3} cy={layer.points[layer.points.length-1].y+3} r="1.4" fill="#3683df" onPointerDown={e => { e.stopPropagation(); const p=position(e); if (p) { const end=layer.points[layer.points.length-1]; drag.current={id:layer.id,x:end.x,y:end.y,dx:0,dy:0,kind:'resize'}; svg.current?.setPointerCapture(e.pointerId); } }} /></>)}
        </svg>
      </main>
      <aside className="w-64 shrink-0 overflow-auto border-l border-hairline bg-surface p-3 text-xs"><h3 className="text-sm font-semibold">Инспектор</h3><label className="mt-3 block">Прозрачность подложки<input type="range" min="0" max="1" step=".05" value={opacity} onChange={e => setOpacity(Number(e.target.value))} className="w-full" /></label><label className="mt-2 block">Отступ от линии, мм<input type="number" min="0" max="0.3" step=".05" value={offset} onChange={e => setOffset(Math.max(0,Math.min(.3,Number(e.target.value))))} className={inputClass} /></label>
        {layer ? <div className="mt-3 space-y-2 border-t border-hairline pt-3"><label className="block">Имя слоя<input className={inputClass} value={layer.name} disabled={layer.locked} onChange={e => mutate(l => { l.name=e.target.value; })} /></label>{layer.type === 'text' ? <><label className="block">Текст<textarea className={inputClass} rows={4} value={layer.text} disabled={layer.locked} onChange={e => mutate(l => { if (l.type==='text') l.text=e.target.value; })} /></label><label className="block">Почерк<select className={inputClass} value={layer.profileId} disabled={layer.locked} onChange={e => void chooseProfile(e.target.value)}><option value="">Выберите профиль</option>{profiles.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label><label className="block">Высота строчных, мм<input className={inputClass} type="number" step=".1" min="1.5" max="2.2" value={layer.xHeight} disabled={layer.locked} onChange={e => mutate(l => { if (l.type==='text') l.xHeight=Math.min(2.2,Math.max(1.5,Number(e.target.value))); })} /></label><label className="block">Ширина, мм<input className={inputClass} type="number" min="11" max="210" value={layer.width} disabled={layer.locked} onChange={e => mutate(l => { if (l.type==='text') l.width=Math.min(210,Math.max(11,Number(e.target.value))); })} /></label><label className="block">Интервал букв<input className={inputClass} type="number" step=".01" min="-.05" max=".45" value={layer.letterSpacing ?? .14} onChange={e => mutate(l => { if (l.type==='text') l.letterSpacing=Math.max(-.05,Math.min(.45,Number(e.target.value))); })} /></label><label className="block">Интервал слов<input className={inputClass} type="number" step=".05" min=".45" max="1.25" value={layer.wordSpacing ?? .85} onChange={e => mutate(l => { if (l.type==='text') l.wordSpacing=Math.max(.45,Math.min(1.25,Number(e.target.value))); })} /></label><label className="block">Межстрочный интервал, мм<input className={inputClass} type="number" step=".1" min="3.1" max="30" value={layer.linePitch ?? 5.69} onChange={e => mutate(l => { if (l.type==='text') l.linePitch=Math.max(3.1,Math.min(30,Number(e.target.value))); })} /></label><label className="block">Выравнивание<select className={inputClass} value={layer.align ?? 'left'} onChange={e => mutate(l => { if (l.type==='text') l.align=e.target.value as 'left' | 'center' | 'right'; })}><option value="left">Слева</option><option value="center">По центру</option><option value="right">Справа</option></select></label><p>Базовая линия: {layer.baseline.toFixed(2)} мм</p><button className={buttonClass} disabled={layer.locked || !guides.length} onClick={() => { const result=snapBaseline(layer.baseline, guides, true, 1000, offset); if (result.guide !== null) { setHighlight(result.guide); mutate(l => { if (l.type === 'text') l.baseline=result.baseline; }); } }}>Прижать к ближайшей линии</button></> : <><p>Переместите линию на холсте.</p><label><input type="checkbox" checked={layer.arrow} disabled={layer.locked} onChange={e => mutate(l => { if (l.type === 'line') l.arrow=e.target.checked; })} /> Стрелка</label></>}</div> : <p className="mt-4 text-secondary">Выберите объект на листе.</p>}
        {message && <p className="mt-3 text-secondary" role="status">{message}</p>}
      </aside>
    </div>
  </div>;
}
