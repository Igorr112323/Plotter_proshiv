import { describe, expect, it } from 'vitest';
import {
  applyHandLiveliness,
  arrowHeadSegments,
  findSafeZoneViolation,
  measureStrokeLengths,
  polylineToPath,
} from './geometry';
import type { DrawnStroke } from './types';
import { CSS_PX_PER_MM, mmToPx, pxToMm } from './units';

describe('mm geometry helpers', () => {
  it('converts mm <-> CSS px losslessly at 96 DPI', () => {
    expect(CSS_PX_PER_MM).toBeCloseTo(3.7795275591, 6);
    expect(pxToMm(mmToPx(210, 1.37), 1.37)).toBeCloseTo(210, 9);
  });

  it('applies deterministic hand liveliness without moving endpoints', () => {
    const pts: Array<[number, number]> = [
      [10, 10],
      [20, 10],
      [30, 10],
      [40, 10],
    ];
    const a = applyHandLiveliness(pts, 0.5);
    const b = applyHandLiveliness(pts, 0.5);
    expect(a).toEqual(b);
    expect(a[0]).toEqual([10, 10]);
    expect(a.at(-1)).toEqual([40, 10]);
    expect(a[1][1]).not.toBe(10);
    expect(applyHandLiveliness(pts, 0)).toEqual(pts);
  });

  it('builds arrow head barbs ending at the tip', () => {
    const heads = arrowHeadSegments(
      [
        [0, 0],
        [10, 0],
      ],
      2,
    );
    expect(heads).toHaveLength(2);
    for (const [tip, barb] of heads) {
      expect(tip).toEqual([10, 0]);
      expect(Math.hypot(barb[0] - tip[0], barb[1] - tip[1])).toBeCloseTo(2, 6);
    }
  });

  it('serialises polylines in mm', () => {
    expect(
      polylineToPath([
        [1.25, 2.5],
        [3, 4],
      ]),
    ).toBe('M1.250 2.500 L3.000 4.000');
  });

  it('measures pen down and pen up distances separately', () => {
    const strokes: DrawnStroke[] = [
      { id: '1', pageIndex: 0, kind: 'callout', points: [[0, 0], [3, 4]] }, // 5 mm
      { id: '2', pageIndex: 0, kind: 'callout', points: [[3, 16], [3, 10]] }, // 12 mm up, 6 mm down
      { id: '3', pageIndex: 1, kind: 'callout', points: [[0, 0], [100, 0]] }, // other page
    ];
    const result = measureStrokeLengths(strokes, 0);
    expect(result.penDownMm).toBeCloseTo(11, 6);
    expect(result.penUpMm).toBeCloseTo(12, 6);
  });

  it('detects strokes entering the clip zone', () => {
    const zone = { leftMm: 5, topMm: 20, rightMm: 205, bottomMm: 289 };
    const strokes: DrawnStroke[] = [
      { id: '1', pageIndex: 0, kind: 'callout', points: [[30, 40], [60, 50]] },
    ];
    expect(findSafeZoneViolation(strokes, 0, zone)).toBe(false);
    strokes.push({ id: '2', pageIndex: 0, kind: 'callout', points: [[30, 40], [60, 18]] });
    expect(findSafeZoneViolation(strokes, 0, zone)).toBe(true);
  });
});
