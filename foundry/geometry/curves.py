"""Curve primitives: cubic Bezier paths, monotone cubic profiles and polyline utilities.

Everything here is numpy-only so it runs in system Python and in Blender's bundled Python.
"""

from __future__ import annotations

from typing import Sequence

import numpy as np


def cubic_bezier(p0, p1, p2, p3, t) -> np.ndarray:
    """Evaluate one cubic Bezier segment at parameters t (scalar or array). Points may be 2D or 3D."""
    p0, p1, p2, p3 = (np.asarray(p, dtype=float) for p in (p0, p1, p2, p3))
    t = np.atleast_1d(np.asarray(t, dtype=float))[:, None]
    mt = 1.0 - t
    return mt ** 3 * p0 + 3 * mt ** 2 * t * p1 + 3 * mt * t ** 2 * p2 + t ** 3 * p3


def cubic_bezier_derivative(p0, p1, p2, p3, t) -> np.ndarray:
    p0, p1, p2, p3 = (np.asarray(p, dtype=float) for p in (p0, p1, p2, p3))
    t = np.atleast_1d(np.asarray(t, dtype=float))[:, None]
    mt = 1.0 - t
    return 3 * mt ** 2 * (p1 - p0) + 6 * mt * t * (p2 - p1) + 3 * t ** 2 * (p3 - p2)


def quadratic_bezier(p0, p1, p2, t) -> np.ndarray:
    p0, p1, p2 = (np.asarray(p, dtype=float) for p in (p0, p1, p2))
    t = np.atleast_1d(np.asarray(t, dtype=float))[:, None]
    mt = 1.0 - t
    return mt ** 2 * p0 + 2 * mt * t * p1 + t ** 2 * p2


class BezierPath:
    """A chain of cubic Bezier segments. `anchors` are segment end points; `handles` holds
    (out_handle_of_anchor_i, in_handle_of_anchor_i+1) for every segment."""

    def __init__(self, anchors: Sequence[Sequence[float]], handles: Sequence[tuple[Sequence[float], Sequence[float]]]):
        if len(handles) != len(anchors) - 1:
            raise ValueError("a path with n anchors needs n-1 handle pairs")
        self.anchors = np.asarray(anchors, dtype=float)
        self.handles = [(np.asarray(a, dtype=float), np.asarray(b, dtype=float)) for a, b in handles]

    def segment(self, i: int):
        return self.anchors[i], self.handles[i][0], self.handles[i][1], self.anchors[i + 1]

    def sample(self, per_segment: int = 64) -> np.ndarray:
        pts = []
        for i in range(len(self.handles)):
            t = np.linspace(0.0, 1.0, per_segment, endpoint=(i == len(self.handles) - 1))
            pts.append(cubic_bezier(*self.segment(i), t))
        return np.vstack(pts)

    def is_g1_continuous(self, tol_deg: float = 0.5) -> bool:
        """True when the tangent direction is continuous at every interior anchor."""
        for i in range(1, len(self.anchors) - 1):
            a = self.anchors[i] - self.handles[i - 1][1]
            b = self.handles[i][0] - self.anchors[i]
            na, nb = np.linalg.norm(a), np.linalg.norm(b)
            if na < 1e-12 or nb < 1e-12:
                return False
            ang = np.degrees(np.arccos(np.clip(np.dot(a, b) / (na * nb), -1.0, 1.0)))
            if ang > tol_deg:
                return False
        return True


