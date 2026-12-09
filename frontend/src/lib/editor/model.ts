/** Stage 5 groundwork: physical coordinates and immutable editor history.
 * Not yet wired to project persistence, export or the existing Studio canvas.
 */
export type EditorPoint = { x: number; y: number };
export type TextLayer = {
  id: string; name: string; type: 'text'; visible: boolean; locked: boolean;
  x: number; baseline: number; width: number; text: string; profileId: string;
  xHeight: number; ascender: number; descender: number;
  letterSpacing?: number; wordSpacing?: number; linePitch?: number; align?: 'left' | 'center' | 'right';
};
export type LineLayer = {
  id: string; name: string; type: 'line'; visible: boolean; locked: boolean;
  points: EditorPoint[]; arrow: boolean;
};
export type EditorLayer = TextLayer | LineLayer;
export type EditorPage = { id: string; name: string; guides: number[]; layers: EditorLayer[] };
export type EditorDocument = { pages: EditorPage[]; activePageId: string };
export type EditorHistory = { present: EditorDocument; past: EditorDocument[]; future: EditorDocument[] };
export const A4 = { width: 210, height: 297 } as const;
const HISTORY_LIMIT = 100;

export function snapBaseline(baseline: number, guides: readonly number[], enabled: boolean, thresholdMm = 1, offsetMm = 0): { baseline: number; guide: number | null } {
  if (!enabled || !Number.isFinite(baseline)) return { baseline, guide: null };
  const offset = Math.min(0.3, Math.max(0, Number.isFinite(offsetMm) ? offsetMm : 0));
  let best: number | null = null;
  let distance = Math.max(0, thresholdMm);
  for (const guide of guides) {
    if (!Number.isFinite(guide)) continue;
    const next = Math.abs(baseline - (guide + offset));
    if (next <= distance) { distance = next; best = guide; }
  }
  return best === null ? { baseline, guide: null } : { baseline: best + offset, guide: best };
}

/** Vertical bounds are not truncated to the baseline: descenders remain below it. */
export function textBounds(layer: TextLayer): { top: number; bottom: number } {
  return { top: layer.baseline - layer.xHeight - layer.ascender, bottom: layer.baseline + layer.descender };
}

export function createDocument(pageId: string): EditorDocument {
  return { pages: [{ id: pageId, name: 'Страница 1', guides: [], layers: [] }], activePageId: pageId };
}
export function createHistory(document: EditorDocument): EditorHistory {
  return { present: structuredClone(document), past: [], future: [] };
}
export function transact(history: EditorHistory, change: (draft: EditorDocument) => void): EditorHistory {
  const next = structuredClone(history.present);
  change(next);
  if (JSON.stringify(next) === JSON.stringify(history.present)) return history;
  return { present: structuredClone(next), past: [...history.past, history.present].slice(-HISTORY_LIMIT), future: [] };
}
export function undo(history: EditorHistory): EditorHistory {
  if (!history.past.length) return history;
  return { present: history.past[history.past.length - 1], past: history.past.slice(0, -1), future: [history.present, ...history.future] };
}
export function redo(history: EditorHistory): EditorHistory {
  if (!history.future.length) return history;
  return { present: history.future[0], past: [...history.past, history.present].slice(-HISTORY_LIMIT), future: history.future.slice(1) };
}

