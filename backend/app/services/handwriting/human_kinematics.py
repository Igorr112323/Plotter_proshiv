"""HumanKinematics (Stage 4.5): biomechanical rhythm of a real adult hand.

Replaces Stage 3 independent-per-glyph jitter + high-frequency arc-length tremor with:
  * stationary AR(1) processes (rho 0.55..0.75) for live x-height, slant, letter & word spacing;
  * personal per-letter width/height habits (``personal_letter_bias``);
  * word envelope / taper: first letter +6..16%, tail of >=6-letter words -6..14%;
  * Baseline micro-biomechanics on top of Stage 4 BaselineGravity (+0.15 mm):
    wrist-pivot arc 0.15..0.35 mm over 35..65 mm spans + per-letter breathing -0.15..+0.25 mm
    + per-word micro-slope +-0.5..1.2 deg;
  * smooth non-linear 2D displacement field (low-frequency Perlin fBm + C1 quadratic per-instance
    warp) -> 0% geometric clones on ``мм/нн/сс/11`` with ZERO high-frequency sawtooth tremor;
  * ``hurry`` 0..1 + page fatigue (+0.08..0.15 effective hurry near page bottom / tables).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from backend.app.services.handwriting.models import StyleParams
from backend.app.services.handwriting.noise import Perlin2D, contextual_seed


def smoothstep(t: np.ndarray | float) -> np.ndarray | float:
    u = np.clip(t, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


class AR1Process:
    """Stationary AR(1): ``z_t = rho * z_{t-1} + sqrt(1 - rho^2) * eps_t``, ``Var(z) = 1``."""

    def __init__(self, rho: float, seed: int) -> None:
        self.rho = float(np.clip(rho, 0.0, 0.97))
        self._rng = np.random.default_rng(seed & 0xFFFFFFFFFFFFFFFF)
        self._z = float(self._rng.normal(0.0, 1.0))

    def next(self) -> float:
        eps = float(self._rng.normal(0.0, 1.0))
        self._z = self.rho * self._z + math.sqrt(1.0 - self.rho * self.rho) * eps
        return self._z

    def sample(self, n: int) -> np.ndarray:
        if n <= 0:
            return np.zeros(0, dtype=np.float64)
        eps = self._rng.normal(0.0, 1.0, size=n)
        out = np.empty(n, dtype=np.float64)
        z = self._z
        r = self.rho
        innov = math.sqrt(1.0 - r * r)
        for i in range(n):
            z = r * z + innov * float(eps[i])
            out[i] = z
        self._z = z
        return out


@dataclass(frozen=True)
class FatigueState:
    page_progress: float
    hurry_eff: float
    slant_boost_deg: float
    wave_boost: float


def resolve_fatigue(style: StyleParams, page_progress: float, seed: int) -> FatigueState:
    prog = float(np.clip(page_progress, 0.0, 1.0))
    rng = np.random.default_rng(seed & 0xFFFFFFFFFFFFFFFF)
    ramp = float(smoothstep((prog - 0.50) / 0.50))
    dh = float(rng.uniform(0.08, 0.15)) * style.fatigue_factor * ramp
    hurry_eff = float(np.clip(style.hurry + dh, 0.0, 1.0))
    return FatigueState(
        page_progress=prog,
        hurry_eff=hurry_eff,
        slant_boost_deg=2.2 * style.fatigue_factor * ramp,
        wave_boost=1.0 + 0.9 * style.fatigue_factor * ramp,
    )


class WordEnvelope:
    """Deterministic per-word size taper: energetic start, natural deceleration toward word end."""

    def __init__(self, n_letters: int, taper: float, hurry: float, rng: np.random.Generator) -> None:
        self.n = max(1, n_letters)
        self.first_gain = float(np.clip(taper * rng.uniform(0.85, 1.35), 0.0, 0.16))
        self.tail_loss = (
            float(np.clip(taper * rng.uniform(0.80, 1.30) * (1.0 + 0.45 * hurry), 0.0, 0.14))
            if self.n >= 6
            else 0.0
        )
        self.mid_swell = float(rng.uniform(-0.015, 0.035))

    def at(self, idx_in_word: int) -> float:
        if self.n <= 1:
            return 1.0
        t = idx_in_word / (self.n - 1)
        start = self.first_gain * (1.0 - float(smoothstep(t / 0.30)))
        tail = self.tail_loss * float(smoothstep((t - 0.42) / 0.58))
        mid = self.mid_swell * math.sin(math.pi * t)
        return 1.0 + start - tail + mid


class LineKinematics:
    """Stateful AR(1) streams + wrist-pivot arc for one rendered line."""

    def __init__(
        self,
        *,
        seed: int,
        x_start_mm: float,
        style: StyleParams,
        fatigue: FatigueState,
    ) -> None:
        hurry = fatigue.hurry_eff
        rho_rng = np.random.default_rng(contextual_seed(seed, 0xA11))
        self.rho_size = float(rho_rng.uniform(0.55, 0.75))
        self.rho_slant = float(rho_rng.uniform(0.60, 0.78))
        self.rho_space = float(rho_rng.uniform(0.35, 0.60))
        self.rho_breath = float(rho_rng.uniform(0.45, 0.70))
        self.ar_size = AR1Process(self.rho_size, contextual_seed(seed, 0xA12))
        self.ar_slant = AR1Process(self.rho_slant, contextual_seed(seed, 0xA13))
        self.ar_space = AR1Process(self.rho_space, contextual_seed(seed, 0xA14))
        self.ar_breath = AR1Process(self.rho_breath, contextual_seed(seed, 0xA15))
        w_rng = np.random.default_rng(contextual_seed(seed, 0xA16))
        # Wrist pivot: hand rests on ulnar side; within a 35..65 mm reach baseline traces a shallow arc
        self.wrist_span_mm = float(w_rng.uniform(35.0, 65.0))
        size_scale = min(1.0, max(0.55, style.x_height_mm / 2.3))
        self.wrist_amp_mm = (
            float(w_rng.uniform(0.15, 0.35)) * (0.75 + 0.5 * style.baseline_wave_amp / 0.45) * size_scale
        )
        self.wrist_phase = float(w_rng.uniform(0.0, 2.0 * math.pi))
        self.x_start_mm = x_start_mm
        self._arc0 = float(self._arc_raw(x_start_mm))
        self.style = style
        self.hurry = hurry
        self.fatigue = fatigue
        # 1:1 physical calibration: size_variability IS the stationary RMS x-height spread
        # (default 0.13 -> ~13% before rare >2.4-sigma clipping; school 0.07..0.12 -> 7..12% > 6% floor)
        self.size_sigma = style.size_variability
        self.space_sigma = min(0.40, style.spacing_variability + 0.08 * hurry)
        self.slant_sigma = max(0.6, style.slant_jitter_deg) * (0.75 + 0.35 * hurry)
        self.breath_rng = np.random.default_rng(contextual_seed(seed, 0xA17))

    def next_size_factor(self) -> float:
        z = self.ar_size.next()
        return 1.0 + self.size_sigma * z

    def next_slant_deg(self) -> float:
        base = self.style.slant_deg + self.fatigue.slant_boost_deg + 2.4 * self.hurry
        return base + self.slant_sigma * self.ar_slant.next()

    def next_spacing_factor(self) -> float:
        z = self.ar_space.next()
        return float(np.clip(1.0 + self.space_sigma * z, 0.60, 1.45))

    def next_breathing_mm(self) -> float:
        """Per-letter vertical foot breathing in [-0.15, +0.25] mm (gravity settles toward baseline)."""
        v = 0.09 * self.ar_breath.next() + 0.05 * float(self.breath_rng.normal())
        return float(np.clip(v, -0.15, 0.25))

    def _arc_raw(self, x_mm: np.ndarray | float) -> np.ndarray:
        u = (np.asarray(x_mm, dtype=np.float64) - self.x_start_mm) / self.wrist_span_mm
        return self.wrist_amp_mm * (
            0.72 * np.sin(2.0 * math.pi * u + self.wrist_phase)
            + 0.28 * np.sin(math.pi * u + 0.5 * self.wrist_phase)
        )

    def wrist_arc_mm(self, x_mm: np.ndarray | float) -> np.ndarray:
        """Wrist-pivot arc grounded at pen-down: zero at ``x_start_mm`` (pen touches target line)."""
        return 0.75 * (self._arc_raw(x_mm) - self._arc0)

    def ground_for_width(self, line_width_mm: float) -> None:
        """Short isolated labels (<15 mm) barely engage forearm pivot."""
        scale = min(1.0, max(0.15, line_width_mm / 18.0))
        self.wrist_amp_mm *= scale
        self._arc0 = float(self._arc_raw(self.x_start_mm))


class SmoothInstanceWarp:
    """C1-smooth non-linear 2D displacement field: zero sawtooth, zero geometric clones.

    Two scales act together:
      * page-level low-frequency fBm (26..40 mm & 9..14 mm) — shared hand drift across neighbours;
      * instance-local smooth field (wavelength ~2.2*x_height, C1 quintic Perlin) — bends each
        letter's strokes slightly differently (top leans/bows differently from foot), so two
        consecutive ``н`` or ``1`` never share a geometric transform even on 1-allograph fonts.
    """

    def __init__(self, seed: int, style: StyleParams, hurry: float) -> None:
        s1 = contextual_seed(seed, 0xB01)
        s2 = contextual_seed(seed, 0xB02)
        s3 = contextual_seed(seed, 0xB03)
        s4 = contextual_seed(seed, 0xB04)
        self.page_x = Perlin2D(s1)
        self.page_y = Perlin2D(s2)
        self.loc_x = Perlin2D(s3)
        self.loc_y = Perlin2D(s4)
        self.page_scale_mm = 32.0
        self.page_amp_mm = float(np.clip(style.hand_noise_amp * (0.85 + 0.5 * hurry), 0.02, 0.22))
        self.loc_scale_mm = 2.4
        self.loc_amp_mm = (0.022 + 0.055 * style.size_variability / 0.25) * (0.85 + 0.45 * hurry)

    def prepare_glyph(self, glyph_cx: float, glyph_cy: float) -> tuple[float, ...]:
        """Batched 5-point page + local stencils evaluated ONCE per glyph (4 vector Perlin calls).

        Wavelengths are 32 mm / 2.4 mm vs ~1.5 mm glyph width: first-order expansion error is
        <0.001 mm while keeping identical C1 displacement at shared stroke joints of a glyph.
        Returns ``(dx0, dxx, dxy, dy0, dyx, dyy)`` in mm (``dxx/dxy`` per mm offset from center).
        """
        h_loc = 0.35
        h_pg = 0.04
        lx = glyph_cx / self.loc_scale_mm
        ly = glyph_cy / self.loc_scale_mm
        px = glyph_cx / self.page_scale_mm
        py = glyph_cy / (self.page_scale_mm * 0.75)
        offs_x = (0.0, h_loc, -h_loc, 0.0, 0.0)
        offs_y = (0.0, 0.0, 0.0, h_loc, -h_loc)
        pg_x = (0.0, h_pg, -h_pg, 0.0, 0.0)
        sx = np.asarray([*(lx + o for o in offs_x), *(px + o for o in pg_x)])
        sy = np.asarray([*(ly + o for o in offs_y), *(py + o for o in offs_y)])
        vx = self.loc_x.sample(sx[:5], sy[:5])
        vy = self.loc_y.sample(sx[:5] + 3.7, sy[:5] - 5.2)
        ppx = self.page_x.sample(sx[5:], sy[5:])
        ppy = self.page_y.sample(sx[5:] + 7.3, sy[5:] - 3.1)

        la = self.loc_amp_mm
        bx, gxx, gxy = float(vx[0]), float(vx[1] - vx[2]), float(vx[3] - vx[4])
        by, gyx, gyy = float(vy[0]), float(vy[1] - vy[2]), float(vy[3] - vy[4])
        inv_l = 1.0 / self.loc_scale_mm
        pa_x = self.page_amp_mm * 0.75
        pa_y = self.page_amp_mm
        inv_px = 1.0 / self.page_scale_mm
        inv_py = 1.0 / (self.page_scale_mm * 0.75)
        return (
            pa_x * float(ppx[0]) + la * bx,
            pa_x * (float(ppx[1] - ppx[2]) / (2.0 * h_pg)) * inv_px + la * gxx * inv_l,
            pa_x * (float(ppx[3] - ppx[4]) / (2.0 * h_pg)) * inv_py + la * gxy * inv_l,
            pa_y * float(ppy[0]) + la * by,
            pa_y * (float(ppy[1] - ppy[2]) / (2.0 * h_pg)) * inv_px + la * gyx * inv_l,
            pa_y * (float(ppy[3] - ppy[4]) / (2.0 * h_pg)) * inv_py + la * gyy * inv_l,
        )

    @staticmethod
    def apply_prepared(
        pts: np.ndarray, *, glyph_cx: float, glyph_cy: float, coeffs: tuple[float, ...]
    ) -> np.ndarray:
        if len(pts) < 2:
            return pts
        dx0, dxx, dxy, dy0, dyx, dyy = coeffs
        ox = pts[:, 0] - glyph_cx
        oy = pts[:, 1] - glyph_cy
        out = np.empty_like(pts)
        out[:, 0] = pts[:, 0] + dx0 + dxx * ox + dxy * oy
        out[:, 1] = pts[:, 1] + dy0 + dyx * ox + dyy * oy
        return out

    def apply(self, pts: np.ndarray, *, glyph_cx: float, glyph_cy: float) -> np.ndarray:
        return self.apply_prepared(
            pts,
            glyph_cx=glyph_cx,
            glyph_cy=glyph_cy,
            coeffs=self.prepare_glyph(glyph_cx, glyph_cy),
        )


def simplify_loops_for_hurry(
    pts: np.ndarray,
    *,
    hurry: float,
    x_height_mm: float,
) -> np.ndarray:
    """Under high hurry a fast ballpoint pen narrows tiny loops toward their chord (no zig-zag)."""
    if hurry < 0.35 or len(pts) < 8:
        return pts
    out = pts.copy()
    n = len(pts)
    chords = np.linalg.norm(pts - np.roll(pts, max(2, n // 4), axis=0), axis=1)
    small = chords < 0.16 * x_height_mm
    if not np.any(small):
        return pts
    k = max(1, round(0.04 * x_height_mm / 0.05))
    sm = pts.copy()
    for _ in range(k):
        sm = 0.25 * np.roll(sm, 1, axis=0) + 0.50 * sm + 0.25 * np.roll(sm, -1, axis=0)
    alpha = float(np.clip((hurry - 0.35) / 0.65, 0.0, 1.0)) * 0.45
    w = (alpha * small.astype(np.float64))[:, None]
    out = out * (1.0 - w) + sm * w
    out[0] = pts[0]
    out[-1] = pts[-1]
    return out
