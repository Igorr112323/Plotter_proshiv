"""Runtime loader of the glyph library (handwriter/assets/glyphs/*.json).

Two form schemas are supported:
  - stroke forms: {"adv","entry","exit","strokes":[{"k","w","p"}]}
  - outline forms (from a handwriting font): {"adv","entry","exit","outlines":[[pts]]}

On top of the raw JSON every form is analysed once at load time: the real
points where the pen touches down and lifts off, the pen travel direction there,
which strokes continue each other without a pen lift, which stroke ends are
T-junctions (they must stay sharp, not tapered), the ink bounding box, and
where the ascender / descender zones are.  The writer uses that motion analysis
to vary instances parametrically instead of shaking outlines with noise.
"""

from __future__ import annotations

import json
import math
import os
from typing import Dict, List, Optional, Tuple

from . import glyphfix

ASSET_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "assets", "glyphs")

Point = Tuple[float, float]


def _unit(v: Point) -> Point:
    n = math.hypot(v[0], v[1])
    if n < 1e-9:
        return (1.0, 0.0)
    return (v[0] / n, v[1] / n)


def _dir_between(a: Point, b: Point) -> Point:
    return _unit((b[0] - a[0], b[1] - a[1]))


def _fix_strokes(char: str, strokes: List[dict]) -> List[dict]:
    """Apply the deterministic structural rebuilds (see glyphfix.py)."""
    data = [{"k": s.get("k", "main"), "w": float(s.get("w", 1.0)),
             "p": [[float(p[0]), float(p[1])] for p in s["p"]]}
            for s in strokes]
    try:
        fixed = glyphfix.rebuild_char(char, data)
    except Exception:
        fixed = None
    return fixed if fixed else data


def smooth_path_tangent(path: List[Point], at_end: bool, span: int = 3) -> Point:
    """Pen travel direction near `path[0]` (pen down) or `path[-1]` (pen up).

    Uses the actual sampled polyline, so the direction is where the pen really
    moves — the JSON `entry_dir`/`exit_dir` fields are only a fallback (for
    several letters they describe the first stroke, not the pen lift-off).
    """
    n = len(path)
    if n < 2:
        return (1.0, 0.0)
    if at_end:
        k = min(n - 1, span)
        return _dir_between(path[-1 - k], path[-1])
    k = min(n - 1, span)
    return _dir_between(path[0], path[k])


