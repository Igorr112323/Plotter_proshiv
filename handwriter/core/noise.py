"""Seeded randomness and smooth 1-D noise used by the handwriting engine.

Everything in the engine draws randomness from an explicit RNG stream so a
fixed "seed" (зерно) reproduces the exact same page.
"""

from __future__ import annotations

import math
import random
from typing import List, Sequence


class Rng:
    """A small deterministic random stream with convenience helpers."""

    def __init__(self, seed: int) -> None:
        self.seed = int(seed) & 0xFFFFFFFF
        self._r = random.Random(self.seed)

    def derive(self, *parts: int) -> "Rng":
        """Create an independent child stream from this one and some keys."""
        h = self.seed
        for p in parts:
            h = (h * 0x9E3779B1 ^ (int(p) & 0xFFFFFFFF)) & 0xFFFFFFFF
            h = (h * 0x85EBCA77 + 0xC2B2AE3D) & 0xFFFFFFFF
        return Rng(h)

    # -- basic draws -------------------------------------------------------
    def uniform(self, a: float = 0.0, b: float = 1.0) -> float:
        return self._r.uniform(a, b)

    def gauss(self, mu: float = 0.0, sigma: float = 1.0) -> float:
        return self._r.gauss(mu, sigma)

    def randint(self, a: int, b: int) -> int:
        return self._r.randint(a, b)

    def choice(self, seq: Sequence):
        return self._r.choice(seq)

    def chance(self, p: float) -> bool:
        return self._r.random() < p

    def signed(self, amplitude: float) -> float:
        """Uniform value in [-amplitude, amplitude]."""
        return self._r.uniform(-amplitude, amplitude)

    def pick_avoiding(self, seq: Sequence, avoid=None):
        """Pick a random item, preferring one different from `avoid`."""
        if len(seq) <= 1:
            return seq[0]
        item = self._r.choice(seq)
        if avoid is not None and item == avoid and self._r.random() < 0.85:
            for _ in range(4):
                item = self._r.choice(seq)
                if item != avoid:
                    break
        return item


def _hermite(p0: float, p1: float, m0: float, m1: float, t: float) -> float:
    t2 = t * t
    t3 = t2 * t
    return (
        (2 * t3 - 3 * t2 + 1) * p0
        + (t3 - 2 * t2 + t) * m0
        + (-2 * t3 + 3 * t2) * p1
        + (t3 - t2) * m1
    )


class Noise1D:
    """Smooth value noise on an arbitrary 1-D domain (cubic Hermite).

    `wavelength` is the average distance between control knots.  The noise is
    normalized to roughly [-1, 1].
    """

    def __init__(self, rng: Rng, wavelength: float, amplitude: float = 1.0,
                 octaves: int = 2) -> None:
        self.wavelength = max(1e-6, float(wavelength))
        self.amplitude = float(amplitude)
        self._octaves: List[tuple] = []
        wl = self.wavelength
        amp = 1.0
        total = 0.0
        for _ in range(max(1, octaves)):
            spacing = max(1e-6, wl)
            # Control values are generated lazily per integer node.
            self._octaves.append((spacing, amp, rng.derive(rng.randint(0, 2 ** 30))))
            total += amp
            wl *= 0.45
            amp *= 0.5
        self._norm = 1.0 / total if total else 1.0

    def _raw(self, oct_idx: int, x: float) -> float:
        spacing, _, rng = self._octaves[oct_idx]
        t = x / spacing
        i = math.floor(t)
        f = t - i
        # Values at integer nodes, deterministically derived from the index.
        v0 = self._node(oct_idx, i)
        v1 = self._node(oct_idx, i + 1)
        m0 = (self._node(oct_idx, i + 1) - self._node(oct_idx, i - 1)) * 0.5
        m1 = (self._node(oct_idx, i + 2) - self._node(oct_idx, i)) * 0.5
        return _hermite(v0, v1, m0, m1, f)

    def _node(self, oct_idx: int, i: int) -> float:
        spacing, _, rng = self._octaves[oct_idx]
        # Cheap deterministic hash -> uniform [-1, 1].  Pure function of the
        # node index and the stream seed — no caching needed.
        h = (i * 374761393 + rng.seed * 668265263) & 0xFFFFFFFF
        h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
        return ((h & 0xFFFF) / 32767.5) - 1.0

    def __call__(self, x: float) -> float:
        total = 0.0
        for oct_idx, (spacing, amp, _) in enumerate(self._octaves):
            total += self._raw(oct_idx, x) * amp
        return total * self._norm * self.amplitude


class LineDrift:
    """Slow vertical drift of a text line (tilt + gentle waviness)."""

    def __init__(self, rng: Rng, tilt_deg: float, wave_mm: float, span_mm: float) -> None:
        self.tilt = math.tan(math.radians(tilt_deg))
        self.wave = Noise1D(rng.derive(11), wavelength=max(40.0, span_mm * 0.45),
                            amplitude=max(0.0, wave_mm), octaves=2)
        self.wave2 = Noise1D(rng.derive(12), wavelength=max(90.0, span_mm * 1.1),
                             amplitude=max(0.0, wave_mm) * 0.6, octaves=1)

    def offset(self, x_mm: float, x0: float) -> float:
        """Vertical offset (mm) at horizontal position x_mm relative to line start x0."""
        dx = x_mm - x0
        return self.tilt * dx + self.wave(dx) + self.wave2(dx)
