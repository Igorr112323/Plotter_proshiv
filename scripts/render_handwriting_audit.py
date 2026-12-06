"""Stage 3 visual audit: 4 PNG sheets in docs/previews/ for human eye inspection.

  1. audit_alphabet.png          — all 158 chars, stroke order numbers, green entry / red exit dots
  2. audit_allographs.png        — key chars' allographs isolated AND in ligature context
  3. audit_5_profiles.png        — 5 generated «people» writing the exact KRN-2.1 sentence @ 5.69 mm
  4. audit_repeats_and_sheet.png — repeats/ligature torture test + real samples/blank.pdf overlay

Bundled Tinos-Regular.ttf is used ONLY for panel captions via PIL — never for handwriting strokes.
"""

from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path

import cv2
import fitz
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.services.handwriting.bezier import flatten_stroke  # noqa: E402
from backend.app.services.handwriting.glyphs import get_glyph_library  # noqa: E402
from backend.app.services.handwriting.models import (  # noqa: E402
    CommitProfileRequest,
    DemoSheetRequest,
    GenerateProfileRequest,
    HandwritingProfile,
    RenderTextRequest,
    StyleParams,
)
from backend.app.services.handwriting.registry import ARCHETYPES, ProfileRegistry  # noqa: E402
from backend.app.services.handwriting.sheet_synthesis import render_demo_sheet  # noqa: E402
from backend.app.services.handwriting.synthesizer import get_synthesizer  # noqa: E402

OUT_DIR = ROOT / "docs" / "previews"
FONT_PATH = ROOT / "backend" / "data" / "fonts" / "Tinos-Regular.ttf"
KRN_SENTENCE = (
    "предназначена для скашивания высокоурожайных и полеглых трав, "
    "а также мелкого кустарника с укладкой скошенной массы в прокос. "
    "МТЗ-80/82, Т-40, ВОМ 540 об/мин (40–80 мм), 65 м/с, 3000 Н, до 7°"
)
INK_BGR = (153, 63, 30)  # #1E3F99 in BGR


class Labels:
    """Batch Cyrillic captions on a transparent PIL layer, composited once at save time."""

    def __init__(self, width: int, height: int) -> None:
        self.layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.layer)
        self._fonts: dict[int, ImageFont.FreeTypeFont] = {}

    def font(self, size: int) -> ImageFont.FreeTypeFont:
        if size not in self._fonts:
            self._fonts[size] = ImageFont.truetype(str(FONT_PATH), size)
        return self._fonts[size]

    def text(
        self,
        xy: tuple[float, float],
        s: str,
        size: int = 16,
        color: tuple[int, int, int] = (45, 45, 50),
    ) -> None:
        self.draw.text(xy, s, font=self.font(size), fill=(*color, 255))

    def save(self, img_bgr: np.ndarray, path: Path) -> None:
        base = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)).convert("RGBA")
        out = Image.alpha_composite(base, self.layer).convert("RGB")
        out.save(path)
        print(f"wrote {path.relative_to(ROOT)} ({out.width}x{out.height})")


def mm_to_px(
    strokes: list[list[tuple[float, float]]],
    *,
    px_per_mm: float,
    ox_px: float = 0.0,
    oy_px: float = 0.0,
) -> list[np.ndarray]:
    out: list[np.ndarray] = []
    for s in strokes:
        if len(s) < 2:
            continue
        arr = np.asarray(s, dtype=np.float64)
        arr[:, 0] = arr[:, 0] * px_per_mm + ox_px
        arr[:, 1] = arr[:, 1] * px_per_mm + oy_px
        out.append(np.rint(arr).astype(np.int32))
    return out


def draw_mm_strokes(
    img: np.ndarray,
    strokes: list[list[tuple[float, float]]],
    *,
    px_per_mm: float,
    ox_px: float = 0.0,
    oy_px: float = 0.0,
    color: tuple[int, int, int] = INK_BGR,
    width_mm: float = 0.38,
) -> None:
    from backend.app.services.handwriting.raster_ink import draw_physical_ink

    draw_physical_ink(
        img,
        strokes,
        px_per_mm=px_per_mm,
        ox_px=ox_px,
        oy_px=oy_px,
        color=color,
        width_mm=width_mm,
        opacity=1.0,
    )