class GlyphForm:
    """One handwriting form of a character, with motion-analysis metadata."""

    __slots__ = ("adv", "entry", "exit", "strokes", "outlines",
                 "join_in", "join_out", "char", "form_idx",
                 "entry_dir", "exit_dir",
                 "points", "n_points", "adv_units", "x_min", "x_max",
                 "y_min", "y_max", "asc_mid", "desc_mid",
                 "chains", "n_chain", "t_junc",
                 "kind_weight")

    def __init__(self, char: str, form_idx: int, data: dict) -> None:
        self.char = char
        self.form_idx = form_idx
        self.adv = float(data["adv"])
        entry = data.get("entry")
        exit_ = data.get("exit")
        self.entry = tuple(entry) if entry else None
        self.exit = tuple(exit_) if exit_ else None
        ed = data.get("entry_dir")
        xd = data.get("exit_dir")
        self.entry_dir = tuple(ed) if ed else None
        self.exit_dir = tuple(xd) if xd else None
        self.join_in = bool(data.get("join_in", True))
        self.join_out = bool(data.get("join_out", True))
        self.strokes = [
            {
                "k": s.get("k", "main"),
                "w": float(s.get("w", 1.0)),
                "p": [tuple(p) for p in s["p"]],
            }
            for s in data.get("strokes", [])
        ]
        self.outlines = [
            [tuple(p) for p in cont]
            for cont in data.get("outlines", [])
        ]
        self._analyse()

    # ------------------------------------------------------------------
    def _analyse(self) -> None:
        """Precompute motion metadata (deterministic, no randomness)."""
        main = [st for st in self.strokes if st["k"] in ("main", "thin")]
        src = main or self.strokes
        visible = [st for st in self.strokes if st["k"] != "dot"]

        # Weight of the stroke that largely defines the letter body (ink mass).
        self.kind_weight = {
            "main": 1.0,
            "flag": 1.0,
            "dot": 1.0,
            "thin": 0.68,
        }

        # -- real pen touch-down: start of the first travel stroke.
        #    (The JSON "entry"/"exit" anchors are kept only as a fallback: for
        #    many letters they point at a letter part, not at the pen lift.)
        self.entry = None
        if visible:
            self.entry = visible[0]["p"][0]
        elif self.entry is None and src and src[0]["p"]:
            self.entry = src[0]["p"][0]
        # -- real pen lift-off: end of the last travel stroke (dots and small
        #    flags are touches after the letter body, they do not hand the pen
        #    over to the next letter)
        self.exit = None
        travel = [st for st in self.strokes if st["k"] in ("main", "thin")]
        if travel:
            last = travel[-1]["p"]
            self.exit = last[-1] if last else None
        elif visible:
            last = visible[-1]["p"]
            self.exit = last[-1] if last else None
        # real travel directions where the pen touches / lifts
        if visible and len(visible[0]["p"]) >= 2:
            self.entry_dir = smooth_path_tangent(visible[0]["p"], at_end=False)
        if travel and len(travel[-1]["p"]) >= 2:
            self.exit_dir = smooth_path_tangent(travel[-1]["p"], at_end=True)

        # -- flattened points (analysis only; rendering keeps the knots)
        pts: List[Point] = []
        for st in self.strokes:
            pts.extend(st["p"])
        for cont in self.outlines:
            pts.extend(cont)
        self.points = pts
        self.n_points = len(pts)
        if pts:
            self.x_min = min(p[0] for p in pts)
            self.x_max = max(p[0] for p in pts)
            self.y_min = min(p[1] for p in pts)
            self.y_max = max(p[1] for p in pts)
        else:
            self.x_min = 0.0
            self.x_max = 1.0
            self.y_min = 0.0
            self.y_max = 1.0
        # mid-height of the ascender / descender zones (for parametric stretch)
        top = max(1.0, self.y_max)
        bot = min(0.0, self.y_min)
        self.asc_mid = 0.5 * (1.0 + top) if top > 1.02 else None
        self.desc_mid = 0.5 * bot if bot < -0.02 else None
        # nominal width used for stretch normalisation (millimetres later)
        self.adv_units = max(0.25, float(self.adv))

        # -- stroke chains: the pen keeps moving between the end of one stroke
        #    and the start of the next when they meet in the air path order.
        self.chains: List[List[int]] = []
        self.t_junc: Dict[Tuple[int, int], bool] = {}
        n = len(self.strokes)
        idx = 0
        while idx < n:
            chain = [idx]
            while idx + 1 < n:
                end = self.strokes[idx]["p"][-1]
                nxt = self.strokes[idx + 1]["p"][0]
                gap = math.hypot(nxt[0] - end[0], nxt[1] - end[1])
                ka = self.strokes[idx]["k"]
                kb = self.strokes[idx + 1]["k"]
                # a knot-to-knot gap of more than ~4% of the letter height is a
                # pen lift, not a continuous stroke: keeping it in one chain
                # would draw a straight line across the letter
                if gap <= 0.045 and ka != "dot" and kb != "dot":
                    chain.append(idx + 1)
                    idx += 1
                else:
                    break
            self.chains.append(chain)
            idx += 1
        # num chain of every stroke (for width continuity / pen-lift detection)
        self.n_chain = n
        for ci, chain in enumerate(self.chains):
            for si in chain:
                self.n_chain = max(self.n_chain, ci)

        # -- T-junctions: another stroke ends on (or starts at) a stroke end.
        #    A tapered tip there would read as a notch in the middle of a letter.
        def near(a: Point, b: Point, tol: float = 0.06) -> bool:
            return math.hypot(a[0] - b[0], a[1] - b[1]) < tol

        for si, st in enumerate(self.strokes):
            for end_k in (0, -1):
                tip = st["p"][end_k]
                hit = False
                for sj, other in enumerate(self.strokes):
                    if sj == si:
                        continue
                    if near(tip, other["p"][0]) or near(tip, other["p"][-1]):
                        hit = True
                        break
                    # or the tip lies in the middle of another path
                    for k in range(1, len(other["p"]), 4):
                        if near(tip, other["p"][k], tol=0.045):
                            hit = True
                            break
                    if hit:
                        break
                self.t_junc[(si, 0 if end_k == 0 else 1)] = hit

    def fitted_adv(self) -> float:
        """Advance that keeps the whole letter inside its own box.

        Stored advances come from the digitising tools and for many capitals
        and wide letters they cover only the first stroke, so the ink would run
        into the next letter (and the stroke would collide with the character
        after it).  The fit keeps the hand's own spacing but never lets ink
        overshoot its advance.
        """
        ink_w = self.x_max - self.x_min
        lowercase = not self.char.isupper()
        # Эталон прописей: шаг строчной ≈ 0.82 x-height (замер по паре «Оо»:
        # 54 px при x-height 33 px).  Хвост-связка сам занимает 0.10-0.16,
        # поэтому шаг = чернила + хвост, но не меньше эталонной нормы.
        tail = 0.13 if lowercase else 0.16
        # A propisi hand keeps the letter inside its own step and joins it to
        # the next one; the join arm itself covers 0.10-0.16 of the x-height.
        # The step therefore follows the real ink of *this* glyph ("о" is one
        # and a half x-heights wide, "ш" is two, "т" is one and a half), never
        # the stored digitising hint, which for round letters is nearly twice
        # the ink and pushes the letters apart into a "font with gaps" look.
        # A rebuilt glyph can be a little wider than the original trace, so the
        # floor is a bit above the leanest letters to keep joins short.
        return max(ink_w + tail, self.adv * 0.70, 0.82 if lowercase else 0.68)

    # ------------------------------------------------------------------
    def chain_of(self, stroke_idx: int) -> int:
        for ci, chain in enumerate(self.chains):
            if stroke_idx in chain:
                return ci
        return 0

    def bbox_height(self) -> float:
        return max(1e-6, self.y_max - self.y_min)

    def is_upper(self) -> bool:
        return self.char.isupper()

    def is_dot(self) -> bool:
        return all(st["k"] == "dot" for st in self.strokes) if self.strokes else False


