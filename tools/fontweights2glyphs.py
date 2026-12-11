#!/usr/bin/env python3
"""Собрать библиотеку «красивый почерк» из вариативного шрифта Caveat.

Три начертания (wght 400/530/680) дают три РАЗНЫЕ формы каждой буквы с
одинаковой топологией штрихов — писатель морфит между ними, поэтому
повторные буквы никогда не одинаковы. Штрихи ресемплируются до 28 точек.
Добавляются точки пера, касательные, точки ё/й и флажок «т».

Запуск: .venv/bin/python tools/fontweights2glyphs.py
"""
import json
import math
import os
import random
import sys
import tempfile

sys.path.insert(0, "tools")
from glyph_skeleton import build  # noqa: E402
from fontTools.ttLib import TTFont  # noqa: E402
from fontTools.varLib.instancer import instantiateVariableFont  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = os.path.join(ROOT, "tools", "glyphs_src", "fonts", "Caveat.ttf")
OUT = os.path.join(ROOT, "handwriter", "assets", "glyphs", "pen_real.json")
WEIGHTS = (400, 530, 680)
N_PTS = 28


def smooth(poly, passes=3, window=9):
    """Скругление углов (Chaikin) — убирает угловатость скелета,
    не схлопывая короткие штрихи (скользящее среднее на них разрушало формы)."""
    pts = [tuple(p) for p in poly]
    if len(pts) < 3:
        return [[p[0], p[1]] for p in pts]
    for _ in range(passes):
        out = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            out.append((a[0] * 0.75 + b[0] * 0.25, a[1] * 0.75 + b[1] * 0.25))
            out.append((a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75))
        out.append(pts[-1])
        pts = out
    return [[p[0], p[1]] for p in pts]

DOTS_NEED = {"ё": 2, "Ё": 2, "й": 1, "Й": 1}


