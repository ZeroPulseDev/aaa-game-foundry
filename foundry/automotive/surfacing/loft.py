"""Adaptive cross-section lofting along a spine.

``adaptive_loft(spine, section, tol)`` sweeps a section that may change along the spine
(``section(s) -> (K, 2)`` in the local (normal, binormal) frame) along a spine polyline, using
rotation-minimising frames (double reflection), and inserts stations only where they are needed:
an interval is split while the mid-station differs from the linear interpolation of its ends by
more than ``tol`` (chordal deviation of the swept surface), so straight, constant parts stay
coarse and bends or section changes get refined.
"""

from __future__ import annotations

import numpy as np

from ..curves import resample
from .contracts import require


def rmf_frames(path: np.ndarray, up: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Rotation-minimising frames (Wang et al. double reflection). Returns T, N, B per point."""
    T = np.gradient(path, axis=0)
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-30)
    N = np.zeros_like(path)
    n0 = up - T[0] * np.dot(up, T[0])
    require(np.linalg.norm(n0) > 1e-9, "up vector is parallel to the spine start")
    N[0] = n0 / np.linalg.norm(n0)
    for i in range(len(path) - 1):
        v1 = path[i + 1] - path[i]
        c1 = v1 @ v1
        if c1 < 1e-30:
            N[i + 1] = N[i]
            continue
        rL = N[i] - (2 / c1) * (v1 @ N[i]) * v1
        tL = T[i] - (2 / c1) * (v1 @ T[i]) * v1
        v2 = T[i + 1] - tL
        c2 = v2 @ v2
        N[i + 1] = rL - (2 / c2) * (v2 @ rL) * v2 if c2 > 1e-30 else rL
        N[i + 1] /= np.linalg.norm(N[i + 1])
    B = np.cross(T, N)
    return T, N, B


def adaptive_loft(spine, section, tol: float = 0.0005, up=(0.0, 0.0, 1.0), min_stations: int = 3, max_stations: int = 400,
                  closed_section: bool = True):
    """Returns (verts, faces, stations s in [0, 1])."""
    sp = np.asarray(spine, float)
    require(sp.ndim == 2 and sp.shape[1] == 3 and len(sp) >= 2, "spine must be (N >= 2, 3)")
    require(tol > 0, "tol must be positive")
    dense = resample(sp, 400)
    T, N, B = rmf_frames(dense, np.asarray(up, float))
    sec0 = np.asarray(section(0.0), float)
    require(sec0.ndim == 2 and sec0.shape[1] == 2 and len(sec0) >= 2, "section(s) must return (K >= 2, 2)")
    K = len(sec0)

    def station(s):
        i = s * (len(dense) - 1)
        k = int(min(np.floor(i), len(dense) - 2))
        f = i - k
        p = dense[k] * (1 - f) + dense[k + 1] * f
        n = N[k] * (1 - f) + N[k + 1] * f
        b = B[k] * (1 - f) + B[k + 1] * f
        sec = np.asarray(section(s), float)
        require(sec.shape == (K, 2), "section point count must not change along the spine")
        return p + sec[:, :1] * n + sec[:, 1:] * b

    stations = list(np.linspace(0, 1, min_stations))
    rings = {s: station(s) for s in stations}
    changed = True
    while changed and len(stations) < max_stations:
        changed = False
        new = [stations[0]]
        for a, b in zip(stations[:-1], stations[1:]):
            m = 0.5 * (a + b)
            rm = station(m)
            if np.linalg.norm(rm - 0.5 * (rings[a] + rings[b]), axis=1).max() > tol and (b - a) > 1e-4:
                rings[m] = rm
                new.append(m)
                changed = True
            new.append(b)
        stations = new
    verts = np.vstack([rings[s] for s in stations])
    faces = []
    cols = K if closed_section else K - 1
    for i in range(len(stations) - 1):
        for j in range(cols):
            a = i * K + j
            b = i * K + (j + 1) % K
            faces.append((a, b, b + K, a + K))
    return verts, faces, np.array(stations)
