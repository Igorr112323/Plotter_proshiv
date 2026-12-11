#!/usr/bin/env python3
"""Самопроверка почерка (Этап 3): две одинаковые буквы НИКОГДА не одинаковы.

Для каждой буквы генерируется 30 экземпляров (морфинг вариантов + джиттер),
считается минимальное попарное расстояние между экземплярами. Одинаковыми
считаются экземпляры с максимальным отклонением точек < 0.005 (xh).
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from handwriter.core.config import HandwritingSettings  # noqa: E402
from handwriter.core.glyphlib import get_library  # noqa: E402
from handwriter.core.noise import Rng  # noqa: E402
from handwriter.core.writer import Writer  # noqa: E402


def main():
    lib = get_library()
    w = Writer(lib, HandwritingSettings(), seed=42)
    chars = "оамтетприветкнмсёуядбв"
    bad = []
    print("буква  форм  экз.  min-расст  одинаковых пар")
    for ch in dict.fromkeys(chars):
        forms = lib.forms_for(ch) or []
        inst = []
        for i in range(30):
            rng = Rng(42).derive(777, ord(ch), i)
            form = w._pick_form(rng, ch, None, None)
            if form is None:
                continue
            tr, _, _ = w._instance_transform(rng, form, 0.0, lambda px: 0.0, False)
            pts = [tr(tuple(p)) for st in form.strokes for p in st["p"]]
            inst.append((tuple(len(st["p"]) for st in form.strokes), pts))
        mind, pairs = 1e9, 0
        for a in range(len(inst)):
            for b in range(a + 1, len(inst)):
                if inst[a][0] != inst[b][0]:
                    continue  # разная топология — заведомо разные
                d = max(math.dist(p, q) for p, q in zip(inst[a][1], inst[b][1]))
                mind = min(mind, d)
                if d < 0.005:
                    pairs += 1
        flag = "OK" if pairs == 0 else "FAIL"
        if pairs:
            bad.append(ch)
        print(f"  {ch}    {len(forms):3d}  {len(inst):3d}   {mind:8.4f}   {pairs}  {flag}")
    print("ИТОГ:", "все буквы уникальны ✓" if not bad else f"одинаковые: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
