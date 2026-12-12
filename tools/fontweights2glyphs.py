#!/usr/bin/env python3
"""Сборщик библиотеки почерка: связный русский курсив по правилам прописей.

Источники форм — несколько рукописных шрифтов (каждый даёт РАЗНЫЕ скелетные
пути букв): MarckScript, BadScript, Comforter, Caveat. Это «варианты
написания» одной буквы, как у живого человека (5-7 на строчную).

Правила соединений (методика русских прописей):
- вход по высоте: 22 буквы начинаются сверху (и, к, т, п, ш, р, н, у, ц, ч),
  8 — с середины (е, з, ж, г, х, в, э, ь, ъ), л/м/я — снизу;
  овалы (а, б, д, ф) вводятся в нижнюю точку овала;
- выход: большинство — внизу крючком; о, ю, в закрывают овал и выходят сверху;
- якоря ставятся на реальных концах штрихов в этих зонах, касательные —
  направление движения пера: дуга связи сшивается плавно (G1), с лёгким
  случайным прогибом (в писателе).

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
FONTS_DIR = os.path.join(ROOT, "tools", "glyphs_src", "fonts")
OUT = os.path.join(ROOT, "handwriter", "assets", "glyphs", "pen_real.json")
N_PTS = 28

# источники скелетных путей — разные «почерки» одного человека
SOURCES = ["BadScript.ttf"]  # ОДИН аккуратный источник — без смешения стилей
WEIGHTS = (400, 620)  # для вариативных шрифтов

DOTS_NEED = {"ё": 2, "Ё": 2, "й": 1, "Й": 1}

# --- высотные классы входа (по прописям) --------------------------------
TOP_START = set("икптшрнуцчщфй" + "ИКПТШРНУЦЧЩФЙ")
MID_START = set("ежзгхвэъь" + "ЕЖЗГХВЭЪЬ")
# л, м, я и овалы (а, б, д, ф) — вход снизу
BOT_START = set("лмояабдф" + "ЛМНОАБДФ")

# выход сверху — овалы, закрывающиеся вверху
TOP_EXIT = set("оюв" + "ОЮВ")


def smooth(poly, passes=3):
    """Chaikin-скругление углов скелета (не схлопывает короткие штрихи)."""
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


def travel_dir(P, at_start, into):
    j = min(3, len(P) - 1)
    if at_start:
        a, b = P[0], P[j]
    else:
        a, b = P[-1], P[max(0, len(P) - 1 - j)]
    if not into:
        a, b = b, a
    return unit_tangent(a, b)


def cut(p_list, lo, hi):
    runs, cur = [], []
    for p in p_list:
        if lo <= p[0] <= hi:
            cur.append(p)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return [r for r in runs if len(r) >= 3] or [p_list[:3]]


def compact_y(y):
    """Школьная компактность: петли и выноски не должны быть гигантскими.

    В прописях высота выносных ~1.3-1.5 xh, глубина хвостов ~0.6-0.7 xh.
    Сжимаем всё, что выходит за эти рамки, — формы из разных шрифтов
    становятся одного «роста» (одна посадка).
    """
    if y > 1.35:
        return 1.35 + (y - 1.35) * 0.30
    if y < -0.65:
        return -0.65 + (y + 0.65) * 0.35
    return y


def finish_form(ch, strokes, idx):
    """Якоря по высотным классам, касательные хода пера, метки, флажок «т»."""
    body = [f for f in strokes if f["k"] == "main"] or strokes
    if not body:
        return None

    # стрижка длинных шрифтовых хвостов (они резали соседей в нашей раскладке)
    core0 = [p for f in body for p in f["p"] if p[1] <= 1.05] or \
            [p for f in body for p in f["p"]]
    cx_lo = min(p[0] for p in core0)
    cx_hi = max(p[0] for p in core0)
    trimmed = []
    for st in strokes:
        for run in cut(st["p"], cx_lo - 0.30, cx_hi + 0.36):
            trimmed.append({"k": st["k"], "w": st["w"], "p": run})
    strokes = trimmed
    body = [f for f in strokes if f["k"] == "main"] or strokes

    core_pts = [p for f in body for p in f["p"] if p[1] <= 1.05] or \
               [p for f in body for p in f["p"]]
    body_top = max(p[1] for p in core_pts)
    body_w = max(p[0] for p in core_pts) - min(p[0] for p in core_pts) or 0.8
    core_x0 = min(p[0] for p in core_pts)

    # высотные зоны якорей (правила прописей)
    y_top = body_top * 0.82
    y_mid = body_top * 0.52
    y_bot = body_top * 0.12

    def zone_y(kind):
        return {"top": y_top, "mid": y_mid, "bot": y_bot}.get(kind, y_bot)

    e_kind = "top" if ch in TOP_START else "mid" if ch in MID_START else "bot"
    x_kind = "top" if ch in TOP_EXIT else "bot"

    ends = []
    for st in body:
        P = st["p"]
        ends.append((P[0], st, True))
        ends.append((P[-1], st, False))
    if not ends:
        return None

    zy_e, zy_x = zone_y(e_kind), zone_y(x_kind)
    entry, est, eat = min(ends, key=lambda e: (e[0][0], abs(e[0][1] - zy_e)))
    exit_, xst, xat = max(ends, key=lambda e: (e[0][0], -abs(e[0][1] - zy_x)))

    in_dir = travel_dir(est["p"], eat, into=True)
    out_dir = travel_dir(xst["p"], xat, into=False)

    # --- метки (точки ё/й, флажок «т») — после якорей -------------------
    rg = random.Random(f"{ch}-{idx}")
    need = DOTS_NEED.get(ch, 0) - sum(1 for f in strokes if f["k"] == "dot")
    for _ in range(need):
        if ch.lower() == "й":
            cx, cy = core_x0 + body_w * 0.5 + rg.uniform(-0.06, 0.06), body_top + 0.22
            arc = [[round(cx - 0.16 + 0.064 * i, 4),
                    round(cy + 0.02 + 0.07 * (1 - (2 * i / 5 - 1) ** 2), 4)]
                   for i in range(6)]
            strokes.append({"k": "main", "w": 0.9, "p": arc})
            need -= 1
    if need > 0:
        xs_pos = [core_x0 + body_w * 0.28, core_x0 + body_w * 0.70]
        for k in range(need):
            cx = xs_pos[k % 2] + rg.uniform(-0.05, 0.05)
            cy = body_top + 0.28 + rg.uniform(0.0, 0.10)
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
            fy = body_top + 0.03 + rg.uniform(0.0, 0.03)
            flag = []
            for i in range(11):
                t = i / 10
                fx = core_x0 + body_w * (0.12 + 0.76 * t)
                flag.append([round(fx, 4),
                             round(fy + 0.045 * math.sin(t * math.pi * 2.4), 4)])
            strokes.append({"k": "main", "w": 1.15, "p": flag})

    all_pts = [p for f in strokes for p in f["p"]]
    x0 = min(p[0] for p in all_pts)
    x1 = max(p[0] for p in all_pts)
    adv_eff = max(0.35, (x1 - x0) + 0.22)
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
    out_path = sys.argv[1] if len(sys.argv) > 1 else OUT
    merged = {}
    tmpdir = tempfile.mkdtemp()

    for fname in SOURCES:
        fpath = os.path.join(FONTS_DIR, fname)
        if not os.path.exists(fpath):
            continue
        name = fname.replace(".ttf", "")
        for w in WEIGHTS:
            f = TTFont(fpath)
            try:
                instantiateVariableFont(f, {"wght": w}, inplace=True)
            except Exception:
                pass  # не вариативный — один и тот же источник
            p = os.path.join(tmpdir, f"{name}{w}.ttf")
            f.save(p)
            data = build(p)
            glyphs = data.get("glyphs", data)
            for ch, forms in glyphs.items():
                merged.setdefault(ch, []).extend(forms)

    chars = {}
    for ch, forms in merged.items():
        out_forms = []
        for form in forms:
            strokes = []
            for st in form.get("strokes", []):
                pts = smooth(st["p"], passes=3)
                pts = [[p[0], compact_y(p[1])] for p in pts]
                pts = resample(pts, N_PTS)
                strokes.append({"k": st.get("k", "main"),
                                "w": st.get("w", 1.0), "p": pts})
            if not strokes:
                continue
            f = finish_form(ch, strokes, len(out_forms))
            if f:
                out_forms.append(f)
        if out_forms:
            chars[ch] = out_forms

    # структурные варианты скелетных путей (8 на строчную, 4 на заглавную):
    # ширина гребней, наклон скелета, высота — буква остаётся собой.
    # Никаких завитушек: деформации слабые и плавные.
    for ch, fl in list(chars.items()):
        max_v = 6 if ch.islower() else 2
        extra = []
        for i, form in enumerate(fl[:4]):
            for v in range(1, max_v + 1):
                rg = random.Random(f"struct-{ch}-{i}-{v}")
                kind = v % 3
                if kind == 0:      # ширина гребней/овалов
                    sx, sy = (1.10 if v % 2 else 0.90), 1.0
                    rot, bend = 0.0, 0.0
                elif kind == 1:    # наклон скелета ±3°
                    sx, sy = 1.0, 1.0
                    rot, bend = rg.uniform(-0.05, 0.05), 0.0
                else:              # высота + лёгкий изгиб (без завитушек)
                    sx, sy = 1.0, (1.05 if v % 2 else 0.95)
                    rot, bend = 0.0, 0.012
                phi = rg.uniform(0, 6.28)
                cos_r, sin_r = math.cos(rot), math.sin(rot)
                strokes = []
                for st in form["strokes"]:
                    pts = []
                    for x, y in st["p"]:
                        x2 = x * sx
                        y2 = y * sy + bend * math.sin(1.1 * x + phi)
                        xr, yr = x2 - 0.45, y2 - 0.1
                        pts.append([round(0.45 + xr * cos_r - yr * sin_r, 4),
                                    round(0.1 + xr * sin_r + yr * cos_r, 4)])
                    strokes.append({"k": st["k"], "w": st["w"], "p": pts})
                extra.append(finish_form(ch, strokes, 100 + i * 10 + v))
        chars[ch] = fl + [f for f in extra if f]

    # недостающая пунктуация — из запасной библиотеки
    fb_path = os.path.join(ROOT, "tools", "glyphs_src", "pen_caveat.json")
    if os.path.exists(fb_path):
        fb = json.load(open(fb_path, encoding="utf-8")).get("glyphs", {})
        for ch, forms in fb.items():
            if ch not in chars and forms and not forms[0].get("space"):
                chars[ch] = forms

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"style": "propisi-multi", "units": "x-height",
                   "glyphs": chars}, f, ensure_ascii=False, separators=(",", ":"))
    n = sum(len(v) for v in chars.values())
    lo = min(len(v) for v in chars.values())
    hi = max(len(v) for v in chars.values())
    print(f"{out_path}: {len(chars)} символов, {n} форм "
          f"(вариантов на букву: {lo}-{hi}, источники: {', '.join(SOURCES)})")


if __name__ == "__main__":
    main()
