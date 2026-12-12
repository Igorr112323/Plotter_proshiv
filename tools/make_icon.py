"""Generate the application icon: a pen drawing a handwritten line on a sheet.

Minimalist, Apple-like: soft white card, one dominant blue stroke, geometric nib.

Run:  .venv/bin/python tools/make_icon.py
"""

from __future__ import annotations

import math
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "handwriter", "assets")
SS = 4          # supersampling


def rounded_rect(d, box, radius, fill, outline=None, width=1):
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def make_icon(size: int = 1024) -> Image.Image:
    S = size * SS
    img = Image.new("RGBA", (S, S), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)

    # --- soft light-grey background card ---
    rounded_rect(d, [0, 0, S - 1, S - 1], int(S * 0.225), (246, 246, 248, 255))

    # --- the sheet of paper ---
    m = S * 0.14
    sheet = [m, S * 0.12, S - m, S * 0.90]
    shadow = [m + S * 0.012, S * 0.135, S - m + S * 0.012, S * 0.915]
    rounded_rect(d, shadow, int(S * 0.055), (225, 225, 232, 255))
    rounded_rect(d, sheet, int(S * 0.055), (255, 255, 255, 255))

    # --- one dominant handwritten stroke on the sheet ---
    ink = (36, 62, 168, 255)      # ballpoint blue
    pts = []
    x0, x1 = S * 0.24, S * 0.74
    ybase = S * 0.565
    n = 240
    for i in range(n + 1):
        t = i / n
        x = x0 + (x1 - x0) * t
        y = ybase - math.sin(t * math.pi * 1.85) * S * 0.062 - math.sin(t * 9.2) * S * 0.008
        pts.append((x, y))

    # variable width: thicker middle, tapered ends (pen pressure)
    ribbon = []
    nx, ny = 0.0, -1.0
    for i, (x, y) in enumerate(pts):
        t = i / n
        hw = (S * 0.0115) * (0.45 + 0.75 * math.sin(math.pi * min(1.0, t * 1.06)) ** 0.7)
        if i > 0:
            px, py = pts[i - 1]
            dx, dy = x - px, y - py
            ln = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / ln, dx / ln
        ribbon.append(((x + nx * hw, y + ny * hw), (x - nx * hw, y - ny * hw)))
    poly = [a for a, _ in ribbon] + [b for _, b in reversed(ribbon)]
    d.polygon(poly, fill=ink)

    # a small finishing flick of the stroke
    flick = [(x1 - S * 0.004, pts[-1][1]), (x1 + S * 0.055, pts[-1][1] - S * 0.052)]
    for i in range(30):
        t = i / 29
        x = flick[0][0] + (flick[1][0] - flick[0][0]) * t
        y = flick[0][1] + (flick[1][1] - flick[0][1]) * t - math.sin(t * math.pi) * S * 0.012
        hw = S * 0.008 * (1 - t * 0.85)
        d.ellipse([x - hw, y - hw, x + hw, y + hw], fill=ink)

    # --- the pen: geometric nib above the stroke ---
    nib_cx, nib_cy = S * 0.635, S * 0.335
    ang = math.radians(38)
    L = S * 0.235            # nib length
    W = S * 0.072            # nib half width at the back

    def rot(px, py):
        xr = px * math.cos(ang) - py * math.sin(ang)
        yr = px * math.sin(ang) + py * math.cos(ang)
        return (nib_cx + xr, nib_cy + yr)

    body = [rot(0, 0),               # tip
            rot(-W, -L * 0.78),      # back left
            rot(-W * 0.55, -L),      # top left
            rot(W * 0.55, -L),       # top right
            rot(W, -L * 0.78)]       # back right
    d.polygon(body, fill=(38, 42, 58, 255))

    # nib slit + vent hole
    slit_a = rot(0, -L * 0.16)
    slit_b = rot(0, -L * 0.62)
    d.line([slit_a, slit_b], fill=(255, 255, 255, 255), width=int(S * 0.011))
    hole = rot(0, -L * 0.60)
    hr = S * 0.021
    d.ellipse([hole[0] - hr, hole[1] - hr, hole[0] + hr, hole[1] + hr],
              fill=(255, 255, 255, 255))

    # grip band
    b0 = rot(-W * 1.02, -L * 0.80)
    b1 = rot(W * 1.02, -L * 0.80)
    d.line([b0, b1], fill=(120, 128, 150, 255), width=int(S * 0.016))

    img = img.resize((size, size), Image.LANCZOS)
    return img


def main() -> None:
    os.makedirs(ASSETS, exist_ok=True)
    big = make_icon(1024)
    big_path = os.path.join(ASSETS, "icon.png")
    big.save(big_path)
    print("wrote", big_path)

    # multi-size .ico for the Windows executable
    ico_path = os.path.join(ASSETS, "icon.ico")
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
             (128, 128), (256, 256)]
    icons = [big.resize(s, Image.LANCZOS) for s in sizes]
    icons[0].save(ico_path, format="ICO", sizes=sizes,
                  append_images=icons[1:])
    print("wrote", ico_path)


if __name__ == "__main__":
    main()
