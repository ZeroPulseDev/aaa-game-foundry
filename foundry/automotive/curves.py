"""Curve primitives for the automotive production system (numpy only).

Design curves are C2 natural cubic splines through designer control points, parameterised by
chord length so they can turn back on themselves. ``Spline2D.y_at(x)`` inverts monotone curves.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def _natural_second_derivs(s: np.ndarray, y: np.ndarray) -> np.ndarray:
    n = len(s)
    if n < 3:
        return np.zeros_like(y)
    h = np.diff(s)
    a = np.zeros((n, n))
    b = np.zeros((n,) + y.shape[1:])
    a[0, 0] = a[-1, -1] = 1.0
    for i in range(1, n - 1):
        a[i, i - 1] = h[i - 1]
        a[i, i] = 2 * (h[i - 1] + h[i])
        a[i, i + 1] = h[i]
        b[i] = 6 * ((y[i + 1] - y[i]) / h[i] - (y[i] - y[i - 1]) / h[i - 1])
    return np.linalg.solve(a, b)


def _clamped_second_derivs(s: np.ndarray, y: np.ndarray, d_lo=None, d_hi=None) -> np.ndarray:
    """Cubic-spline second derivatives with a prescribed first derivative at either end
    (``None`` keeps that end natural)."""
    n = len(s)
    h = np.diff(s)
    a = np.zeros((n, n))
    b = np.zeros(n)
    for i in range(1, n - 1):
        a[i, i - 1] = h[i - 1]
        a[i, i] = 2 * (h[i - 1] + h[i])
        a[i, i + 1] = h[i]
        b[i] = 6 * ((y[i + 1] - y[i]) / h[i] - (y[i] - y[i - 1]) / h[i - 1])
    if d_lo is None:
        a[0, 0] = 1.0
    else:
        a[0, 0], a[0, 1] = 2 * h[0], h[0]
        b[0] = 6 * ((y[1] - y[0]) / h[0] - d_lo)
    if d_hi is None:
        a[-1, -1] = 1.0
    else:
        a[-1, -2], a[-1, -1] = h[-1], 2 * h[-1]
        b[-1] = 6 * (d_hi - (y[-1] - y[-2]) / h[-1])
    return np.linalg.solve(a, b)


@dataclass
class Spline1D:
    """Natural cubic spline y(x) through (x_i, y_i), x strictly increasing; linear outside."""

    x: np.ndarray
    y: np.ndarray
    slope_lo: float | None = None  # optional clamped end slopes (default: natural ends)
    slope_hi: float | None = None

    def __post_init__(self):
        self.x = np.asarray(self.x, float)
        self.y = np.asarray(self.y, float)
        order = np.argsort(self.x)
        self.x, self.y = self.x[order], self.y[order]
        if np.any(np.diff(self.x) <= 0):
            raise ValueError("Spline1D needs strictly increasing x")
        if self.slope_lo is None and self.slope_hi is None:
            self.m = _natural_second_derivs(self.x, self.y)
        else:
            self.m = _clamped_second_derivs(self.x, self.y, self.slope_lo, self.slope_hi)

    def __call__(self, xq) -> np.ndarray:
        xq = np.asarray(xq, float)
        x, y, m = self.x, self.y, self.m
        i = np.clip(np.searchsorted(x, xq) - 1, 0, len(x) - 2)
        h = x[i + 1] - x[i]
        a = (x[i + 1] - xq) / h
        b = (xq - x[i]) / h
        out = a * y[i] + b * y[i + 1] + ((a ** 3 - a) * m[i] + (b ** 3 - b) * m[i + 1]) * h * h / 6
        # Linear extrapolation with the end slopes.
        lo, hi = xq < x[0], xq > x[-1]
        if np.any(lo):
            d0 = (y[1] - y[0]) / (x[1] - x[0]) - (x[1] - x[0]) * (2 * m[0] + m[1]) / 6
            out = np.where(lo, y[0] + d0 * (xq - x[0]), out)
        if np.any(hi):
            d1 = (y[-1] - y[-2]) / (x[-1] - x[-2]) + (x[-1] - x[-2]) * (m[-2] + 2 * m[-1]) / 6
            out = np.where(hi, y[-1] + d1 * (xq - x[-1]), out)
        return out

    def deriv(self, xq, eps: float = 1e-4) -> np.ndarray:
        return (self(np.asarray(xq) + eps) - self(np.asarray(xq) - eps)) / (2 * eps)


class SplineND:
    """Natural cubic spline through N-D points, chord-length parameterised (C2)."""

    def __init__(self, pts):
        self.p = np.asarray(pts, float)
        d = np.linalg.norm(np.diff(self.p, axis=0), axis=1)
        self.s = np.concatenate([[0.0], np.cumsum(d)])
        self.length_hint = float(self.s[-1])
        self.m = _natural_second_derivs(self.s, self.p)

    def __call__(self, u) -> np.ndarray:
        """Evaluate at normalised parameter u in [0, 1] (chord-length based)."""
        sq = np.asarray(u, float) * self.s[-1]
        s, p, m = self.s, self.p, self.m
        i = np.clip(np.searchsorted(s, sq) - 1, 0, len(s) - 2)
        h = (s[i + 1] - s[i])[..., None]
        a = ((s[i + 1] - sq)[..., None]) / h
        b = ((sq - s[i])[..., None]) / h
        return a * p[i] + b * p[i + 1] + ((a ** 3 - a) * m[i] + (b ** 3 - b) * m[i + 1]) * h * h / 6

    def sample(self, n: int) -> np.ndarray:
        return resample(self(np.linspace(0, 1, max(4 * n, 200))), n)


def resample(pts: np.ndarray, n: int) -> np.ndarray:
    """Resample a polyline to n points uniformly spaced in arc length."""
    pts = np.asarray(pts, float)
    d = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(d)])
    if s[-1] <= 0:
        return np.repeat(pts[:1], n, axis=0)
    t = np.linspace(0, s[-1], n)
    return np.stack([np.interp(t, s, pts[:, k]) for k in range(pts.shape[1])], axis=1)


def arclength(pts: np.ndarray) -> float:
    return float(np.linalg.norm(np.diff(np.asarray(pts, float), axis=0), axis=1).sum())


def cubic_bezier(p0, p1, p2, p3, t) -> np.ndarray:
    t = np.asarray(t, float)[..., None]
    return ((1 - t) ** 3) * p0 + 3 * ((1 - t) ** 2) * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3 * p3


def unit(v) -> np.ndarray:
    v = np.asarray(v, float)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n == 0, 1, n)


def smoothstep(a: float, b: float, x) -> np.ndarray:
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def curvature_2d(pts: np.ndarray) -> np.ndarray:
    """Discrete curvature (1/m) at interior points of a 2-D polyline."""
    a, b, c = pts[:-2], pts[1:-1], pts[2:]
    ab = np.linalg.norm(b - a, axis=1)
    bc = np.linalg.norm(c - b, axis=1)
    ca = np.linalg.norm(a - c, axis=1)
    cross = (b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        k = 2 * cross / (ab * bc * ca)
    return np.nan_to_num(k)