export function moveLayer(document: EditorDocument, pageId: string, layerId: string, dx: number, dy: number): void {
  if (!Number.isFinite(dx) || !Number.isFinite(dy)) return;
  const layer = document.pages.find((p) => p.id === pageId)?.layers.find((l) => l.id === layerId);
  if (!layer || layer.locked) return;
  if (layer.type === 'text') { layer.x += dx; layer.baseline += dy; }
  else { layer.points = layer.points.map((p) => ({ x: p.x + dx, y: p.y + dy })); }
}
export function deleteLayer(document: EditorDocument, pageId: string, layerId: string): void {
  const page = document.pages.find((p) => p.id === pageId);
  const layer = page?.layers.find((l) => l.id === layerId);
  if (page && layer && !layer.locked) page.layers = page.layers.filter((l) => l.id !== layerId);
}
export function reorderLayer(document: EditorDocument, pageId: string, layerId: string, target: number): void {
  const page = document.pages.find((p) => p.id === pageId);
  if (!page || !Number.isInteger(target)) return;
  const index = page.layers.findIndex((l) => l.id === layerId);
  if (index < 0 || page.layers[index].locked) return;
  const [layer] = page.layers.splice(index, 1);
  page.layers.splice(Math.max(0, Math.min(target, page.layers.length)), 0, layer);
}
export function addPage(document: EditorDocument, page: EditorPage): void {
  if (document.pages.some((p) => p.id === page.id)) return;
  document.pages.push(structuredClone(page));
  document.activePageId = page.id;
}
export function duplicatePage(document: EditorDocument, sourceId: string, newId: string, layerIds: string[]): void {
  const page = document.pages.find((p) => p.id === sourceId);
  if (!page || document.pages.some((p) => p.id === newId) || layerIds.length !== page.layers.length || new Set(layerIds).size !== layerIds.length) return;
  const copy = structuredClone(page);
  copy.id = newId;
  copy.name += ' — копия';
  copy.layers.forEach((layer, i) => { layer.id = layerIds[i]; });
  const index = document.pages.indexOf(page);
  document.pages.splice(index + 1, 0, copy);
  document.activePageId = newId;
}
export function deletePage(document: EditorDocument, pageId: string): void {
  const index = document.pages.findIndex((p) => p.id === pageId);
  if (index < 0 || document.pages.length <= 1) return;
  document.pages.splice(index, 1);
  if (document.activePageId === pageId) document.activePageId = document.pages[Math.min(index, document.pages.length - 1)].id;
}
export function reorderPage(document: EditorDocument, pageId: string, target: number): void {
  if (!Number.isInteger(target)) return;
  const index = document.pages.findIndex((p) => p.id === pageId);
  if (index < 0) return;
  const [page] = document.pages.splice(index, 1);
  document.pages.splice(Math.max(0, Math.min(target, document.pages.length)), 0, page);
}

/** Resize a text block from its right handle, optionally scaling the x-height. */
export function resizeText(layer: TextLayer, width: number, proportional: boolean): void {
  if (layer.locked || !Number.isFinite(width)) return;
  const next = Math.min(210, Math.max(11, width));
  if (proportional) layer.xHeight = Math.max(1.5, Math.min(2.2, layer.xHeight * next / layer.width));
  layer.width = next;
}

/** Move one vertex, keeping the other vertices fixed. */
export function moveVertex(layer: LineLayer, index: number, point: EditorPoint): void {
  if (layer.locked || !layer.points[index] || !Number.isFinite(point.x) || !Number.isFinite(point.y)) return;
  layer.points[index] = { ...point };
}

/** Scale all vertices around the first point. Uniform scale preserves proportions. */
export function resizeLine(layer: LineLayer, endpoint: EditorPoint, proportional: boolean): void {
  if (layer.locked || layer.points.length < 2 || !Number.isFinite(endpoint.x) || !Number.isFinite(endpoint.y)) return;
  const origin = layer.points[0];
  const last = layer.points[layer.points.length - 1];
  const dx = last.x - origin.x, dy = last.y - origin.y;
  let sx = Math.abs(dx) > 1e-6 ? (endpoint.x - origin.x) / dx : 1;
  let sy = Math.abs(dy) > 1e-6 ? (endpoint.y - origin.y) / dy : 1;
  if (proportional) { const scale = Math.abs(dx) >= Math.abs(dy) ? sx : sy; sx = scale; sy = scale; }
  layer.points = layer.points.map(p => ({ x: origin.x + (p.x - origin.x) * sx, y: origin.y + (p.y - origin.y) * sy }));
}
