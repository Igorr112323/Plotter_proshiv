import { describe, expect, it } from 'vitest';
import { addPage, createDocument, createHistory, deleteLayer, deletePage, duplicatePage, moveLayer, redo, reorderLayer, reorderPage, snapBaseline, textBounds, transact, undo, type TextLayer } from './model';
const text: TextLayer = { id: 'a', name: 'Текст', type: 'text', visible: true, locked: false, x: 10, baseline: 20, width: 50, text: 'Пример', profileId: 'p', xHeight: 2, ascender: 1, descender: .8 };

describe('Геометрия редактора', () => {
  it('прижимает базовую линию, сохраняя выносные', () => {
    const snapped = snapBaseline(19.8, [10, 20, 25], true, 1, .2);
    expect(snapped).toEqual({ baseline: 20.2, guide: 20 });
    const bounds = textBounds({ ...text, baseline: snapped.baseline });
    expect(bounds.top).toBeCloseTo(17.2); expect(bounds.bottom).toBeCloseTo(21);
    expect(snapBaseline(18, [20], true)).toEqual({ baseline: 18, guide: null });
    expect(snapBaseline(19.8, [20], false)).toEqual({ baseline: 19.8, guide: null });
  });
  it('отменяет удаление слоя и отбрасывает redo после новой операции', () => {
    let h = createHistory(createDocument('p1'));
    h = transact(h, d => { d.pages[0].layers.push(text); });
    h = transact(h, d => { deleteLayer(d, 'p1', 'a'); });
    expect(h.present.pages[0].layers).toHaveLength(0);
    h = undo(h); expect(h.present.pages[0].layers[0]).toMatchObject({ type: 'text', text: 'Пример' });
    h = redo(h); expect(h.present.pages[0].layers).toHaveLength(0);
    h = undo(h); h = transact(h, d => moveLayer(d, 'p1', 'a', .1, 1));
    expect(h.future).toHaveLength(0); expect(h.present.pages[0].layers[0].type === 'text' && h.present.pages[0].layers[0].baseline).toBe(21);
  });
  it('хранит больше 50 шагов и защищает заблокированные слои', () => {
    let h = createHistory(createDocument('p1'));
    h = transact(h, d => { d.pages[0].layers.push({ ...text, locked: true }); });
    const before = h; h = transact(h, d => { deleteLayer(d, 'p1', 'a'); moveLayer(d, 'p1', 'a', 1, 1); }); expect(h).toBe(before);
    for (let i=0; i<60; i++) h=transact(h, d => { d.pages[0].name = String(i); });
    expect(h.past.length).toBeGreaterThanOrEqual(50);
  });
  it('копирует страницы независимо и сохраняет порядок слоёв и страниц в истории', () => {
    let h = createHistory(createDocument('one'));
    h = transact(h, d => { d.pages[0].layers.push(text, { ...text, id: 'b' }); reorderLayer(d, 'one', 'a', 1); });
    h = transact(h, d => duplicatePage(d, 'one', 'two', ['c', 'd']));
    h = transact(h, d => { d.pages[1].layers[0].name = 'Изменено'; reorderPage(d, 'two', 0); });
    expect(h.present.pages.map(p => p.id)).toEqual(['two', 'one']);
    expect(h.present.pages[1].layers[0].name).toBe('Текст');
    h = undo(h); expect(h.present.pages.map(p => p.id)).toEqual(['one', 'two']);
    h = transact(h, d => { deletePage(d, 'two'); addPage(d, { id: 'three', name: '3', guides: [], layers: [] }); });
    expect(h.present.pages.map(p => p.id)).toEqual(['one', 'three']);
    h = undo(h); expect(h.present.pages.map(p => p.id)).toEqual(['one', 'two']);
  });
});

it('масштабирует текст с ограничением роста и редактирует вершины полилинии', async () => {
  const { resizeText, moveVertex, resizeLine } = await import('./model');
  const label = { ...text };
  resizeText(label, 100, true);
  expect(label.width).toBe(100); expect(label.xHeight).toBe(2.2);
  const line = { id: 'line', name:'Линия', type: 'line' as const, visible:true, locked:false,
    points:[{x:0,y:0},{x:5,y:5},{x:10,y:10}], arrow:false };
  resizeLine(line, {x:20,y:5}, true);
  expect(line.points[1]).toEqual({x:10,y:10});
  expect(line.points[2]).toEqual({x:20,y:20});
  moveVertex(line, 1, {x:3,y:7});
  expect(line.points[1]).toEqual({x:3,y:7});
  line.locked=true; moveVertex(line, 1, {x:8,y:9});
  expect(line.points[1]).toEqual({x:3,y:7});
});
