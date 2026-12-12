#!/usr/bin/env python3
"""Реальные траектории пера (Russian Handwritings Tracked) -> библиотека глифов.

Датасет: github.com/Skvayzer/russian_handwritings_tracked
  w_N_M/<char>        — координаты "x1","y1","x2","y2",...
  w_N_M/<char>_times  — паузы между точками (мс); по паузам разделяем штрихи

Один писатель = один почерк. Нормализация по сессии: базовая линия и
высота строчных вычисляются медианой, координаты приводятся к единицам
высоты строчной (x-height), y вверх, базис y=0.
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from font2glyphs import JOINABLE, rdp  # noqa: E402
from glyph_skeleton import rdp_safe  # noqa: E402

# типографские пропорции: (высота, насколько низ буквы ниже базовой линии)
# в единицах высоты строчной
CAP_H = 1.42
DIGIT_H = 1.32
TARGET = {
    "б": (1.32, 0.0), "ё": (1.0, 0.0), "й": (1.0, 0.0),
    "д": (1.38, 0.32), "ц": (1.38, 0.32), "щ": (1.38, 0.32),
    "у": (1.32, 0.30), "р": (1.32, 0.30), "ф": (1.75, 0.35),
    "Ё": (1.42, 0.0), "Й": (1.42, 0.0), "Ф": (1.95, 0.35),
    "Д": (1.55, 0.30), "Ц": (1.55, 0.30), "Щ": (1.55, 0.30),
    "У": (1.45, 0.32), "Р": (1.42, 0.32),
}
DOT_BODY = ("ё", "й", "Ё", "Й")   # нормализуем по телу, без точек
DOTS_NEED = {"ё": 2, "Ё": 2, "й": 1, "Й": 1}


def target_metrics(ch: str):
    if ch in TARGET:
        return TARGET[ch]
    if ch.isupper():
        return (CAP_H, 0.0)
    if ch.isdigit():
        return (DIGIT_H, 0.0)
    return (1.0, 0.0)

PTS_PER_STROKE = 28   # каноническое число точек — нужно для морфинга


def load_track(path: str):
    data = open(path, encoding="utf-8").read().replace('"', "").strip()
    if not data:
        return []
    vals = data.split(",")
    return [(float(vals[i]), float(vals[i + 1]))
            for i in range(0, len(vals) - 1, 2)]


def load_times(path: str):
    if not os.path.exists(path):
        return []
    t = open(path, encoding="utf-8").read().replace('"', "").strip()
    return [float(x) for x in t.split(",") if x]


def split_strokes(pts, times):
    """Разделение по паузам > 3 средних — как в convert2mnist.py."""
    if len(pts) < 2:
        return []
    cuts = []
    if len(times) >= len(pts) - 1:
        m = sum(times[1:]) / max(1, len(times) - 1)
        if m > 0:
            cuts = [i for i in range(1, len(pts)) if times[i] > 3 * m]
    strokes, prev = [], 0
    for c in cuts:
        strokes.append(pts[prev:c])
        prev = c
    strokes.append(pts[prev:])
    return [s for s in strokes if len(s) >= 2]


def smooth(poly, passes=2, window=5):
    out = [tuple(p) for p in poly]
    half = window // 2
    for _ in range(passes):
        new = [out[0]]
        for i in range(1, len(out) - 1):
            lo = max(0, i - half)
            hi = min(len(out), i + half + 1)
            seg = out[lo:hi]
            new.append((sum(x for x, _ in seg) / len(seg),
                        sum(y for _, y in seg) / len(seg)))
        new.append(out[-1])
        out = new
    return out


def resample(poly, n=PTS_PER_STROKE):
    if len(poly) < 2:
        return [poly[0], poly[0]] if poly else []
    d = [0.0]
    for i in range(1, len(poly)):
        d.append(d[-1] + math.dist(poly[i], poly[i - 1]))
    total = d[-1]
    if total <= 0:
        return [poly[0]] * n
    out = []
    j = 0
    for k in range(n):
        t = total * k / (n - 1)
        while j < len(d) - 2 and d[j + 1] < t:
            j += 1
        span = d[j + 1] - d[j]
        a = 0.0 if span <= 0 else (t - d[j]) / span
        out.append((poly[j][0] + (poly[j + 1][0] - poly[j][0]) * a,
                    poly[j][1] + (poly[j + 1][1] - poly[j][1]) * a))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", help="корень russian_handwritings_tracked")
    ap.add_argument("writer", help="префикс писателя, например w_0")
    ap.add_argument("out")
    ap.add_argument("--fallback", default=None,
                    help="JSON для недостающих символов (латиница, знаки)")
    args = ap.parse_args()

    sessions = sorted(d for d in os.listdir(args.dataset)
                      if d.startswith(args.writer + "_"))
    if not sessions:
        sys.exit(f"нет сессий писателя {args.writer}")

    # --- сборка форм --------------------------------------------------
    chars = {}
    for s in sessions:
        for name in sorted(os.listdir(os.path.join(args.dataset, s))):
            if name.endswith("_times") or name.endswith(".png") or \
               name in ("extra", "mnist-like") or len(name) > 1:
                continue
            ch = name
            p = os.path.join(args.dataset, s, name)
            pts = load_track(p)
            times = load_times(p + "_times")
            strokes_px = split_strokes(pts, times)
            if not strokes_px:
                continue

            # штрихи-кандидаты: для ё/й размер берём по телу (без точек)
            ref = strokes_px
            if ch in DOT_BODY and len(strokes_px) > 1:
                ref = [max(strokes_px, key=len)]

            ys = [y for st in ref for _, y in st]
            xs = [x for st in ref for x, _ in st]
            h_px = max(ys) - min(ys)
            if h_px <= 2:
                continue
            tgt_h, below = target_metrics(ch)
            scale = tgt_h / h_px
            x_min = min(x for st in strokes_px for x, _ in st)
            y_base = min(ys)   # данные планшета: y вверх, низ = базовая линия

            # в единицы x-height: x от левого края, y вверх от базовой линии
            norm = []
            for st in strokes_px:
                poly = [((x - x_min) * scale,
                         (y - y_base) * scale - below) for x, y in st]
                poly = smooth(poly, passes=8, window=11)
                poly = rdp_safe(poly, 0.045)
                if len(poly) >= 2:
                    norm.append(poly)
            if not norm:
                continue

            forms = []
            # верх тела буквы: точки ё/й парят заметно выше
            body_top = max(
                (max(y for _, y in poly) for poly in norm if len(poly) >= 6),
                default=max((max(y for _, y in poly) for poly in norm),
                            default=0.9),
            )
            for poly in norm:
                ys = [y for _, y in poly]
                xs = [x for x, _ in poly]
                diag = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
                is_dot = diag < 0.34 and min(ys) > body_top + 0.12
                pts_r = resample(poly, PTS_PER_STROKE)
                forms.append({
                    "k": "dot" if is_dot else "main",
                    "w": 1.35 if is_dot else 1.0,
                    "p": [[round(x, 4), round(y, 4)] for x, y in pts_r],
                })

            all_pts = [p for st in forms for p in st["p"]]
            x0 = min(x for x, _ in all_pts)
            x1 = max(x for x, _ in all_pts)
            # реальные точки пера: постановка первого и подъём последнего штриха
            entry = forms[0]["p"][0]
            exit_ = forms[-1]["p"][-1]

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

            adv_eff = max(0.35, (x1 - x0) + 0.24)

            def unit_tangent(a, b):
                dx, dy = b[0] - a[0], b[1] - a[1]
                n = math.hypot(dx, dy) or 1.0
                return [dx / n, dy / n]

            # касательные пера: куда движется рука при постановке и подъёме
            first_stroke = forms[0]["p"]
            last_stroke = forms[-1]["p"]
            in_dir = unit_tangent(first_stroke[0], first_stroke[min(3, len(first_stroke) - 1)])
            out_dir = unit_tangent(last_stroke[max(0, len(last_stroke) - 4)], last_stroke[-1])

            # метки (точки ё/й, флажок т) — уже после точек пера,
            # чтобы якоря и касательные остались у тела буквы
            import random as _rnd
            rg = _rnd.Random(f"{ch}-{s}-{name}")
            body_top = max((p[1] for f in forms if f["k"] == "main"
                            for p in f["p"]), default=0.9)
            body_w = max((p[0] for f in forms for p in f["p"]), default=0.8)

            need = DOTS_NEED.get(ch, 0) - sum(1 for f in forms if f["k"] == "dot")
            for k in range(need):
                if ch.lower() == "й":
                    # бреве: маленькая дуга над буквой
                    cx, cy = body_w * 0.5 + rg.uniform(-0.06, 0.06), \
                             body_top + 0.24
                    arc = [[round(cx - 0.16 + 0.064 * i, 4),
                            round(cy + 0.02 + 0.07 * (1 - (2 * i / 5 - 1) ** 2), 4)]
                           for i in range(6)]
                    forms.append({"k": "main", "w": 0.9, "p": arc})
                    need -= 1
            if need > 0:
                xs_pos = [body_w * 0.28, body_w * 0.70]
                for k in range(need):
                    cx = xs_pos[k % 2] + rg.uniform(-0.05, 0.05)
                    cy = body_top + 0.30 + rg.uniform(0.0, 0.10)
                    forms.append({
                        "k": "dot", "w": 1.35,
                        "p": [[round(cx, 4), round(cy, 4)],
                              [round(cx + 0.03, 4), round(cy + 0.02, 4)]],
                    })

            # различимость: м-образная «т» получает флажок сверху (как в
            # школьной прописи) — иначе в цепочке «ттт» читается как «ммм»
            if ch.lower() == "т":
                def has_bar(frm):
                    for f in frm:
                        ys = [p[1] for p in f["p"]]
                        xs = [p[0] for p in f["p"]]
                        if (max(xs) - min(xs)) > 0.45 * body_w and \
                           (max(ys) - min(ys)) < 0.45 and min(ys) > 0.30:
                            return True
                    return False

                if not has_bar(forms):
                    fy = body_top + 0.02 + rg.uniform(0.0, 0.03)
                    flag = []
                    for i in range(9):
                        t = i / 8
                        fx = 0.14 * body_w + 0.70 * body_w * t
                        fy2 = fy + 0.018 * math.sin(t * math.pi * 2.0)
                        flag.append([round(fx, 4), round(fy2, 4)])
                    forms.append({"k": "main", "w": 0.85, "p": flag})

            chars.setdefault(ch, []).append({
                "adv": round(adv_eff, 4),
                "entry": [round(entry[0], 4), round(entry[1], 4)],
                "exit": [round(exit_[0], 4), round(exit_[1], 4)],
                "entry_dir": [round(in_dir[0], 3), round(in_dir[1], 3)],
                "exit_dir": [round(out_dir[0], 3), round(out_dir[1], 3)],
                "join_in": ch in JOINABLE,
                "join_out": ch in JOINABLE,
                "strokes": [
                    {"k": f["k"], "w": f["w"], "p": f["p"]} for f in forms
                ],
            })

    # --- недостающие символы из fallback ------------------------------
    if args.fallback and os.path.exists(args.fallback):
        fb = json.load(open(args.fallback, encoding="utf-8"))["glyphs"]
        for ch, forms in fb.items():
            if ch not in chars and not forms[0].get("space"):
                chars[ch] = forms

    out = {"style": "pen-real-v1", "units": "x-height", "glyphs": chars}
    n_forms = sum(len(v) for v in chars.values())
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"{args.out}: {len(chars)} символов, {n_forms} форм "
          f"(писатель {args.writer}, сессии: {', '.join(sessions)})")


if __name__ == "__main__":
    main()
