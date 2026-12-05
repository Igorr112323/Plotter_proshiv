import type { DrawnStroke } from './types';

export type PointMm = [number, number];

export interface SafeZoneRect {
  leftMm: number;
  topMm: number;
  rightMm: number;
  bottomMm: number;
}

/**
 * Deterministic low-frequency hand wobble (in mm) so callout lines look drawn
 * by hand rather than CAD-perfect, without re-randomising on every React render.
 */
export function applyHandLiveliness(points: PointMm[], liveliness: number): PointMm[] {
  if (points.length < 2 || liveliness <= 0) return points;
  let distance = 0;
  const amp = liveliness * 0.16; // up to ±0.16 mm at 100%
  return points.map((pt, i) => {
    if (i === 0 || i === points.length - 1) return pt;
    const prev = points[i - 1];
    distance += Math.hypot(pt[0] - prev[0], pt[1] - prev[1]);
    const offset = Math.sin(distance * 1.35) * amp + Math.sin(distance * 0.42 + 1.1) * amp * 0.6;
    const dx = pt[0] - prev[0];
    const dy = pt[1] - prev[1];
    const len = Math.hypot(dx, dy) || 1;
    return [pt[0] - (dy / len) * offset, pt[1] + (dx / len) * offset];
  });
}

/** Two barbs of an open hand-drawn arrow head at the end of a polyline. */
export function arrowHeadSegments(points: PointMm[], headLengthMm = 2.4): Array<[PointMm, PointMm]> {
  if (points.length < 2) return [];
  const tip = points[points.length - 1];
  let anchor = points[0];
  for (let i = points.length - 2; i >= 0; i--) {
    if (Math.hypot(tip[0] - points[i][0], tip[1] - points[i][1]) >= headLengthMm * 0.5) {
      anchor = points[i];
      break;
    }
  }
  const angle = Math.atan2(tip[1] - anchor[1], tip[0] - anchor[0]);
  const spread = (27 * Math.PI) / 180;
  return [-spread, spread].map((delta) => {
    const a = angle + Math.PI + delta;
    const barb: PointMm = [tip[0] + Math.cos(a) * headLengthMm, tip[1] + Math.sin(a) * headLengthMm];
    return [tip, barb];
  });
}

export function polylineToPath(points: PointMm[]): string {
  if (points.length === 0) return '';
  return points
    .map(([x, y], i) => `${i === 0 ? 'M' : 'L'}${x.toFixed(3)} ${y.toFixed(3)}`)
    .join(' ');
}

/** Total Pen Down and Pen Up path length in mm across a page's strokes. */
export function measureStrokeLengths(strokes: DrawnStroke[], pageIndex: number): {
  penDownMm: number;
  penUpMm: number;
} {
  const pageStrokes = strokes.filter((s) => s.pageIndex === pageIndex && s.points.length >= 2);
  let penDownMm = 0;
  let penUpMm = 0;
  for (let i = 0; i < pageStrokes.length; i++) {
    const pts = pageStrokes[i].points;
    for (let j = 1; j < pts.length; j++) {
      penDownMm += Math.hypot(pts[j][0] - pts[j - 1][0], pts[j][1] - pts[j - 1][1]);
    }
    if (i > 0) {
      const prevEnd = pageStrokes[i - 1].points[pageStrokes[i - 1].points.length - 1];
      const start = pts[0];
      penUpMm += Math.hypot(start[0] - prevEnd[0], start[1] - prevEnd[1]);
    }
  }
  return { penDownMm, penUpMm };
}

export function findSafeZoneViolation(
  strokes: DrawnStroke[],
  pageIndex: number,
  zone: SafeZoneRect,
): boolean {
  return strokes.some(
    (s) =>
      s.pageIndex === pageIndex &&
      s.points.some(
        ([x, y]) => x < zone.leftMm || x > zone.rightMm || y < zone.topMm || y > zone.bottomMm,
      ),
  );
}
