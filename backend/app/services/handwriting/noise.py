"""Deterministic contextual RNG + smooth 2D gradient (Perlin) hand noise in pure NumPy."""

from __future__ import annotations

import hashlib

import numpy as np


def contextual_seed(
    profile_seed: int,
    page_index: int = 0,
    line_index: int = 0,
    word_index: int = 0,
    char_index: int = 0,
    salt: int = 0,
) -> int:
    """Stable 64-bit seed from document context: reproducible per profile+position, never sequential."""
    key = f"{profile_seed}:{page_index}:{line_index}:{word_index}:{char_index}:{salt}".encode()
    return int.from_bytes(hashlib.blake2b(key, digest_size=8).digest(), "little")


def rng_for(*args: int) -> np.random.Generator:
    return np.random.default_rng(contextual_seed(*args))


class Perlin2D:
    """Classic improved 2D Perlin noise in [-1, 1], seeded permutation table (no external deps)."""

    def __init__(self, seed: int) -> None:
        rng = np.random.default_rng(seed & 0xFFFFFFFFFFFFFFFF)
        perm = np.arange(256, dtype=np.int32)
        rng.shuffle(perm)
        self.perm = np.concatenate([perm, perm])

    @staticmethod
    def _fade(t: np.ndarray) -> np.ndarray:
        return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)

    @staticmethod
    def _grad(h: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        hh = h & 7
        u = np.where(hh < 4, x, y)
        v = np.where(hh < 4, y, x)
        return np.where((hh & 1) == 0, u, -u) + np.where((hh & 2) == 0, 2.0 * v, -2.0 * v)

    def sample(self, x: np.ndarray | float, y: np.ndarray | float) -> np.ndarray:
        xs = np.asarray(x, dtype=np.float64)
        ys = np.asarray(y, dtype=np.float64)
        xi = np.floor(xs).astype(np.int32)
        yi = np.floor(ys).astype(np.int32)
        xf = xs - xi
        yf = ys - yi
        x0 = xi & 255
        y0 = yi & 255
        x1 = (x0 + 1) & 255
        y1 = (y0 + 1) & 255

        u = self._fade(xf)
        v = self._fade(yf)
        p = self.perm
        aa = p[p[x0] + y0]
        ab = p[p[x0] + y1]
        ba = p[p[x1] + y0]
        bb = p[p[x1] + y1]

        x1_lerp = self._grad(aa, xf, yf) * (1.0 - u) + self._grad(ba, xf - 1.0, yf) * u
        x2_lerp = self._grad(ab, xf, yf - 1.0) * (1.0 - u) + self._grad(bb, xf - 1.0, yf - 1.0) * u
        # 0.5 normalization keeps typical magnitude inside [-1, 1]
        return (x1_lerp * (1.0 - v) + x2_lerp * v) * 0.5

    def fbm(self, x: np.ndarray, y: np.ndarray, octaves: int = 2) -> np.ndarray:
        total = self.sample(x, y)
        amp = 0.5
        freq = 2.03
        norm = 1.0
        for _ in range(max(0, octaves - 1)):
            total = total + amp * self.sample(x * freq + 17.3, y * freq - 9.1)
            norm += amp
            amp *= 0.5
            freq *= 2.01
        return total / norm


class Smooth1D:
    """Smooth band-limited 1D noise via cubic interpolation of random control knots."""

    def __init__(self, seed: int, wavelength_mm: float = 14.0) -> None:
        rng = np.random.default_rng(seed & 0xFFFFFFFFFFFFFFFF)
        self.knots = rng.normal(0.0, 1.0, 512)
        self.wavelength = max(0.5, wavelength_mm)

    def sample(self, x_mm: np.ndarray | float) -> np.ndarray:
        t = np.asarray(x_mm, dtype=np.float64) / self.wavelength
        i = np.floor(t).astype(np.int32)
        f = t - i
        u = f * f * (3.0 - 2.0 * f)
        a = self.knots[i & 511]
        b = self.knots[(i + 1) & 511]
        return a * (1.0 - u) + b * u