def downsample(img: np.ndarray, factor: int) -> np.ndarray:
    if factor <= 1:
        return img
    h, w = img.shape[:2]
    return cv2.resize(img, (w // factor, h // factor), interpolation=cv2.INTER_AREA)


# ---------------------------------------------------------------------------
# 1. Alphabet grid with stroke numbers + entry/exit dots
# ---------------------------------------------------------------------------


def audit_alphabet() -> None:
    lib = get_glyph_library()
    style = StyleParams()
    ss = 2
    unit = 32.0
    cw, chh = 126, 158
    cols = 12
    groups: list[tuple[str, list[str]]] = [
        ("Кириллица строчная а–я, ё", [c for c in "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"]),
        ("Кириллица прописная А–Я, Ё", [c for c in "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"]),
        ("Латиница a–z / A–Z", [c for c in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"]),
        ("Цифры 0–9 и знаки", [c for c in "0123456789.,;:!?–—-()/«»\"'№%°+=*×²³_[]"]),
    ]
    total_rows = sum(math.ceil(len(chars) / cols) + 1 for _, chars in groups)
    W = (cols * cw + 24) * ss
    H = (total_rows * chh + 60) * ss
    img = np.full((H, W, 3), 244, np.uint8)
    labels = Labels(W, H)
    labels.text(
        (24, 16), "InkFlow Studio · Аудит монолинейного алфавита (158 символов, прописные примитивы)", 30
    )
    y_cursor = 58
    slant = style.slant_deg
    tan_s = math.tan(math.radians(slant))

    def pt(x: float, y: float, ox: float, oy: float) -> tuple[int, int]:
        xs = x * style.aspect_ratio + tan_s * (-y)
        return (round((ox + xs * unit) * ss), round((oy + y * unit) * ss))

    for title, chars in groups:
        labels.text((20 * ss, (y_cursor - 24) * ss), title, 22, (0, 102, 214))
        for idx, ch in enumerate(chars):
            entry = lib.get(ch)
            if entry is None:
                continue
            r, c = divmod(idx, cols)
            xc = 12 + c * cw
            yc = y_cursor + r * chh
            cv2.rectangle(
                img,
                (xc * ss, yc * ss),
                ((xc + cw - 4) * ss, (yc + chh - 4) * ss),
                (255, 255, 255),
                -1,
            )
            ox = xc + 38
            oy = yc + 108
            for gy, col in (
                (-2.05, (225, 222, 222)),
                (-1.0, (205, 205, 210)),
                (0.0, (150, 180, 235)),
                (1.05, (225, 222, 222)),
            ):
                cv2.line(
                    img, pt(-0.55, gy, ox, oy), pt(2.05, gy, ox, oy), col, 2 if gy == 0.0 else 1, cv2.LINE_AA
                )
            allo = entry.get_allograph()
            body, post = lib.resolve_allograph_strokes(allo, style)
            palette = [(185, 65, 30), (200, 120, 25), (60, 150, 80), (160, 60, 175)]
            for s_i, st in enumerate(body):
                flat = flatten_stroke(st, tolerance_mm=0.012, max_seg_mm=0.35)
                pts = [pt(x, y, ox, oy) for x, y in flat]
                if len(pts) >= 2:
                    cv2.polylines(
                        img, [np.array(pts, np.int32)], False, palette[s_i % len(palette)], 3, cv2.LINE_AA
                    )
                    if s_i > 0:
                        labels.text(
                            (pts[0][0] - 6, pts[0][1] - 18),
                            str(s_i + 1),
                            14,
                            (190, 60, 20),
                        )
            for pst in post:
                pts = [pt(x, y, ox, oy) for x, y in flatten_stroke(pst, tolerance_mm=0.012, max_seg_mm=0.35)]
                if len(pts) >= 2:
                    cv2.polylines(img, [np.array(pts, np.int32)], False, (0, 150, 190), 3, cv2.LINE_AA)
            en = pt(*allo.entry, ox, oy)
            ex = pt(*allo.exit, ox, oy)
            cv2.circle(img, en, 5, (60, 180, 70), -1, cv2.LINE_AA)
            cv2.circle(img, ex, 5, (40, 40, 220), -1, cv2.LINE_AA)
            shown = "␣" if ch == " " else ch
            labels.text(((xc + 8) * ss, (yc + 6) * ss), f"{shown} · {allo.id}", 15, (70, 70, 78))
            labels.text(((xc + 8) * ss, (yc + chh - 26) * ss), entry.name, 14, (110, 110, 115))
        y_cursor += (math.ceil(len(chars) / cols) + 1) * chh
    labels.save(img, OUT_DIR / "audit_alphabet.png")


# ---------------------------------------------------------------------------
# 2. Allographs isolated + in context
# ---------------------------------------------------------------------------


def audit_allographs() -> None:
    lib = get_glyph_library()
    syn = get_synthesizer()
    key_chars = list("тдгвбру зкпеаимншля".replace(" ", "")) + list("АВДКМТ") + list("1247")
    key_chars = [c for c in key_chars if lib.get(c) and len(lib.get(c).allographs) >= 3]
    max_allos = max(len(lib.get(c).allographs) for c in key_chars)
    ss = 2
    row_h = 88
    col_w = 235
    left_w = 70
    W = (left_w + max_allos * col_w + 24) * ss
    H = (len(key_chars) * row_h + 64) * ss
    img = np.full((H, W, 3), 248, np.uint8)
    labels = Labels(W, H)
    labels.text((20, 14), "Аллографы ключевых букв: изолированно и в слитном контексте «…о{ч}а / а{ч}о…»", 26)

    for r, ch in enumerate(key_chars):
        entry = lib.get(ch)
        assert entry is not None
        y0 = 56 + r * row_h
        cv2.line(img, (0, y0 * ss), (W, y0 * ss), (225, 225, 230), 2)
        labels.text((18, (y0 + 24) * ss), ch, 30, (0, 102, 214))
        for c, allo in enumerate(entry.allographs[:max_allos]):
            xc = left_w + c * col_w + 8
            cv2.rectangle(
                img,
                (xc * ss, (y0 + 4) * ss),
                ((xc + col_w - 8) * ss, (y0 + row_h - 4) * ss),
                (255, 255, 255),
                -1,
            )
            style = StyleParams(slant_deg=16.0, x_height_mm=2.05, connectivity=0.95, pen_lift_pause_prob=0.0)
            prof = HandwritingProfile(
                id="audit",
                name="audit",
                seed=100 + r * 10 + c,
                style=style,
                allograph_signature={ch: allo.id},
                allograph_weights={ch: {allo.id: 1.0}},
            )
            if ch.isupper():
                ctx = f"М{ch}а Ма{ch}"
            elif ch.isdigit():
                ctx = f"{ch}{ch} 2{ch}5"
            else:
                ctx = f"а{ch}о о{ch}а {ch}{ch}"
            res = syn.render(
                prof,
                RenderTextRequest(
                    profile_id="audit",
                    text=ctx,
                    x_mm=0.0,
                    baseline_y_mm=0.0,
                    max_width_mm=110.0,
                    max_lines=1,
                    baseline_wave_amp=0.0,
                ),
            )
            # place at px_per_mm = 7.5 (logical) * ss
            px_mm = 7.2 * ss
            base_y = (y0 + 56) * ss
            x_px = (xc + 12) * ss
            cv2.line(
                img,
                (x_px, int(base_y)),
                (x_px + int(90 * px_mm), int(base_y)),
                (175, 195, 235),
                1,
                cv2.LINE_AA,
            )
            draw_mm_strokes(
                img,
                res.strokes_mm,
                px_per_mm=px_mm,
                ox_px=x_px,
                oy_px=base_y,
                width_mm=0.34,
            )
            labels.text(((xc + 8) * ss, (y0 + 6) * ss), f"{allo.id} — {allo.label}", 14, (90, 90, 96))
    labels.save(img, OUT_DIR / "audit_allographs.png")


# ---------------------------------------------------------------------------
# 3. Five generated people writing the KRN sentence on 5.69 mm ruled lines
# ---------------------------------------------------------------------------


def generate_five_profiles(tmp_dir: Path) -> list[HandwritingProfile]:
    reg = ProfileRegistry(tmp_dir / "audit_profiles.db")
    profiles: list[HandwritingProfile] = []
    for key in ARCHETYPES:
        resp = reg.generate(GenerateProfileRequest(archetype=key, candidates=128, seed=20261205))
        committed = reg.commit(resp.profile.id, CommitProfileRequest(project_name="Аудит КРН-2.1"))
        assert committed is not None
        profiles.append(committed)
    reg.close()
    return profiles


def _draw_ruled_panel(
    panel_w: int,
    panel_h: int,
    *,
    px_mm: float,
    lines_y_mm: list[float],
    x0_mm: float,
    x1_mm: float,
) -> np.ndarray:
    panel = np.full((panel_h, panel_w, 3), 255, np.uint8)
    for y_mm in lines_y_mm:
        y = round(y_mm * px_mm)
        cv2.line(
            panel,
            (round(x0_mm * px_mm), y),
            (round(x1_mm * px_mm), y),
            (190, 205, 235),
            max(1, round(0.16 * px_mm)),
            cv2.LINE_AA,
        )
    return panel


def audit_5_profiles(tmp_dir: Path) -> None:
    profiles = generate_five_profiles(tmp_dir)
    syn = get_synthesizer()
    ss = 2
    px_mm = 8.2 * ss  # ~208 DPI * 2x supersample
    x0_mm, max_w_mm = 12.0, 182.0
    pitch = 5.69
    panel_w = round(206.0 * px_mm)
    out_panels: list[np.ndarray] = []
    panel_labels: list[tuple[str, str]] = []

    for p in profiles:
        req = RenderTextRequest(
            profile_id=p.id,
            text=KRN_SENTENCE,
            x_mm=x0_mm,
            baseline_y_mm=10.0,
            max_width_mm=max_w_mm,
            line_pitch_mm=pitch,
            max_lines=5,
            pen_width_mm=0.38,
            flatten_tolerance_mm=0.10,
        )
        res = syn.render(p, req)
        n_lines = max(3, len(res.lines))
        top_mm = 2.5
        lines_y = [top_mm + 10.0 + i * pitch + 1.15 for i in range(n_lines)]
        height_mm = top_mm + 10.0 + (n_lines - 1) * pitch + 4.5
        panel_h = round(height_mm * px_mm)
        panel = _draw_ruled_panel(panel_w, panel_h, px_mm=px_mm, lines_y_mm=lines_y, x0_mm=6.0, x1_mm=200.0)
        draw_mm_strokes(
            panel,
            res.strokes_mm,
            px_per_mm=px_mm,
            ox_px=0,
            oy_px=round(top_mm * px_mm),
            width_mm=0.38,
        )
        header = (
            f"{p.name}  ·  наклон {p.style.slant_deg:.1f}°  ·  x-height {p.style.x_height_mm:.2f} мм  ·  "
            f"ширина {p.style.aspect_ratio:.2f}  ·  слитность {p.style.connectivity:.2f}  ·  "
            f"уникальность {p.uniqueness_score:.0f}%"
        )
        sig_t = p.allograph_signature.get("т")
        sig_d = p.allograph_signature.get("д")
        sig_r = p.allograph_signature.get("р")
        sub = (
            f"Pen Down {res.metrics.pen_down_mm:.0f} мм · Pen Up {res.metrics.pen_up_mm:.0f} мм · "
            f"подъёмов {res.metrics.lift_count} · {res.metrics.elapsed_ms:.0f} мс · "
            f"т={sig_t}, д={sig_d}, р={sig_r}"
        )
        panel_labels.append((header, sub))
        out_panels.append(downsample(panel, ss))

    gap = 66
    margin = 18
    total_h = 50 + sum(p.shape[0] + 44 + gap for p in out_panels) + 20
    canvas = np.full((total_h, out_panels[0].shape[1] + 2 * margin, 3), 240, np.uint8)
    labels = Labels(canvas.shape[1], canvas.shape[0])
    labels.text(
        (margin, 12),
        "5 сгенерированных почерков · фраза из тетради КРН-2.1 · реальный масштаб (линовка 5.69 мм)",
        26,
    )
    y = 50
    for panel, (h1, h2) in zip(out_panels, panel_labels, strict=True):
        labels.text((margin, y - 2), h1, 19, (29, 29, 31))
        labels.text((margin, y + 22), h2, 15, (110, 110, 115))
        py = y + 44
        cv2.rectangle(
            canvas,
            (margin - 1, py - 1),
            (margin + panel.shape[1], py + panel.shape[0]),
            (215, 215, 220),
            1,
        )
        canvas[py : py + panel.shape[0], margin : margin + panel.shape[1]] = panel
        y = py + panel.shape[0] + gap
    labels.save(canvas, OUT_DIR / "audit_5_profiles.png")


# ---------------------------------------------------------------------------
# 4. Repeats & ligatures torture test + real KRN blank.pdf sheet overlay
# ---------------------------------------------------------------------------


def audit_repeats_and_sheet(tmp_dir: Path) -> None:
    profiles = generate_five_profiles(tmp_dir / "rep")
    prof = profiles[0]
    prof = prof.model_copy(
        update={"style": prof.style.model_copy(update={"x_height_mm": 2.10, "connectivity": 0.88})}
    )
    syn = get_synthesizer()
    ss = 2
    px_mm = 8.2 * ss

    torture_lines = [
        "длинношеее, масса, рассыпанный, компрессор, приёмник,",
        "ам-ал-им-оя-шл   он ол ом оя во вл вм бо шл мл лм яя",
        "111 222 333 444 777   нн мм сс ии шш пп тт дд уу аа",
        "Съешь ещё этих мягких французских булок, да выпей чаю — 1234567890!",
    ]
    top_lines_y = [12.0 + i * 6.4 for i in range(len(torture_lines))]
    top_h_mm = 12.0 + len(torture_lines) * 6.4 + 8.0
    top = _draw_ruled_panel(
        round(206.0 * px_mm),
        round(top_h_mm * px_mm),
        px_mm=px_mm,
        lines_y_mm=[y + 1.15 for y in top_lines_y],
        x0_mm=6.0,
        x1_mm=200.0,
    )
    for i, txt in enumerate(torture_lines):
        res = syn.render(
            prof,
            RenderTextRequest(
                profile_id=prof.id,
                text=txt,
                x_mm=10.0,
                baseline_y_mm=top_lines_y[i],
                max_width_mm=188.0,
                max_lines=1,
                pen_width_mm=0.38,
            ),
            seed_salt=i * 31,
        )
        draw_mm_strokes(top, res.strokes_mm, px_per_mm=px_mm, width_mm=0.38)
    top_small = downsample(top, ss)

    # Real KRN blank PDF as background at 150 DPI-equivalent scale
    blank_pdf = ROOT / "samples" / "blank.pdf"
    demo = render_demo_sheet(prof, DemoSheetRequest(profile_id=prof.id, include_table=True))
    sheet_w_mm, sheet_h_mm = demo.width_mm, demo.height_mm
    sheet_px_mm = px_mm
    with fitz.open(blank_pdf) as doc:
        zoom = sheet_px_mm / (72.0 / 25.4)
        pix = doc.load_page(0).get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        sheet = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).copy()
        sheet = cv2.cvtColor(sheet, cv2.COLOR_RGB2BGR)
    target_w = round(sheet_w_mm * sheet_px_mm)
    target_h = round(sheet_h_mm * sheet_px_mm)
    sheet = cv2.resize(sheet, (target_w, target_h), interpolation=cv2.INTER_AREA)
    draw_mm_strokes(
        sheet, demo.strokes_mm, px_per_mm=sheet_px_mm, width_mm=demo_float_pen_width(), color=INK_BGR
    )
    sheet_small = downsample(sheet, ss)

    # Zoomed inset of repeats «ам-ал-им-оя-шл» & «111 222 333 444 777» at 2.4x for loop guard check
    zoom_text = "ам-ал-им-оя-шл   длинношеее масса   111 222 333 444 777"
    zres = syn.render(
        prof,
        RenderTextRequest(
            profile_id=prof.id,
            text=zoom_text,
            x_mm=0.0,
            baseline_y_mm=0.0,
            max_width_mm=80.0,
            max_lines=1,
            pen_width_mm=0.42,
        ),
        seed_salt=999,
    )
    z_px_mm = px_mm * 2.2
    z_w = round(88.0 * z_px_mm)
    z_h = round(16.0 * z_px_mm)
    zimg = np.full((z_h, z_w, 3), 255, np.uint8)
    cv2.line(
        zimg, (round(2 * z_px_mm), round(6 * z_px_mm)), (z_w - 20, round(6 * z_px_mm)), (175, 195, 235), 2
    )
    draw_mm_strokes(
        zimg,
        zres.strokes_mm,
        px_per_mm=z_px_mm,
        ox_px=round(2.0 * z_px_mm),
        oy_px=round(6.0 * z_px_mm),
        width_mm=0.42,
    )
    z_small = downsample(zimg, ss)

    margin = 18
    canvas_w = max(top_small.shape[1], sheet_small.shape[1], z_small.shape[1]) + 2 * margin
    canvas_h = 56 + top_small.shape[0] + 90 + z_small.shape[0] + 80 + sheet_small.shape[0] + margin
    canvas = np.full((canvas_h, canvas_w, 3), 240, np.uint8)
    labels = Labels(canvas_w, canvas_h)
    labels.text((margin, 14), "Повторы, лигатуры и пробный синтез на реальном бланке «Косилка КРН-2.1»", 26)

    y = 52
    canvas[y : y + top_small.shape[0], margin : margin + top_small.shape[1]] = top_small
    y += top_small.shape[0] + 14
    labels.text(
        (margin, y),
        "Увеличение 2.2×: крючок перед л/м/я, соединения после о/в, петли ≥ 0.35 мм (без клякс пера 0.5 мм)",
        18,
        (60, 60, 66),
    )
    y += 30
    canvas[y : y + z_small.shape[0], margin : margin + z_small.shape[1]] = z_small
    y += z_small.shape[0] + 16
    labels.text(
        (margin, y),
        f"samples/blank.pdf · шаг {5.69:.2f} мм · подъём над «___» {demo.float_above_line_mm:.2f} мм · "
        f"{demo.metrics.stroke_count} штрихов · Pen Down {demo.metrics.pen_down_mm:.0f} мм · "
        f"Pen Up {demo.metrics.pen_up_mm:.0f} мм",
        18,
        (60, 60, 66),
    )
    y += 28
    canvas[y : y + sheet_small.shape[0], margin : margin + sheet_small.shape[1]] = sheet_small
    labels.save(canvas, OUT_DIR / "audit_repeats_and_sheet.png")


def demo_float_pen_width() -> float:
    return 0.36


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="inkflow_audit_") as td:
        tmp = Path(td)
        audit_alphabet()
        audit_allographs()
        audit_5_profiles(tmp / "five")
        audit_repeats_and_sheet(tmp / "repeats")


if __name__ == "__main__":
    main()