def resample(points, n):
    if len(points) == 1:
        return points * n
    seg = [0.0]
    for a, b in zip(points, points[1:]):
        seg.append(seg[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    total = seg[-1] or 1.0
    out = []
    j = 0
    for i in range(n):
        t = total * i / (n - 1)
        while j < len(seg) - 2 and seg[j + 1] < t:
            j += 1
        span = (seg[j + 1] - seg[j]) or 1.0
        u = (t - seg[j]) / span
        out.append([
            round(points[j][0] + (points[j + 1][0] - points[j][0]) * u, 4),
            round(points[j][1] + (points[j + 1][1] - points[j][1]) * u, 4),
        ])
    return out


def unit_tangent(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    return [dx / n, dy / n]


def _finish_form(ch, strokes, body, idx):
    """Точки пера, касательные, метки и флажок «т» — для готовых штрихов."""
    all_pts = [p for f in strokes for p in f["p"]]
    x0 = min(p[0] for p in all_pts)
    x1 = max(p[0] for p in all_pts)
    entry = body[0]["p"][0]
    exit_ = body[-1]["p"][-1]

    def near_baseline(pt):
        return -0.2 <= pt[1] <= 0.55

    if not near_baseline(entry):
        cand = [p for p in all_pts if near_baseline(p) and
                p[0] <= (x1 - x0) * 0.45] or all_pts
        entry = min(cand, key=lambda q: (q[0], abs(q[1] - 0.20)))
    if not near_baseline(exit_):
        cand = [p for p in all_pts if near_baseline(p) and
                p[0] >= (x1 - x0) * 0.45] or all_pts
        exit_ = min(cand, key=lambda q: (-q[0], abs(q[1] - 0.20)))

    first, last = body[0]["p"], body[-1]["p"]
    in_dir = unit_tangent(first[0], first[min(3, len(first) - 1)])
    out_dir = unit_tangent(last[max(0, len(last) - 4)], last[-1])

    rg = random.Random(f"{ch}-{idx}")
    body_top = max((p[1] for f in body for p in f["p"]), default=0.9)
    body_w = max((p[0] for f in strokes for p in f["p"]), default=0.8)

    need = DOTS_NEED.get(ch, 0) - sum(1 for f in strokes if f["k"] == "dot")
    for _ in range(need):
        if ch.lower() == "й":
            cx, cy = body_w * 0.5 + rg.uniform(-0.06, 0.06), body_top + 0.24
            arc = [[round(cx - 0.16 + 0.064 * i, 4),
                    round(cy + 0.02 + 0.07 * (1 - (2 * i / 5 - 1) ** 2), 4)]
                   for i in range(6)]
            strokes.append({"k": "main", "w": 0.9, "p": arc})
            need -= 1
    if need > 0:
        xs_pos = [body_w * 0.28, body_w * 0.70]
        for k in range(need):
            cx = xs_pos[k % 2] + rg.uniform(-0.05, 0.05)
            cy = body_top + 0.30 + rg.uniform(0.0, 0.10)
            strokes.append({
                "k": "dot", "w": 1.35,
                "p": [[round(cx, 4), round(cy, 4)],
                      [round(cx + 0.03, 4), round(cy + 0.02, 4)]],
            })

    if ch.lower() == "т":
        def has_bar(frm):
            for f in frm:
                ys = [p[1] for p in f["p"]]
                xs = [p[0] for p in f["p"]]
                if (max(xs) - min(xs)) > 0.45 * body_w and \
                   (max(ys) - min(ys)) < 0.45 and min(ys) > 0.30:
                    return True
            return False

        if not has_bar(strokes):
            fy = body_top + 0.02 + rg.uniform(0.0, 0.03)
            flag = []
            for i in range(9):
                t = i / 8
                fx = 0.14 * body_w + 0.70 * body_w * t
                flag.append([round(fx, 4),
                             round(fy + 0.018 * math.sin(t * math.pi * 2.0), 4)])
            strokes.append({"k": "main", "w": 0.85, "p": flag})

    adv_eff = max(0.35, (x1 - x0) + 0.24)
    return {
        "adv": round(adv_eff, 4),
        "entry": [round(entry[0], 4), round(entry[1], 4)],
        "exit": [round(exit_[0], 4), round(exit_[1], 4)],
        "entry_dir": [round(in_dir[0], 3), round(in_dir[1], 3)],
        "exit_dir": [round(out_dir[0], 3), round(out_dir[1], 3)],
        "join_in": True,
        "join_out": True,
        "strokes": strokes,
    }


def main():
    font_path = sys.argv[1] if len(sys.argv) > 1 else FONT
    out_path = sys.argv[2] if len(sys.argv) > 2 else OUT
    name = os.path.basename(font_path).replace(".ttf", "")
    merged = {}
    tmpdir = tempfile.mkdtemp()

    for w in WEIGHTS:
        f = TTFont(font_path)
        try:
            instantiateVariableFont(f, {"wght": w}, inplace=True)
        except Exception:
            pass  # не вариативный — берём как есть
        path = os.path.join(tmpdir, f"{name}{w}.ttf")
        f.save(path)
        data = build(path)
        glyphs = data.get("glyphs", data)
        for ch, forms in glyphs.items():
            merged.setdefault(ch, []).extend(forms)

    chars = {}
    for ch, forms in merged.items():
        out_forms = []
        for form in forms:
            strokes = []
            for st in form.get("strokes", []):
                pts = resample(smooth(st["p"], passes=3), N_PTS)
                strokes.append({"k": st.get("k", "main"),
                                "w": st.get("w", 1.0), "p": pts})
            if not strokes:
                continue
            body = [f for f in strokes if f["k"] == "main"] or strokes
            out_forms.append(_finish_form(ch, strokes, body, len(out_forms)))
        if out_forms:
            chars[ch] = out_forms

    # «братья» форм: у одноначертанных шрифтов всего 2 разных варианта —
    # добавляем слегка подправленные копии, чтобы морфинг всегда работал
    for ch, fl in list(chars.items()):
        extra = []
        for i, form in enumerate(fl[:6]):
            for sib in (1, 2):
                rg = random.Random(f"sib-{ch}-{i}-{sib}")
                sx = 1.0 + rg.uniform(-0.05, 0.05)
                sy = 1.0 + rg.uniform(-0.05, 0.05)
                rot = rg.uniform(-0.05, 0.05)
                cos_r, sin_r = math.cos(rot), math.sin(rot)
                strokes = []
                for st in form["strokes"]:
                    pts = []
                    for x, y in st["p"]:
                        x, y = x * sx + rg.uniform(-0.012, 0.012), \
                               y * sy + rg.uniform(-0.012, 0.012)
                        xr, yr = x - 0.45, y - 0.1
                        pts.append([round(0.45 + xr * cos_r - yr * sin_r, 4),
                                    round(0.1 + xr * sin_r + yr * cos_r, 4)])
                    strokes.append({"k": st["k"], "w": st["w"], "p": pts})
                body = [f for f in strokes if f["k"] == "main"] or strokes
                extra.append(_finish_form(ch, strokes, body, 100 + i * 2 + sib))
        chars[ch] = fl + extra

    # недостающие символы (пунктуация) — из запасной библиотеки Caveat
    fb_path = os.path.join(ROOT, "tools", "glyphs_src", "pen_caveat.json")
    if os.path.exists(fb_path):
        fb = json.load(open(fb_path, encoding="utf-8")).get("glyphs", {})
        for ch, forms in fb.items():
            if ch not in chars and forms and not forms[0].get("space"):
                chars[ch] = forms

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"style": f"{name.lower()}-weights", "units": "x-height",
                   "glyphs": chars}, f, ensure_ascii=False, separators=(",", ":"))
    n = sum(len(v) for v in chars.values())
    print(f"{out_path}: {len(chars)} символов, {n} форм "
          f"({len(WEIGHTS)} начертания {name}, морф-готовые, сглаженные)")


if __name__ == "__main__":
    main()