class GlyphLibrary:
    """All glyph forms, indexed by character."""

    def __init__(self) -> None:
        self.forms: Dict[str, List[GlyphForm]] = {}
        self.space_adv = 0.55
        self._load_all()

    def _load_all(self) -> None:
        if not os.path.isdir(ASSET_DIR):
            raise FileNotFoundError(
                f"Не найдена библиотека глифов: {ASSET_DIR}"
            )
        for fname in sorted(os.listdir(ASSET_DIR)):
            if not fname.endswith(".json"):
                continue
            with open(os.path.join(ASSET_DIR, fname), "r", encoding="utf-8") as f:
                data = json.load(f)
            for ch, forms in data.get("glyphs", {}).items():
                if isinstance(forms, dict) and forms.get("space"):
                    continue
                for form in forms:
                    if form.get("space"):
                        try:
                            self.space_adv = float(form["adv"])
                        except Exception:
                            pass
                        continue
                    if not (form.get("strokes") or form.get("outlines")):
                        continue
                    data_form = dict(form)
                    if data_form.get("strokes"):
                        fixed = _fix_strokes(ch, form["strokes"])
                        data_form["strokes"] = fixed
                        if fixed is not form["strokes"]:
                            # The rebuild replaced the trace, so the stored
                            # entry/exit anchors and their directions point at
                            # the *old* geometry: a connector would climb to
                            # the top of the letter or start in mid-air.
                            # Drop them and let _analyse() take the real pen
                            # touch-down / lift-off from the new strokes.
                            for key in ("entry", "exit", "entry_dir", "exit_dir"):
                                data_form.pop(key, None)
                    bucket = self.forms.setdefault(ch, [])
                    bucket.append(GlyphForm(ch, len(bucket), data_form))

    def forms_for(self, ch: str) -> Optional[List[GlyphForm]]:
        return self.forms.get(ch)

    def has(self, ch: str) -> bool:
        return ch in self.forms

    ADV_SCALE = 1.09   # global letterspacing of the style

    def adv_of(self, ch: str) -> float:
        """Average advance used for text measurement.

        Must mirror the writer's own advance (fitted advance), otherwise the
        layout reserves a box the ink does not fit into.
        """
        forms = self.forms.get(ch)
        if not forms:
            return self.space_adv
        return sum(f.fitted_adv() for f in forms) / len(forms) * self.ADV_SCALE


_LIB: Optional[GlyphLibrary] = None


def get_library() -> GlyphLibrary:
    global _LIB
    if _LIB is None:
        _LIB = GlyphLibrary()
    return _LIB
