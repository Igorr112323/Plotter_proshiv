"""Stage 4 page pipeline engine: Stage 2 analysis + OCR/proofread text -> Stage 3 synthesis or
DirectVectorize -> Baseline Gravity -> unified ``DocumentBlock`` strokes, metrics & warnings.

Handles:
- ``lined_text``: multi-line section reflow (short first line after printed label, full-width
  following lines incl. empty 8th slot) or per-line soft squeeze; vectorize via modal shift.
- ``table_text``: 4 paired rows (1↔1 .. 4↔4) in virtual_grid / match_source_y / bottom_gravity.
- ``short_label``: exact Times baseline left of legend dashes; centred above printed/handwritten
  diagram leader shelves.
- ``callout_drawing``: single-line vector leaders preserved up to their tips.
"""

from __future__ import annotations

import math
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import fitz
import numpy as np

from backend.app.core.config import get_samples_dir
from backend.app.core.settings_store import get_settings_store
from backend.app.services.baseline_gravity.config import (
    BaselineGravityConfig,
    fit_x_height_mm,
    resolve_offset_mm,
)
from backend.app.services.baseline_gravity.detector import (
    BaselineEstimate,
    estimate_strokes_baseline_mm,
    estimate_x_baseline_modal,
    find_colliding_rows,
    measure_stroke_x_height_mm,
    shift_strokes_to_baseline,
)
from backend.app.services.baseline_gravity.labels import (
    LegendAnchor,
    ShelfAnchor,
    detect_leader_shelf,
    find_legend_anchor,
    shelf_digit_x,
)
from backend.app.services.baseline_gravity.models import (
    DocumentBlock,
    DocumentPagePipeline,
)
from backend.app.services.baseline_gravity.store import get_pipeline_store
from backend.app.services.document_store import get_document_store
from backend.app.services.handwriting.models import (
    HandwritingProfile,
    Point2,
    RenderTextRequest,
)
from backend.app.services.handwriting.registry import get_profile_registry
from backend.app.services.handwriting.sheet_synthesis import (
    get_handwriting_session,
    gravity_profile_view,
    line_gravity_jitter,
)
from backend.app.services.handwriting.synthesizer import get_synthesizer
from backend.app.services.ocr.crops import load_legend_anchors_for_page
from backend.app.services.ocr.krn_preset import split_numbered_items
from backend.app.services.ocr.vectorize import transform_vectorized_strokes, vectorize_ink_crop
from backend.app.services.pdf_analyzer.models import (
    DetectedLine,
    PageAnalysis,
    TableCell,
)
from backend.app.services.pdf_analyzer.store import get_analysis_store

_LAYOUT_PRESERVE_FIELDS = (
    "source_mode",
    "ocr_text",
    "ocr_confidence",
    "ocr_provider",
    "text",
    "is_user_edited",
    "baseline_override_mm",
    "auto_fit_mode",
)

_blank_gray_cache: dict[str, tuple[np.ndarray, float]] = {}
_blank_lock = threading.Lock()


def _blank_gray_for_page(page_index: int, dpi: int) -> tuple[np.ndarray | None, float]:
    current = get_document_store().get_current()
    pdf_path: Path | None = None
    doc_key = "sample"
    if current.blank is not None:
        p = get_document_store().get_pdf_path(current.blank.document_id)
        if p is not None and p.is_file():
            pdf_path = p
            doc_key = current.blank.document_id
    if pdf_path is None:
        sample = get_samples_dir() / "blank.pdf"
        if sample.is_file():
            pdf_path = sample
    if pdf_path is None:
        return None, dpi / 25.4
    key = f"{doc_key}:{page_index}:{dpi}"
    with _blank_lock:
        if key in _blank_gray_cache:
            return _blank_gray_cache[key]
    with fitz.open(pdf_path) as doc:
        if page_index >= doc.page_count:
            return None, dpi / 25.4
        pix = doc.load_page(page_index).get_pixmap(dpi=dpi, alpha=False)
    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    s = dpi / 25.4
    with _blank_lock:
        if len(_blank_gray_cache) > 4:
            _blank_gray_cache.clear()
        _blank_gray_cache[key] = (gray, s)
    return gray, s


def _load_ink_mask(analysis_id: str, page_index: int) -> np.ndarray | None:
    path = get_analysis_store().get_artifact_path(analysis_id, "mask", page_index)
    if path is None:
        return None
    rgba = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if rgba is None:
        return None
    if rgba.ndim == 3 and rgba.shape[2] == 4:
        return (rgba[:, :, 3] > 80).astype(np.uint8)
    gray = cv2.cvtColor(rgba, cv2.COLOR_BGR2GRAY) if rgba.ndim == 3 else rgba
    return (gray > 0).astype(np.uint8)


def _crop_mask(
    mask: np.ndarray,
    bbox: tuple[float, float, float, float],
    s: float,
    *,
    pad_mm: float = 0.35,
) -> tuple[np.ndarray, tuple[float, float]]:
    x0, y0, x1, y1 = bbox
    px0 = max(0, math.floor((x0 - pad_mm) * s))
    py0 = max(0, math.floor((y0 - pad_mm) * s))
    px1 = min(mask.shape[1], math.ceil((x1 + pad_mm) * s) + 1)
    py1 = min(mask.shape[0], math.ceil((y1 + pad_mm) * s) + 1)
    if px1 <= px0 or py1 <= py0:
        return np.zeros((1, 1), dtype=np.uint8), (0.0, 0.0)
    return mask[py0:py1, px0:px1], (px0 / s, py0 / s)


