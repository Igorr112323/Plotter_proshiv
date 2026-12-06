"""Gravity anchors for ``short_label`` blocks: printed legend dashes and diagram leader shelves."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import cv2
import fitz
import numpy as np

from backend.app.core.config import pt_to_mm
from backend.app.services.handwriting.models import Point2

DASH_CHARS = {"–", "—", "-", "−"}


@dataclass(frozen=True)
class LegendAnchor:
    """One printed ``– описание`` entry in a legend, anchored at the Times baseline origin."""

    index: int
    dash_x_mm: float
    dash_x1_mm: float
    baseline_y_mm: float
    line_bbox_mm: tuple[float, float, float, float]
    following_text: str
    font: str = ""


@dataclass(frozen=True)
class ShelfAnchor:
    """Horizontal leader shelf under a diagram digit (printed raster or handwritten vector)."""

    y_mm: float
    x0_mm: float
    x1_mm: float
    source: Literal["printed", "handwritten"]


def extract_legend_anchors(page: fitz.Page) -> list[LegendAnchor]:
    """Find ``– слово`` legend entries with exact PyMuPDF baseline ``origin[1]`` (mm)."""
    anchors: list[LegendAnchor] = []
    raw = page.get_text("rawdict")
    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = [sp for sp in line.get("spans", []) if sp.get("chars")]
            if not spans:
                continue
            chars = [c for sp in spans for c in sp.get("chars", [])]
            if not chars:
                continue
            font = str(spans[0].get("font") or "")
            origin_y = spans[0].get("origin")
            base_y = pt_to_mm(float(origin_y[1])) if origin_y else pt_to_mm(float(line["bbox"][3]))
            # Split chars into words (space separated), skipping underscore rules
            words: list[tuple[str, float, float]] = []
            cur = ""
            wx0 = 0.0
            pt_to_mm(float(line["bbox"][0]))
            for ch in chars:
                c = ch.get("c", "")
                if c == " ":
                    if cur:
                        words.append((cur, wx0, pt_to_mm(float(ch["bbox"][0]))))
                        pt_to_mm(float(ch["bbox"][0]))
                        cur = ""
                else:
                    if not cur:
                        wx0 = pt_to_mm(float(ch["bbox"][0]))
                    cur += c
            if cur:
                words.append((cur, wx0, pt_to_mm(float(chars[-1]["bbox"][2]))))
            line_bb = tuple(pt_to_mm(float(v)) for v in line["bbox"])
            for wi, (word, x0, x1) in enumerate(words):
                if word in DASH_CHARS:
                    rest_words: list[str] = []
                    for w2, _, _ in words[wi + 1 :]:
                        if w2 in DASH_CHARS:
                            break
                        rest_words.append(w2)
                    first_word = rest_words[0] if rest_words else ""
                    cyr = sum(1 for c in first_word if "а" <= c.lower() <= "я" or c.lower() == "ё")
                    prev_gap = x0 - words[wi - 1][2] if wi > 0 else 99.0
                    # Legend entry dash starts an item: followed by a real Russian word and
                    # either begins the line or is separated by a column gap (not «КРН – 2.1»)
                    if cyr >= 3 and (wi == 0 or prev_gap >= 1.8):
                        n_legend = sum(1 for a in anchors if a.index > 0) + 1
                        anchors.append(
                            LegendAnchor(
                                index=n_legend,
                                dash_x_mm=x0,
                                dash_x1_mm=x1,
                                baseline_y_mm=base_y,
                                line_bbox_mm=(line_bb[0], line_bb[1], line_bb[2], line_bb[3]),
                                following_text=" ".join(rest_words).rstrip(";"),
                                font=font,
                            )
                        )
                elif "_" in word and len(word) > 4:
                    # Underline after a section heading acts like a start-of-writing anchor
                    anchors.append(
                        LegendAnchor(
                            index=0,
                            dash_x_mm=x0,
                            dash_x1_mm=x1,
                            baseline_y_mm=base_y,
                            line_bbox_mm=(line_bb[0], line_bb[1], line_bb[2], line_bb[3]),
                            following_text="",
                            font=font,
                        )
                    )
    return anchors


def find_legend_anchor(
    bbox_mm: tuple[float, float, float, float],
    anchors: list[LegendAnchor],
    *,
    max_gap_mm: float = 10.0,
) -> LegendAnchor | None:
    """Match a handwritten legend digit (sitting just left of a printed dash) to its entry."""
    x0, _y0, x1, y1 = bbox_mm
    cx = 0.5 * (x0 + x1)
    best: tuple[float, LegendAnchor] | None = None
    for a in anchors:
        if a.index <= 0:
            continue
        gap = a.dash_x_mm - x1
        if gap < -0.8 or gap > max_gap_mm:
            continue
        dy = abs(a.baseline_y_mm - y1)
        if dy > 3.2:
            continue
        score = dy * 2.0 + max(0.0, gap)
        if best is None or score < best[0]:
            best = (score, a)
    if best is not None:
        return best[1]
    # Fallback: nearest dash horizontally on the same printed row band
    for a in anchors:
        if a.index <= 0:
            continue
        dy = abs(a.baseline_y_mm - y1)
        if dy <= 2.6 and x0 < a.dash_x1_mm + 2.0:
            dist = abs(a.dash_x_mm - cx)
            if best is None or dist < best[0]:
                best = (dist, a)
    return best[1] if best else None


def _shelf_from_callout_strokes(
    bbox_mm: tuple[float, float, float, float],
    callout_strokes: list[list[list[Point2]]],
) -> ShelfAnchor | None:
    x0, _y0, x1, y1 = bbox_mm
    cx = 0.5 * (x0 + x1)
    best: tuple[float, ShelfAnchor] | None = None
    for strokes in callout_strokes:
        for poly in strokes:
            if len(poly) < 2:
                continue
            segments: list[tuple[float, float, float]] = []
            # Sliding monotonic-x window tolerates RDP zig-zags and gently curved shelves
            start = 0
            direction = 0
            for end in range(1, len(poly)):
                x0p, _y0p = poly[start]
                x1p, _y1p = poly[end]
                step_dx = x1p - poly[end - 1][0]
                step_sign = 1 if step_dx > 0.02 else (-1 if step_dx < -0.02 else 0)
                if direction == 0 and abs(x1p - x0p) > 0.15:
                    direction = 1 if x1p > x0p else -1
                ys_win = [p[1] for p in poly[start : end + 1]]
                xs_win = [p[0] for p in poly[start : end + 1]]
                span = abs(x1p - x0p)
                x_extent = max(xs_win) - min(xs_win)
                flat = (max(ys_win) - min(ys_win)) <= 0.42 and x_extent <= span + 0.35
                if (step_sign != 0 and direction != 0 and step_sign != direction and span > 0.3) or not flat:
                    prev_span = abs(poly[end - 1][0] - x0p)
                    if prev_span >= 1.5:
                        segments.append((x0p, poly[end - 1][0], float(np.median(ys_win[:-1]))))
                    start = max(start + 1, end - 1)
                    direction = 0
            xs_tail = [p[0] for p in poly[start:]]
            ys_tail = [p[1] for p in poly[start:]]
            if (
                len(poly) - start >= 2
                and abs(xs_tail[-1] - xs_tail[0]) >= 1.5
                and max(ys_tail) - min(ys_tail) <= 0.45
            ):
                segments.append((xs_tail[0], xs_tail[-1], float(np.median(ys_tail))))
            for sx0, sx1, sy in segments:
                lo, hi = min(sx0, sx1), max(sx0, sx1)
                if sy < y1 - 0.45 or sy > y1 + 3.2:
                    continue
                if lo > cx + 0.6 or hi < x0 - 0.6:
                    continue
                overlap = max(0.0, min(hi, x1 + 0.5) - max(lo, x0 - 0.5))
                score = (hi - lo) + overlap * 2.0 - abs(sy - (y1 + 0.5)) * 0.5
                if best is None or score > best[0]:
                    best = (score, ShelfAnchor(y_mm=sy, x0_mm=lo, x1_mm=hi, source="handwritten"))
    return best[1] if best else None


def _shelf_from_blank_raster(
    bbox_mm: tuple[float, float, float, float],
    blank_gray: np.ndarray,
    px_per_mm: float,
) -> ShelfAnchor | None:
    x0, _y0, x1, y1 = bbox_mm
    cx = 0.5 * (x0 + x1)
    h, w = blank_gray.shape[:2]
    rx0 = max(0, int((x0 - 2.0) * px_per_mm))
    rx1 = min(w, int((x1 + 10.0) * px_per_mm))
    ry0 = max(0, int((y1 - 0.4) * px_per_mm))
    ry1 = min(h, int((y1 + 3.2) * px_per_mm))
    if rx1 - rx0 < 4 or ry1 - ry0 < 2:
        return None
    roi = blank_gray[ry0:ry1, rx0:rx1]
    dark = (roi < 205).astype(np.uint8)
    min_len = max(5, round(1.5 * px_per_mm))
    cx_px = cx * px_per_mm - rx0
    x0_px = (x0 - 0.8) * px_per_mm - rx0
    x1_px = (x1 + 1.2) * px_per_mm - rx0
    best: tuple[float, ShelfAnchor] | None = None
    for r in range(dark.shape[0]):
        row = dark[r]
        if int(row.sum()) < min_len:
            continue
        # Bridge 1-2 px anti-aliasing gaps horizontally, then find connected runs
        closed = cv2.morphologyEx(
            row.reshape(1, -1), cv2.MORPH_CLOSE, np.ones((1, 3), dtype=np.uint8)
        ).ravel()
        padded = np.concatenate([[0], closed, [0]])
        starts = np.flatnonzero(np.diff(padded) == 1)
        ends = np.flatnonzero(np.diff(padded) == -1)
        for s, e in zip(starts, ends, strict=False):
            if e - s < min_len or s > cx_px + 1.2 * px_per_mm or e < x0_px:
                continue
            overlap = max(0.0, min(e, x1_px) - max(s, x0_px))
            if overlap <= 0:
                continue
            ys_local = np.flatnonzero(dark[:, s:e].sum(axis=1) >= (e - s) * 0.5)
            y_px = ry0 + (float(np.median(ys_local)) if ys_local.size else float(r))
            sy = float((y_px + 0.5) / px_per_mm)
            lo = float((rx0 + s) / px_per_mm)
            hi = float((rx0 + e) / px_per_mm)
            score = (e - s) / px_per_mm + overlap / px_per_mm * 2.0 - abs(sy - (y1 + 0.6)) * 0.5
            if best is None or score > best[0]:
                best = (score, ShelfAnchor(y_mm=sy, x0_mm=lo, x1_mm=hi, source="printed"))
    return best[1] if best else None


def detect_leader_shelf(
    bbox_mm: tuple[float, float, float, float],
    *,
    blank_gray: np.ndarray | None = None,
    px_per_mm: float = 200.0 / 25.4,
    callout_strokes: list[list[list[Point2]]] | None = None,
) -> ShelfAnchor | None:
    """Detect the leader shelf under a diagram digit (handwritten 2,3,4 or printed 1,5,6)."""
    candidates: list[ShelfAnchor] = []
    if callout_strokes:
        hw = _shelf_from_callout_strokes(bbox_mm, callout_strokes)
        if hw is not None:
            candidates.append(hw)
    if blank_gray is not None:
        pr = _shelf_from_blank_raster(bbox_mm, blank_gray, px_per_mm)
        if pr is not None:
            candidates.append(pr)
    if not candidates:
        return None
    # Prefer the shelf whose horizontal span best centres under the digit, then longest
    cx = 0.5 * (bbox_mm[0] + bbox_mm[2])
    return max(
        candidates,
        key=lambda s: (
            (min(s.x1_mm, cx + 1.0) - max(s.x0_mm, cx - 1.0)) * 2.0
            + (s.x1_mm - s.x0_mm)
            - abs(s.y_mm - (bbox_mm[3] + 0.55))
        ),
    )


def legend_digit_origin_x(
    anchor: LegendAnchor,
    advance_mm: float,
    *,
    pen_width_mm: float = 0.32,
    gap_mm: float = 1.15,
) -> float:
    """Place synthesized digit right edge at a neat gap left of the printed en-dash.

    Synthesizer advances are baseline-to-baseline; rendered ink ends ~0.15 * advance earlier.
    """
    ink_right_allowance = max(0.12, advance_mm * 0.16 + pen_width_mm * 0.35)
    return anchor.dash_x_mm - gap_mm - advance_mm + ink_right_allowance


def shelf_digit_x(
    shelf: ShelfAnchor, ink_width_mm: float, bbox_mm: tuple[float, float, float, float]
) -> float:
    """Left x that centres a digit over the part of the shelf near its original position."""
    orig_cx = 0.5 * (bbox_mm[0] + bbox_mm[2])
    # Keep the digit over the shelf without sliding far along long leader shelves
    target_cx = max(shelf.x0_mm + ink_width_mm * 0.5, min(shelf.x1_mm - ink_width_mm * 0.4, orig_cx))
    if shelf.x1_mm - shelf.x0_mm >= ink_width_mm * 1.6:
        # Blend toward true shelf centre while staying close to source position
        shelf_cx = 0.5 * (shelf.x0_mm + shelf.x1_mm)
        target_cx = max(
            shelf.x0_mm + ink_width_mm * 0.5,
            min(shelf.x1_mm - ink_width_mm * 0.5, 0.65 * orig_cx + 0.35 * shelf_cx),
        )
    return target_cx - ink_width_mm * 0.5