def pchip(x_knots: Sequence[float], y_knots: Sequence[float], x: np.ndarray) -> np.ndarray:
    """Monotone piecewise cubic Hermite interpolation (Fritsch-Carlson). No overshoot between knots,
    which keeps design profiles from bulging past their control values."""
    xk = np.asarray(x_knots, dtype=float)
    yk = np.asarray(y_knots, dtype=float)
    if np.any(np.diff(xk) <= 0):
        raise ValueError("x knots must be strictly increasing")
    x = np.asarray(x, dtype=float)
    h = np.diff(xk)
    delta = np.diff(yk) / h
    n = len(xk)
    d = np.zeros(n)
    if n == 2:
        d[:] = delta[0]
    else:
        for k in range(1, n - 1):
            if delta[k - 1] * delta[k] <= 0:
                d[k] = 0.0
            else:
                w1 = 2 * h[k] + h[k - 1]
                w2 = h[k] + 2 * h[k - 1]
                d[k] = (w1 + w2) / (w1 / delta[k - 1] + w2 / delta[k])
        d[0] = _pchip_end(h[0], h[1], delta[0], delta[1])
        d[-1] = _pchip_end(h[-1], h[-2], delta[-1], delta[-2])
    xc = np.clip(x, xk[0], xk[-1])
    idx = np.clip(np.searchsorted(xk, xc) - 1, 0, n - 2)
    t = (xc - xk[idx]) / h[idx]
    h00 = 2 * t ** 3 - 3 * t ** 2 + 1
    h10 = t ** 3 - 2 * t ** 2 + t
    h01 = -2 * t ** 3 + 3 * t ** 2
    h11 = t ** 3 - t ** 2
    return h00 * yk[idx] + h10 * h[idx] * d[idx] + h01 * yk[idx + 1] + h11 * h[idx] * d[idx + 1]


def _pchip_end(h0, h1, del0, del1):
    d = ((2 * h0 + h1) * del0 - h0 * del1) / (h0 + h1)
    if np.sign(d) != np.sign(del0):
        return 0.0
    if np.sign(del0) != np.sign(del1) and abs(d) > abs(3 * del0):
        return 3 * del0
    return d


def polyline_length(pts: np.ndarray) -> float:
    return float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)))


def resample_polyline(pts: np.ndarray, n: int) -> np.ndarray:
    """Resample an open polyline to n points evenly spaced by arc length (end points kept)."""
    pts = np.asarray(pts, dtype=float)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    keep = np.concatenate([[True], seg > 1e-12])
    pts = pts[keep]
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    if len(pts) < 2:
        return np.repeat(pts[:1], n, axis=0)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    target = np.linspace(0.0, s[-1], n)
    return np.column_stack([np.interp(target, s, pts[:, k]) for k in range(pts.shape[1])])


def moving_average(y: np.ndarray, window: int) -> np.ndarray:
    """Edge-preserving moving average (window shrinks at the ends)."""
    y = np.asarray(y, dtype=float)
    if window <= 1:
        return y.copy()
    c = np.cumsum(np.concatenate([[0.0], y]))
    half = window // 2
    out = np.empty_like(y)
    for i in range(len(y)):
        a, b = max(0, i - half), min(len(y), i + half + 1)
        out[i] = (c[b] - c[a]) / (b - a)
    return out


def turning_angles_deg(pts: np.ndarray, closed: bool = False) -> np.ndarray:
    """Angle between successive segments of a polyline; a smoothness measure for profiles."""
    p = np.asarray(pts, dtype=float)
    if closed:
        p = np.vstack([p[-1:], p, p[:1]])
    a = p[1:-1] - p[:-2]
    b = p[2:] - p[1:-1]
    na = np.linalg.norm(a, axis=1)
    nb = np.linalg.norm(b, axis=1)
    ok = (na > 1e-12) & (nb > 1e-12)
    cos = np.ones(len(a))
    cos[ok] = np.einsum("ij,ij->i", a[ok], b[ok]) / (na[ok] * nb[ok])
    return np.degrees(np.arccos(np.clip(cos, -1.0, 1.0)))


def fit_circle(points: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Algebraic least-squares circle fit (Kasa). Returns centre, radius and RMS residual."""
    p = np.asarray(points, dtype=float)
    A = np.column_stack([2 * p[:, 0], 2 * p[:, 1], np.ones(len(p))])
    b = (p ** 2).sum(axis=1)
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy, c = sol
    r = float(np.sqrt(max(c + cx ** 2 + cy ** 2, 0.0)))
    resid = float(np.sqrt(np.mean((np.linalg.norm(p - [cx, cy], axis=1) - r) ** 2)))
    return np.array([cx, cy]), r, resid