def _pack_at_squeeze(
    words: list[tuple[str, float]],
    space_w: float,
    slot_widths: list[float],
    sq: float,
) -> tuple[list[list[str]], bool]:
    n_slots = len(slot_widths)
    lines: list[list[str]] = [[] for _ in range(n_slots)]
    widths = [0.0] * n_slots
    slot = 0
    idx = 0
    while idx < len(words) and slot < n_slots:
        word, ww = words[idx]
        avail = slot_widths[slot]
        if not lines[slot]:
            if ww > avail / max(sq, 1e-3) and slot + 1 < n_slots and avail < 45.0:
                slot += 1
                continue
            lines[slot].append(word)
            widths[slot] = ww
            idx += 1
            if widths[slot] >= avail * 0.995:
                slot += 1
            continue
        needed = widths[slot] + space_w + ww
        if needed <= avail:
            lines[slot].append(word)
            widths[slot] = needed
            idx += 1
        elif needed * sq <= avail:
            # Use remaining squeeze headroom instead of flushing on the first word past 100%;
            # advance only when the NEXT word would breach `sq` (render pushback guards v1).
            lines[slot].append(word)
            widths[slot] = needed
            idx += 1
        else:
            slot += 1
    return lines, idx >= len(words)


def _wrap_words_across_slots(
    words: list[tuple[str, float]],
    space_w: float,
    slot_widths: list[float],
    *,
    squeeze_min: float,
) -> list[tuple[str, bool]]:
    """Balanced word packing across slots: pick the LEAST squeeze that fits the whole section.

    Returns ``[(line_text, overflow_beyond_slots), ...]`` with exactly ``len(slot_widths)`` entries.
    """
    n_slots = len(slot_widths)
    candidates = [1.0, 0.98, 0.96, 0.94, 0.92, 0.90, 0.87, 0.84, 0.81, squeeze_min]
    lines: list[list[str]] = [[] for _ in range(n_slots)]
    fits = False
    for sq in candidates:
        if sq < squeeze_min:
            continue
        trial, fits = _pack_at_squeeze(words, space_w, slot_widths, sq)
        lines = trial
        if fits:
            break
    if not fits:
        # Everything left over goes to the last slot; engine pushback flags overflow honestly.
        used = sum(len(line) for line in lines)
        lines[-1].extend(w for w, _ in words[used:])
    overflow = not fits
    return [(" ".join(line), overflow and k == n_slots - 1) for k, line in enumerate(lines)]


class PagePipelineEngine:
    """Builds & rebuilds unified page pipelines from the current Stage 2 ``DocumentAnalysis``."""

    def _require_page_analysis(self, page_index: int) -> PageAnalysis:
        analysis = get_analysis_store().get_current()
        if analysis is None:
            raise ValueError("Нет результатов анализа PDF — загрузите документы и запустите анализ")
        if page_index < 0 or page_index >= len(analysis.pages):
            raise IndexError(f"Страница {page_index} вне диапазона анализа")
        return analysis.pages[page_index]

    def _measure_block_source(
        self,
        db: DocumentBlock,
        ink: np.ndarray | None,
        s: float,
    ) -> BaselineEstimate | None:
        if ink is None or db.ink_area_mm2 <= 0.0:
            return None
        crop, origin = _crop_mask(ink, db.bbox_mm, s)
        est = estimate_x_baseline_modal(crop, s, origin_mm=origin)
        cx = 0.5 * (db.bbox_mm[0] + db.bbox_mm[2])
        if est is not None:
            db.measured_source_baseline_mm = round(est.at(cx), 4)
            db.measured_tilt_deg = round(est.tilt_deg, 3)
            if est.x_height_mm is not None:
                db.computed_x_height_mm = round(est.x_height_mm, 3)
        elif db.kind == "short_label":
            db.measured_source_baseline_mm = round(db.bbox_mm[3] - 0.08, 4)
        if db.rule_y_mm is not None and db.measured_source_baseline_mm is not None:
            db.measured_float_mm = round(db.rule_y_mm - db.measured_source_baseline_mm, 4)
        return est

    def build_fresh_page(self, page_index: int) -> DocumentPagePipeline:
        pg = self._require_page_analysis(page_index)
        store = get_pipeline_store()
        existing = store.get_page(page_index)
        prev_map = existing.block_map() if existing is not None else {}
        prev_by_geo: dict[tuple[str, int, int], DocumentBlock] = {}
        if existing is not None:
            for pb in existing.blocks:
                gkey = (pb.kind, round(pb.bbox_mm[0] * 2), round(pb.bbox_mm[1] * 2))
                prev_by_geo[gkey] = pb

        ana = get_analysis_store().get_current()
        assert ana is not None
        s = pg.dpi / 25.4
        ink = _load_ink_mask(ana.analysis_id, page_index)
        blank_gray, blank_s = _blank_gray_for_page(page_index, pg.dpi)
        anchors = load_legend_anchors_for_page(page_index)
        lines_by_id = {ln.id: ln for ln in pg.lines}
        cells_by_id = {c.id: c for t in pg.tables for c in t.cells}
        callouts = [b.strokes_mm for b in pg.blocks if b.kind == "callout_drawing"]

        blocks: list[DocumentBlock] = []
        used_lines: set[str] = set()
        for hb in pg.blocks:
            ln = lines_by_id.get(hb.line_id or "")
            rule_y = ln.y_bottom_mm if ln is not None else None
            db = DocumentBlock.from_analysis_block(hb, page_index=page_index, rule_y_mm=rule_y)
            if ln is not None:
                db.row_in_section = ln.row_in_section
                used_lines.add(ln.id)
            cell = cells_by_id.get(hb.cell_id or "")
            if cell is not None:
                db.column_in_cell = cell.col
            if hb.kind == "short_label":
                anchor = find_legend_anchor(hb.bbox_mm, anchors)
                if anchor is not None:
                    db.label_role = "legend"
                    db.rule_y_mm = anchor.baseline_y_mm
                else:
                    db.label_role = "diagram"
                    shelf = detect_leader_shelf(
                        hb.bbox_mm,
                        blank_gray=blank_gray,
                        px_per_mm=blank_s,
                        callout_strokes=callouts,
                    )
                    if shelf is not None:
                        db.shelf_y_mm = round(shelf.y_mm, 4)
                        db.rule_y_mm = round(shelf.y_mm, 4)
            self._measure_block_source(db, ink, s)
            prev = prev_map.get(db.id) or prev_by_geo.get(
                (db.kind, round(db.bbox_mm[0] * 2), round(db.bbox_mm[1] * 2))
            )
            if prev is not None:
                for fname in _LAYOUT_PRESERVE_FIELDS:
                    setattr(db, fname, getattr(prev, fname))
            blocks.append(db)

        # Add empty ruled slots inside sections that contain handwriting (e.g. 8th line of «Процесс работы»)
        sections_with_ink = {b.section_id for b in blocks if b.kind == "lined_text" and b.section_id}
        for ln in sorted(pg.lines, key=lambda x: x.y_bottom_mm):
            if ln.is_table_border or ln.id in used_lines or ln.section_id not in sections_with_ink:
                continue
            slot_id = f"slot-{ln.id}"
            prev = prev_map.get(slot_id)
            slot = DocumentBlock(
                id=slot_id,
                page_index=page_index,
                kind="lined_text",
                bbox_mm=(ln.x0_mm, round(ln.y_bottom_mm - 4.2, 3), ln.x1_mm, ln.y_bottom_mm),
                line_id=ln.id,
                section_id=ln.section_id,
                row_in_section=ln.row_in_section,
                rule_y_mm=ln.y_bottom_mm,
                ink_area_mm2=0.0,
            )
            if prev is not None:
                for fname in _LAYOUT_PRESERVE_FIELDS:
                    setattr(slot, fname, getattr(prev, fname))
            blocks.append(slot)

        kind_rank = {"lined_text": 0, "table_text": 1, "short_label": 2, "callout_drawing": 3}
        blocks.sort(key=lambda b: (kind_rank.get(b.kind, 9), b.bbox_mm[1], b.bbox_mm[0]))
        page = DocumentPagePipeline(
            page_index=page_index,
            analysis_id=ana.analysis_id,
            width_mm=pg.width_mm,
            height_mm=pg.height_mm,
            blocks=blocks,
            revision=(existing.revision if existing is not None else 0),
        )
        store.set_page(page, persist=False)
        return page

    def ensure_page(self, page_index: int) -> DocumentPagePipeline:
        page = get_pipeline_store().get_page(page_index)
        if page is None:
            self.build_fresh_page(page_index)
        return self.rebuild_page(page_index)

    # -- main rebuild -------------------------------------------------------
    def rebuild_page(self, page_index: int) -> DocumentPagePipeline:
        pg = self._require_page_analysis(page_index)
        store = get_pipeline_store()
        page = store.get_page(page_index)
        if page is None:
            page = self.build_fresh_page(page_index)
        cfg = get_settings_store().get().gravity
        session = get_handwriting_session()
        s = pg.dpi / 25.4
        ana = get_analysis_store().get_current()
        assert ana is not None
        ink = _load_ink_mask(ana.analysis_id, page_index)
        blank_gray, blank_s = _blank_gray_for_page(page_index, pg.dpi)
        anchors = load_legend_anchors_for_page(page_index)
        callout_strokes = [b.strokes_mm for b in page.blocks if b.kind == "callout_drawing" and b.strokes_mm]

        needs_profile = any(
            b.source_mode == "synthesize" and (b.text.strip() or b.kind == "short_label") for b in page.blocks
        )
        profile: HandwritingProfile | None = None
        if needs_profile:
            reg = get_profile_registry()
            profile = reg.get(session.active_profile_id) if session.active_profile_id else None
            if profile is None:
                from backend.app.services.handwriting.sheet_synthesis import ensure_active_profile

                profile = ensure_active_profile()

        step_mm = pg.dominant_line_step_mm or 5.69
        eff_profile = gravity_profile_view(profile, step_mm, cfg) if profile is not None else None

        self._rebuild_lined_sections(
            page,
            pg,
            eff_profile,
            cfg,
            step_mm,
            ink,
            s,
            session.ink_color,
            session.pen_width_mm,
            session.seed_salt,
        )
        self._rebuild_tables(
            page,
            pg,
            profile,
            cfg,
            step_mm,
            ink,
            s,
            session.ink_color,
            session.pen_width_mm,
            session.seed_salt,
        )
        self._rebuild_short_labels(
            page,
            eff_profile,
            cfg,
            anchors,
            blank_gray,
            blank_s,
            callout_strokes,
            ink,
            s,
            session.ink_color,
            session.pen_width_mm,
            session.seed_salt,
        )
        for b in page.blocks:
            if b.kind == "callout_drawing":
                if b.source_mode == "skip":
                    b.strokes_mm = []
                elif not b.strokes_mm and ink is not None:
                    crop, origin = _crop_mask(ink, b.bbox_mm, s)
                    b.strokes_mm = vectorize_ink_crop(crop, s, origin_mm=origin, min_len_mm=0.4)
            elif b.source_mode == "skip":
                b.strokes_mm = []
                b.overflow_warning = False
                b.collision_warning = False

        page.revision += 1
        page.updated_at = datetime.now(UTC)
        store.set_page(page)
        session.use_pipeline = True
        return page

    # -- lined text ---------------------------------------------------------
    def _rebuild_lined_sections(
        self,
        page: DocumentPagePipeline,
        pg: PageAnalysis,
        profile: HandwritingProfile | None,
        cfg: BaselineGravityConfig,
        step_mm: float,
        ink: np.ndarray | None,
        s: float,
        ink_color: str,
        pen_width_mm: float,
        seed_salt: int,
    ) -> None:
        synth = get_synthesizer()
        lines_by_id = {ln.id: ln for ln in pg.lines}
        sections: dict[str, list[DocumentBlock]] = {}
        for b in page.blocks:
            if b.kind == "lined_text":
                sections.setdefault(b.section_id or f"__solo_{b.id}", []).append(b)

        for raw_sec_blocks in sections.values():
            raw_sec_blocks.sort(
                key=lambda b: (
                    b.row_in_section if b.row_in_section is not None else 999,
                    b.rule_y_mm or 0.0,
                )
            )
            # A printed label («Агрегатирование» inside p0-sec-0) starts its own reflow group so
            # «Назначение» overflow never flows across a printed heading
            sub_groups: list[list[DocumentBlock]] = []
            for b in raw_sec_blocks:
                ln_b = lines_by_id.get(b.line_id or "")
                if (sub_groups and ln_b is not None and ln_b.label_prefix) or not sub_groups:
                    sub_groups.append([b])
                else:
                    sub_groups[-1].append(b)
            for sec_blocks in sub_groups:
                self._rebuild_lined_group(
                    sec_blocks,
                    page,
                    pg,
                    lines_by_id,
                    profile,
                    cfg,
                    step_mm,
                    ink,
                    s,
                    ink_color,
                    pen_width_mm,
                    seed_salt,
                    synth,
                )

    def _rebuild_lined_group(
        self,
        sec_blocks: list[DocumentBlock],
        page: DocumentPagePipeline,
        pg: PageAnalysis,
        lines_by_id: dict[str, DetectedLine],
        profile: HandwritingProfile | None,
        cfg: BaselineGravityConfig,
        step_mm: float,
        ink: np.ndarray | None,
        s: float,
        ink_color: str,
        pen_width_mm: float,
        seed_salt: int,
        synth: Any,
    ) -> None:
        slot_meta: dict[str, tuple[DetectedLine | None, float, float, float]] = {}
        for idx, b in enumerate(sec_blocks):
            ln = lines_by_id.get(b.line_id or "")
            rule_y = ln.y_bottom_mm if ln is not None else (b.rule_y_mm or b.bbox_mm[3])
            b.rule_y_mm = rule_y
            offset = resolve_offset_mm(cfg, b.baseline_override_mm, measured_float_mm=b.measured_float_mm)
            jitter = 0.0
            if cfg.enabled and b.baseline_override_mm is None and profile is not None:
                jitter = line_gravity_jitter(
                    cfg,
                    profile_seed=profile.seed,
                    line_index=ln.row_in_section if ln else idx,
                    seed_salt=seed_salt,
                )
            b.target_baseline_mm = round(rule_y - offset + jitter, 4)
            b.applied_shift_mm = (
                round(b.target_baseline_mm - b.measured_source_baseline_mm, 4)
                if b.measured_source_baseline_mm is not None
                else 0.0
            )
            if ln is not None:
                left_pad = 1.2 if (ln.row_in_section == 0 and ln.label_prefix) else 0.6
                x_start = ln.x0_mm + left_pad
                x_end = ln.x1_mm - 1.5
            else:
                x_start, x_end = b.bbox_mm[0], pg.width_mm - 14.0
            avail = max(15.0, x_end - x_start)
            slot_meta[b.id] = (ln, x_start, x_end, avail)
            b.overflow_warning = False
            b.collision_warning = False
            b.applied_squeeze = 1.0
            if b.source_mode != "synthesize":
                b.rendered_text = ""
            if b.source_mode != "skip":
                b.rendered_with_profile_id = (
                    profile.id if (profile and b.source_mode == "synthesize") else None
                )

        # Vectorize blocks independently
        for b in sec_blocks:
            if b.source_mode != "vectorize":
                continue
            _ln, _xs, x_end, _av = slot_meta[b.id]
            crop, origin = (
                _crop_mask(ink, b.bbox_mm, s) if ink is not None else (np.zeros((1, 1), np.uint8), (0.0, 0.0))
            )
            est = estimate_x_baseline_modal(crop, s, origin_mm=origin)
            raw = vectorize_ink_crop(crop, s, origin_mm=origin, rule_y_mm=b.rule_y_mm, max_bridge_mm=0.45)
            raw = transform_vectorized_strokes(
                raw, baseline_y_mm=est.at(0.5 * (b.bbox_mm[0] + b.bbox_mm[2])) if est else None
            )
            target_y = b.target_baseline_mm or b.bbox_mm[3]
            placed, dy = shift_strokes_to_baseline(raw, est, target_y, deskew=cfg.deskew_line)
            if cfg.enabled and placed:
                # Skeleton centreline sits ~1 px inside the ink bottom edge: fine-align by
                # the modal bottom of the actual vector polylines
                skel_base = estimate_strokes_baseline_mm(placed, fallback_y_mm=target_y)
                if skel_base is not None:
                    fine_dy = target_y - skel_base
                    if abs(fine_dy) <= 0.40:
                        placed = [[(x, round(y + fine_dy, 4)) for x, y in st] for st in placed]
                        dy += fine_dy
            b.strokes_mm = placed
            b.applied_shift_mm = round(dy, 4)
            b.computed_x_height_mm = (
                measure_stroke_x_height_mm(placed, b.target_baseline_mm)
                if b.target_baseline_mm is not None
                else None
            )
            max_x = max((p[0] for st in placed for p in st), default=0.0)
            b.overflow_warning = max_x > x_end + 0.6

        # Synthesize: section_flow groups vs per_line blocks
        flow_blocks = [
            b for b in sec_blocks if b.source_mode == "synthesize" and b.auto_fit_mode == "section_flow"
        ]
        per_line_blocks = [
            b for b in sec_blocks if b.source_mode == "synthesize" and b.auto_fit_mode == "per_line"
        ]

        if profile is not None and flow_blocks:
            joined = " ".join(b.text.strip() for b in flow_blocks if b.text.strip())
            joined = " ".join(joined.split())
            if not joined:
                for b in flow_blocks:
                    b.strokes_mm = []
                    b.rendered_text = ""
            else:
                words, space_w = synth.measure_words_mm(
                    profile, joined, page_index=page.page_index, seed_salt=seed_salt
                )
                # Slight safety margin for per-render size_jitter; pushback below guarantees
                # no word is ever dropped when actual rendered widths differ slightly.
                widths = [max(12.0, slot_meta[b.id][3] * 0.985 - 0.25) for b in flow_blocks]
                packed = _wrap_words_across_slots(words, space_w, widths, squeeze_min=cfg.auto_squeeze_min)
                queue = joined.split(" ")
                n_slots = len(flow_blocks)
                for slot_idx, b in enumerate(flow_blocks):
                    _ln, x_start, x_end, avail = slot_meta[b.id]
                    if not queue:
                        b.strokes_mm = []
                        b.rendered_text = ""
                        continue
                    if slot_idx == n_slots - 1:
                        take = len(queue)
                    else:
                        planned = packed[slot_idx][0].split(" ")
                        take = max(1, min(len(queue), len(planned)))

                    def render_take(
                        n_words: int,
                        min_sq: float = cfg.auto_squeeze_min,
                        queue: list[str] = queue,
                        x_start: float = x_start,
                        b: DocumentBlock = b,
                        avail: float = avail,
                    ):
                        return synth.render(
                            profile,
                            RenderTextRequest(
                                profile_id=profile.id,
                                text=" ".join(queue[:n_words]),
                                x_mm=x_start,
                                baseline_y_mm=b.target_baseline_mm or 0.0,
                                max_width_mm=avail,
                                line_pitch_mm=step_mm,
                                max_lines=1,
                                min_squeeze=min_sq,
                                ink_color=ink_color,
                                pen_width_mm=pen_width_mm,
                                page_index=page.page_index,
                            ),
                            seed_salt=seed_salt,
                        )

                    is_last = slot_idx == n_slots - 1
                    res = render_take(take)
                    if is_last and res.truncated:
                        # NEVER drop words on the final slot: emergency squeeze below the soft
                        # limit keeps the whole paragraph intact and raises overflow_warning.
                        res = render_take(take, 0.55)
                    elif res.truncated and take > 1:
                        rendered_n = len(res.lines[0].text.split()) if res.lines else take - 1
                        take = max(1, min(take - 1, rendered_n))
                        res = render_take(take)
                        while res.truncated and take > 1:
                            take -= 1
                            res = render_take(take)
                    elif (
                        not res.truncated
                        and not is_last
                        and take < len(queue)
                        and res.lines
                        and res.lines[0].applied_squeeze > 0.995
                        and res.lines[0].bbox_mm[2] < x_end - 3.5
                    ):
                        # Lookahead: pull one word up from the next line if it genuinely fits
                        wider = render_take(take + 1)
                        if not wider.truncated and wider.lines:
                            take += 1
                            res = wider
                    consumed = min(take, len(queue))
                    consumed_words = queue[:consumed]
                    queue = queue[consumed:]
                    b.strokes_mm = res.strokes_mm
                    b.rendered_text = res.lines[0].text if res.lines else " ".join(consumed_words)
                    b.computed_x_height_mm = profile.style.x_height_mm
                    if res.lines:
                        b.applied_squeeze = res.lines[0].applied_squeeze
                        right_ink = res.lines[0].bbox_mm[2]
                        b.overflow_warning = bool(
                            (is_last and res.truncated)
                            or (is_last and b.applied_squeeze < cfg.auto_squeeze_min - 0.015)
                            or right_ink > x_end + 0.35
                        )
                    else:
                        b.overflow_warning = is_last and bool(res.truncated)
                if queue:
                    flow_blocks[-1].overflow_warning = True

        if profile is not None:
            for b in per_line_blocks:
                _ln, x_start, x_end, avail = slot_meta[b.id]
                txt = b.text.strip()
                if not txt:
                    b.strokes_mm = []
                    b.rendered_text = ""
                    continue
                res = synth.render(
                    profile,
                    RenderTextRequest(
                        profile_id=profile.id,
                        text=txt,
                        x_mm=x_start,
                        baseline_y_mm=b.target_baseline_mm or 0.0,
                        max_width_mm=avail,
                        line_pitch_mm=step_mm,
                        max_lines=1,
                        min_squeeze=cfg.auto_squeeze_min,
                        ink_color=ink_color,
                        pen_width_mm=pen_width_mm,
                        page_index=page.page_index,
                    ),
                    seed_salt=seed_salt + (b.row_in_section or 0) * 17,
                )
                if res.truncated:
                    res = synth.render(
                        profile,
                        RenderTextRequest(
                            profile_id=profile.id,
                            text=txt,
                            x_mm=x_start,
                            baseline_y_mm=b.target_baseline_mm or 0.0,
                            max_width_mm=avail,
                            line_pitch_mm=step_mm,
                            max_lines=1,
                            min_squeeze=0.55,
                            ink_color=ink_color,
                            pen_width_mm=pen_width_mm,
                            page_index=page.page_index,
                        ),
                        seed_salt=seed_salt + (b.row_in_section or 0) * 17,
                    )
                b.strokes_mm = res.strokes_mm
                b.rendered_text = res.lines[0].text if res.lines else ""
                b.computed_x_height_mm = profile.style.x_height_mm
                if res.lines:
                    b.applied_squeeze = res.lines[0].applied_squeeze
                    right_ink = res.lines[0].bbox_mm[2]
                    b.overflow_warning = bool(
                        res.truncated
                        or b.applied_squeeze < cfg.auto_squeeze_min - 0.015
                        or right_ink > x_end + 0.35
                    )

        active_rows = [b for b in sec_blocks if b.source_mode != "skip"]
        colliding = find_colliding_rows([b.strokes_mm for b in active_rows])
        for idx in colliding:
            active_rows[idx].collision_warning = True

    # -- table text ---------------------------------------------------------
    def _rebuild_tables(
        self,
        page: DocumentPagePipeline,
        pg: PageAnalysis,
        base_profile: HandwritingProfile | None,
        cfg: BaselineGravityConfig,
        step_mm: float,
        ink: np.ndarray | None,
        s: float,
        ink_color: str,
        pen_width_mm: float,
        seed_salt: int,
    ) -> None:
        synth = get_synthesizer()
        cells_by_id = {c.id: c for t in pg.tables for c in t.cells}
        groups: dict[str, list[DocumentBlock]] = {}
        for b in page.blocks:
            if b.kind == "table_text":
                cell = cells_by_id.get(b.cell_id or "")
                tid = cell.table_id if cell is not None else "__default_table"
                groups.setdefault(tid, []).append(b)

        inner_pitch = max(3.9, min(4.75, step_mm * 0.80))
        table_profile = (
            gravity_profile_view(base_profile, inner_pitch, cfg) if base_profile is not None else None
        )
        if table_profile is not None:
            # Table writing is ~15% smaller than ruled body text so 2-line cells breathe
            table_xh = min(table_profile.style.x_height_mm, fit_x_height_mm(inner_pitch, cfg) * 0.94)
            table_profile = table_profile.model_copy(
                update={"style": table_profile.style.model_copy(update={"x_height_mm": round(table_xh, 4)})}
            )

        for tbl_blocks in groups.values():
            by_col: dict[int, DocumentBlock] = {}
            for b in tbl_blocks:
                cell = cells_by_id.get(b.cell_id or "")
                if cell is not None and cell.is_header:
                    b.source_mode = "skip"
                    b.strokes_mm = []
                    continue
                col = cell.col if cell is not None else (b.column_in_cell or 0)
                b.column_in_cell = col
                by_col[col] = b
            if not by_col:
                continue
            pad = cfg.table_padding_mm
            n_pairs = 4
            col_items: dict[int, list[str]] = {}
            col_wrapped: dict[int, list[list[str]]] = {}
            col_geom: dict[int, tuple[TableCell | None, float, float, float, float, float]] = {}
            col_source_starts: dict[int, list[float]] = {}

            for col, b in sorted(by_col.items()):
                cell = cells_by_id.get(b.cell_id or "")
                if cell is not None:
                    cx0, cy0, cx1, cy1 = cell.bbox_mm
                else:
                    cx0, cy0, cx1, cy1 = b.bbox_mm
                x_start = cx0 + pad * 0.85
                x_end = cx1 - pad * 0.85
                avail = max(20.0, x_end - x_start)
                col_geom[col] = (cell, cx0, cy0, cx1, cy1, avail)

                # Cluster measured source line baselines into item start rows (gap > 7.2 mm)
                starts: list[float] = []
                hb_lines = []
                ana = get_analysis_store().get_current()
                if ana is not None:
                    for hb in ana.pages[page.page_index].blocks:
                        if hb.id == b.id:
                            hb_lines = [ln for ln in hb.lines if ln.baseline_y_mm is not None]
                            break
                for ln in sorted(hb_lines, key=lambda x: x.baseline_y_mm or 0.0):
                    by = float(ln.baseline_y_mm or 0.0)
                    if not starts or by - starts[-1] > 7.2:
                        starts.append(by)
                col_source_starts[col] = starts[:n_pairs]

                items = split_numbered_items(b.text, expected=n_pairs) if b.text.strip() else [""] * n_pairs
                if b.text.strip() and not any(items[1:]) and "\n" in b.text:
                    raw_lines = [ln.strip() for ln in b.text.split("\n") if ln.strip()]
                    if 1 < len(raw_lines) <= n_pairs:
                        items = raw_lines + [""] * (n_pairs - len(raw_lines))
                col_items[col] = items
                wrapped_col: list[list[str]] = []
                for k, item in enumerate(items):
                    if not item or table_profile is None:
                        wrapped_col.append([])
                        continue
                    prefix = f"{k + 1}. " if col == 0 else ""
                    words, space_w = synth.measure_words_mm(
                        table_profile,
                        prefix + item,
                        page_index=page.page_index,
                        seed_salt=seed_salt + col * 31,
                    )
                    packed = _wrap_words_across_slots(
                        words, space_w, [avail] * 6, squeeze_min=cfg.auto_squeeze_min
                    )
                    wrapped_col.append([txt for txt, _ in packed if txt])
                col_wrapped[col] = wrapped_col

            pair_counts = [
                max([1] + [len(col_wrapped[col][k]) for col in col_wrapped if k < len(col_wrapped[col])])
                for k in range(n_pairs)
            ]
            first_col = next(iter(col_geom.values()))
            _c, _cx0, top_y, _cx1, bot_y, _av0 = first_col
            first_base = top_y + pad + 1.15
            pair_bases: list[float] = []
            if cfg.table_align_mode == "match_source_y":
                for k in range(n_pairs):
                    vals = [
                        col_source_starts[c][k] for c in col_source_starts if k < len(col_source_starts[c])
                    ]
                    if vals:
                        pair_bases.append(sum(vals) / len(vals) if cfg.table_sync_rows else vals[0])
                    else:
                        pair_bases.append(first_base + k * 10.18)
            elif cfg.table_align_mode == "bottom_gravity":
                pair_gap = 10.0
                spans = [
                    (cnt - 1) * inner_pitch + (pair_gap if k < n_pairs - 1 else 1.8)
                    for k, cnt in enumerate(pair_counts)
                ]
                total_h = sum(spans)
                start0 = max(first_base, (bot_y - pad) - total_h)
                cur = start0
                for k in range(n_pairs):
                    pair_bases.append(cur)
                    cur += (pair_counts[k] - 1) * inner_pitch + pair_gap
            else:  # virtual_grid
                cur = first_base
                for k in range(n_pairs):
                    if k == 0:
                        pair_bases.append(cur)
                    else:
                        prev_span = (pair_counts[k - 1] - 1) * inner_pitch
                        cur = max(cur + 9.95, pair_bases[k - 1] + prev_span + 5.55)
                        pair_bases.append(cur)

            col_bases_map: dict[int, list[float]] = {}
            for col in by_col:
                if cfg.table_sync_rows:
                    col_bases_map[col] = pair_bases
                    continue
                bases_c = list(pair_bases)
                if cfg.table_align_mode == "virtual_grid":
                    cur = first_base
                    for k in range(n_pairs):
                        if k > 0:
                            prev_cnt = max(1, len(col_wrapped[col][k - 1]))
                            cur = max(cur + 9.95, bases_c[k - 1] + (prev_cnt - 1) * inner_pitch + 5.55)
                        bases_c[k] = cur
                if cfg.table_align_mode == "match_source_y" and col_source_starts[col]:
                    src_c = col_source_starts[col]
                    bases_c = [src_c[k] if k < len(src_c) else first_base + k * 10.18 for k in range(n_pairs)]
                col_bases_map[col] = bases_c

            for col, b in sorted(by_col.items()):
                _cell, cx0, cy0, _cx1, cy1, avail = col_geom[col]
                col_bases = col_bases_map[col]
                x_start = cx0 + pad * 0.85
                x_end = cx1 - pad * 0.85
                b.rule_y_mm = round(col_bases[0] + 0.15, 4) if col_bases else None
                b.target_baseline_mm = round(col_bases[0], 4) if col_bases else None
                b.applied_shift_mm = (
                    round(col_bases[0] - b.measured_source_baseline_mm, 4)
                    if col_bases and b.measured_source_baseline_mm is not None
                    else 0.0
                )
                b.overflow_warning = False
                b.collision_warning = False
                b.applied_squeeze = 1.0
                if b.source_mode == "skip":
                    b.strokes_mm = []
                    continue
                if b.source_mode == "vectorize":
                    # Per-source-line modal detection + gravity onto paired grid (or source y)
                    hb = None
                    ana = get_analysis_store().get_current()
                    if ana is not None:
                        hb = next((x for x in ana.pages[page.page_index].blocks if x.id == b.id), None)
                    all_vec: list[list[Point2]] = []
                    placed_rows: list[list[list[Point2]]] = []
                    if hb is not None and ink is not None:
                        src_bases = sorted(
                            [ln.baseline_y_mm for ln in hb.lines if ln.baseline_y_mm is not None]
                        )
                        for li, bln in enumerate(hb.lines):
                            crop, origin = _crop_mask(ink, bln.bbox_mm, s)
                            est = estimate_x_baseline_modal(crop, s, origin_mm=origin)
                            raw = vectorize_ink_crop(crop, s, origin_mm=origin, max_bridge_mm=0.35)
                            if cfg.table_align_mode == "match_source_y" or not cfg.enabled:
                                target_y = (
                                    est.at(0.5 * (bln.bbox_mm[0] + bln.bbox_mm[2])) if est else bln.bbox_mm[3]
                                )
                            else:
                                # Map source line onto nearest item slot on the paired grid
                                src_y = src_bases[li] if li < len(src_bases) else bln.bbox_mm[3]
                                cand_targets = [
                                    col_bases[k] + r * inner_pitch
                                    for k in range(n_pairs)
                                    for r in range(pair_counts[k])
                                ]
                                target_y = (
                                    min(cand_targets, key=lambda ty: abs(ty - src_y))
                                    if cand_targets
                                    else src_y
                                )
                            placed, _dy = shift_strokes_to_baseline(
                                raw, est, target_y, deskew=cfg.deskew_line
                            )
                            placed_rows.append(placed)
                            all_vec.extend(placed)
                    b.strokes_mm = all_vec
                    if find_colliding_rows(placed_rows):
                        b.collision_warning = True
                    ys_all = [p[1] for st in all_vec for p in st]
                    xs_all = [p[0] for st in all_vec for p in st]
                    if ys_all:
                        b.overflow_warning = max(ys_all) > cy1 - 0.7 or bool(
                            xs_all and max(xs_all) > cx1 - 0.5
                        )
                    continue

                if table_profile is None:
                    continue
                b.rendered_with_profile_id = table_profile.id
                b.rendered_text = b.text
                b.computed_x_height_mm = table_profile.style.x_height_mm
                all_strokes: list[list[Point2]] = []
                row_strokes: list[list[list[Point2]]] = []
                squeezes: list[float] = []
                max_right = x_start
                last_bottom = top_y
                for k in range(n_pairs):
                    lines_k = col_wrapped[col][k] if k < len(col_wrapped[col]) else []
                    if not lines_k:
                        continue
                    col_base = col_bases[k]
                    txt = "\n".join(lines_k)
                    res = synth.render(
                        table_profile,
                        RenderTextRequest(
                            profile_id=table_profile.id,
                            text=txt,
                            x_mm=x_start,
                            baseline_y_mm=col_base,
                            max_width_mm=avail,
                            line_pitch_mm=inner_pitch,
                            max_lines=6,
                            min_squeeze=cfg.auto_squeeze_min,
                            ink_color=ink_color,
                            pen_width_mm=pen_width_mm * 0.96,
                            page_index=page.page_index,
                        ),
                        seed_salt=seed_salt + 400 + col * 53 + k * 11,
                    )
                    if res.truncated:
                        res = synth.render(
                            table_profile,
                            RenderTextRequest(
                                profile_id=table_profile.id,
                                text=txt,
                                x_mm=x_start,
                                baseline_y_mm=col_base,
                                max_width_mm=avail,
                                line_pitch_mm=inner_pitch,
                                max_lines=8,
                                min_squeeze=0.55,
                                ink_color=ink_color,
                                pen_width_mm=pen_width_mm * 0.96,
                                page_index=page.page_index,
                            ),
                            seed_salt=seed_salt + 400 + col * 53 + k * 11,
                        )
                    all_strokes.extend(res.strokes_mm)
                    for sl in res.lines:
                        row_strokes.append(
                            [res.strokes_mm[i] for i in sl.stroke_indices if i < len(res.strokes_mm)]
                        )
                        squeezes.append(sl.applied_squeeze)
                        max_right = max(max_right, sl.bbox_mm[2], sl.x1_mm)
                        last_bottom = max(last_bottom, sl.bbox_mm[3])
                    if res.truncated:
                        b.overflow_warning = True
                b.strokes_mm = all_strokes
                if squeezes:
                    b.applied_squeeze = min(squeezes)
                if find_colliding_rows(row_strokes):
                    b.collision_warning = True
                if max_right > x_end + 0.45 or last_bottom > cy1 - max(0.7, pad * 0.35):
                    b.overflow_warning = True

    # -- short labels (legend & diagram) ------------------------------------
    def _rebuild_short_labels(
        self,
        page: DocumentPagePipeline,
        profile: HandwritingProfile | None,
        cfg: BaselineGravityConfig,
        anchors: list[LegendAnchor],
        blank_gray: np.ndarray | None,
        blank_s: float,
        callout_strokes: list[list[list[Point2]]],
        ink: np.ndarray | None,
        s: float,
        ink_color: str,
        pen_width_mm: float,
        seed_salt: int,
    ) -> None:
        synth = get_synthesizer()
        for idx, b in enumerate([x for x in page.blocks if x.kind == "short_label"]):
            b.overflow_warning = False
            b.collision_warning = False
            b.applied_squeeze = 1.0
            if b.source_mode == "skip":
                b.strokes_mm = []
                continue
            anchor = find_legend_anchor(b.bbox_mm, anchors)
            shelf: ShelfAnchor | None = None
            if anchor is not None:
                b.label_role = "legend"
                ref_y = anchor.baseline_y_mm
            else:
                b.label_role = "diagram"
                shelf = detect_leader_shelf(
                    b.bbox_mm,
                    blank_gray=blank_gray,
                    px_per_mm=blank_s,
                    callout_strokes=callout_strokes,
                )
                if shelf is not None:
                    b.shelf_y_mm = round(shelf.y_mm, 4)
                    ref_y = shelf.y_mm
                else:
                    ref_y = b.shelf_y_mm or (b.bbox_mm[3] + 0.5)
            b.rule_y_mm = round(ref_y, 4)
            offset = resolve_offset_mm(cfg, b.baseline_override_mm, measured_float_mm=b.measured_float_mm)
            jitter = 0.0
            if cfg.enabled and b.baseline_override_mm is None and profile is not None:
                jitter = (
                    line_gravity_jitter(
                        cfg, profile_seed=profile.seed, line_index=200 + idx, seed_salt=seed_salt
                    )
                    * 0.5
                )
            b.target_baseline_mm = round(ref_y - offset + jitter, 4)
            b.applied_shift_mm = (
                round(b.target_baseline_mm - b.measured_source_baseline_mm, 4)
                if b.measured_source_baseline_mm is not None
                else 0.0
            )
            src_h = max(1.8, b.bbox_mm[3] - b.bbox_mm[1])
            digit_xh = max(1.05, min(1.68, (src_h + (offset if cfg.enabled else 0.0) * 0.25) / 1.90))
            b.computed_x_height_mm = round(digit_xh, 3)

            if b.source_mode == "vectorize":
                cut_below = (
                    shelf.y_mm - 0.25 if (shelf is not None and shelf.source == "handwritten") else None
                )
                crop, origin = (
                    _crop_mask(ink, b.bbox_mm, s, pad_mm=0.15)
                    if ink is not None
                    else (np.zeros((1, 1), np.uint8), (0.0, 0.0))
                )
                raw = vectorize_ink_crop(
                    crop, s, origin_mm=origin, cut_below_mm=cut_below, min_len_mm=0.10, epsilon_mm=0.045
                )
                if not raw:
                    b.strokes_mm = []
                    continue
                pts = [p for st in raw for p in st]
                rx0, rx1 = min(p[0] for p in pts), max(p[0] for p in pts)
                ry_bot = max(p[1] for p in pts)
                ink_w = max(0.5, rx1 - rx0)
                if anchor is not None:
                    target_right = anchor.dash_x_mm - 1.15
                    dx = (target_right - rx1) if cfg.enabled else 0.0
                elif shelf is not None:
                    target_left = shelf_digit_x(shelf, ink_w, b.bbox_mm)
                    dx = (target_left - rx0) if cfg.enabled else 0.0
                else:
                    dx = 0.0
                dy = (
                    (b.target_baseline_mm - ry_bot)
                    if (cfg.enabled and b.target_baseline_mm is not None)
                    else 0.0
                )
                b.strokes_mm = [[(round(x + dx, 4), round(y + dy, 4)) for x, y in st] for st in raw]
                b.applied_shift_mm = round(dy, 4)
                continue

            txt = b.text.strip()
            if not txt or profile is None:
                b.strokes_mm = []
                continue
            b.rendered_with_profile_id = profile.id
            b.rendered_text = txt
            lbl_profile = profile.model_copy(
                update={
                    "style": profile.style.model_copy(
                        update={"x_height_mm": round(digit_xh, 4), "baseline_jitter": 0.0}
                    )
                }
            )
            # Render at scratch origin, then align by actual ink bbox (accounts for entry/exit bearings)
            res = synth.render(
                lbl_profile,
                RenderTextRequest(
                    profile_id=lbl_profile.id,
                    text=txt,
                    x_mm=20.0,
                    baseline_y_mm=40.0,
                    max_width_mm=30.0,
                    line_pitch_mm=6.0,
                    max_lines=1,
                    ink_color=ink_color,
                    pen_width_mm=pen_width_mm,
                    page_index=page.page_index,
                ),
                seed_salt=seed_salt + 900 + idx * 7,
            )
            if not res.lines or not res.strokes_mm:
                b.strokes_mm = []
                continue
            bb = res.lines[0].bbox_mm
            ink_w = max(0.4, bb[2] - bb[0])
            dx = 0.0
            if cfg.enabled:
                if anchor is not None:
                    target_right = anchor.dash_x_mm - 1.15
                    dx = target_right - bb[2]
                    if bb[0] + dx < anchor.line_bbox_mm[0] - 10.0:
                        b.overflow_warning = True
                elif shelf is not None:
                    target_left = shelf_digit_x(shelf, ink_w, b.bbox_mm)
                    dx = target_left - bb[0]
            # Align by actual ink foot: descender-free short labels (digits 1..6) sit their exact
            # ink bottom on the target baseline — identical to the vectorize branch (`ry_bot`).
            if not any(c in "уУрРфФцЦщЩдДзЗ" for c in txt):
                all_y = [p[1] for st in res.strokes_mm for p in st]
                modal_foot = float(max(all_y)) if all_y else res.lines[0].baseline_y_mm
            else:
                modal_foot = estimate_strokes_baseline_mm(
                    res.strokes_mm, fallback_y_mm=res.lines[0].baseline_y_mm
                )
            dy = (b.target_baseline_mm - modal_foot) if cfg.enabled else 0.0
            b.strokes_mm = [[(round(x + dx, 4), round(y + dy, 4)) for x, y in st] for st in res.strokes_mm]


_engine = PagePipelineEngine()


def rebuild_existing_pipeline_pages() -> list[int]:
    """Re-render already-built pipeline pages after gravity / profile changes (never on bare session)."""
    from backend.app.services.pdf_analyzer.store import get_analysis_store as _gas

    if _gas().get_current() is None:
        return []
    pages = get_pipeline_store().list_pages()
    if not pages:
        return []
    engine = get_pipeline_engine()
    done: list[int] = []
    import logging

    log = logging.getLogger(__name__)
    for p in pages:
        try:
            engine.rebuild_page(p)
            done.append(p)
        except (ValueError, IndexError):
            log.exception("rebuild_existing_pipeline_pages failed on page %s", p)
            continue
    return done


def get_pipeline_engine() -> PagePipelineEngine:
    return _engine
