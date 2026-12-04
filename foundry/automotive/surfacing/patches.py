"""Tensor-product Bezier patches, boundary-constrained patches and multi-patch surfaces.

* :class:`BezierPatch` evaluates any degree (m, n) patch and its first/second derivatives, the
  normal and exact curvature (Gaussian, mean, principal) from the fundamental forms.
* :func:`coons_patch` builds the bicubic patch whose four boundaries are given cubic Bezier
  curves (boundary-constrained generation; discrete Coons control net).
* :class:`MultiPatchSurface` is a rectangular array of patches sharing boundaries. ``enforce_g1``
  makes the control rows across every interior boundary collinear with one ratio per boundary,
  which gives tangent continuity; ``continuity()`` measures G0 gap, G1 normal angle and G2
  curvature jump across each boundary.
"""

from __future__ import annotations

from math import comb

import numpy as np

from .contracts import finite, require


def _bern(n: int, t: np.ndarray, d: int = 0) -> np.ndarray:
    """Bernstein basis of degree n (or its d-th derivative) at t: shape (len(t), n + 1)."""
    t = np.asarray(t, float)[:, None]
    if d > n:
        return np.zeros((t.shape[0], n + 1))
    if d == 0:
        k = np.arange(n + 1)[None, :]
        c = np.array([comb(n, i) for i in range(n + 1)], float)[None, :]
        return c * t ** k * (1 - t) ** (n - k)
    # d-th derivative via forward differences of degree n - d basis.
    lower = _bern(n - d, t[:, 0], 0)
    out = np.zeros((t.shape[0], n + 1))
    scale = 1.0
    for i in range(d):
        scale *= n - i
    for j in range(n - d + 1):
        for k in range(d + 1):
            out[:, j + k] += scale * (-1) ** (d - k) * comb(d, k) * lower[:, j]
    return out


class BezierPatch:
    def __init__(self, P):
        P = finite(P, "control net")
        require(P.ndim == 3 and P.shape[2] == 3 and P.shape[0] >= 2 and P.shape[1] >= 2, "control net must be (m+1, n+1, 3), m, n >= 1")
        self.P = P

    @property
    def degree(self) -> tuple[int, int]:
        return self.P.shape[0] - 1, self.P.shape[1] - 1

    def eval(self, u, v, du: int = 0, dv: int = 0) -> np.ndarray:
        u = np.atleast_1d(np.asarray(u, float))
        v = np.atleast_1d(np.asarray(v, float))
        m, n = self.degree
        Bu = _bern(m, u, du)
        Bv = _bern(n, v, dv)
        return np.einsum("ki,ijc,kj->kc", Bu, self.P, Bv)

    def grid(self, nu: int, nv: int) -> np.ndarray:
        u = np.linspace(0, 1, nu)
        v = np.linspace(0, 1, nv)
        m, n = self.degree
        return np.einsum("ai,ijc,bj->abc", _bern(m, u), self.P, _bern(n, v))

    def normal(self, u, v) -> np.ndarray:
        n = np.cross(self.eval(u, v, 1, 0), self.eval(u, v, 0, 1))
        return n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-30)

    def curvature(self, u, v) -> dict:
        Su, Sv = self.eval(u, v, 1, 0), self.eval(u, v, 0, 1)
        Suu, Suv, Svv = self.eval(u, v, 2, 0), self.eval(u, v, 1, 1), self.eval(u, v, 0, 2)
        N = np.cross(Su, Sv)
        N /= np.maximum(np.linalg.norm(N, axis=-1, keepdims=True), 1e-30)
        E, F, G = (Su * Su).sum(-1), (Su * Sv).sum(-1), (Sv * Sv).sum(-1)
        L, M, Nn = (Suu * N).sum(-1), (Suv * N).sum(-1), (Svv * N).sum(-1)
        den = np.maximum(E * G - F * F, 1e-30)
        K = (L * Nn - M * M) / den
        H = (E * Nn - 2 * F * M + G * L) / (2 * den)
        disc = np.sqrt(np.maximum(H * H - K, 0))
        return {"K": K, "H": H, "k1": H + disc, "k2": H - disc}

    def boundary(self, side: str) -> np.ndarray:
        return {"v0": self.P[:, 0], "v1": self.P[:, -1], "u0": self.P[0, :], "u1": self.P[-1, :]}[side]


def coons_patch(c0, c1, d0, d1, tol: float = 1e-9) -> BezierPatch:
    """Bicubic patch with boundaries c0 (v=0), c1 (v=1), d0 (u=0), d1 (u=1); each a (4, 3)
    cubic Bezier control polygon. Corners must agree."""
    c0, c1, d0, d1 = (finite(c, "boundary") for c in (c0, c1, d0, d1))
    for c in (c0, c1, d0, d1):
        require(c.shape == (4, 3), "boundaries must be cubic Bezier control polygons (4, 3)")
    require(np.linalg.norm(c0[0] - d0[0]) < tol and np.linalg.norm(c0[-1] - d1[0]) < tol, "corner mismatch at v=0")
    require(np.linalg.norm(c1[0] - d0[-1]) < tol and np.linalg.norm(c1[-1] - d1[-1]) < tol, "corner mismatch at v=1")
    P = np.zeros((4, 4, 3))
    P[:, 0], P[:, 3], P[0, :], P[3, :] = c0, c1, d0, d1
    for i in (1, 2):
        for j in (1, 2):
            s, t = i / 3, j / 3
            P[i, j] = ((1 - t) * c0[i] + t * c1[i] + (1 - s) * d0[j] + s * d1[j]
                       - ((1 - s) * (1 - t) * c0[0] + s * (1 - t) * c0[3] + (1 - s) * t * c1[0] + s * t * c1[3]))
    return BezierPatch(P)


class MultiPatchSurface:
    """``patches[r][c]``: patch (r, c) meets (r, c+1) along its u = 1 boundary and (r+1, c) along v = 1."""

    def __init__(self, patches: list[list[BezierPatch]], tol: float = 1e-7):
        require(len(patches) >= 1 and all(len(r) == len(patches[0]) for r in patches), "patch array must be rectangular")
        self.patches = patches
        self.tol = tol
        for r, row in enumerate(patches):
            for c, p in enumerate(row):
                if c + 1 < len(row):
                    q = row[c + 1]
                    require(p.P.shape[1] == q.P.shape[1] and np.abs(p.boundary("u1") - q.boundary("u0")).max() < tol,
                            f"patches ({r},{c}) and ({r},{c + 1}) do not share their boundary")
                if r + 1 < len(patches):
                    q = patches[r + 1][c]
                    require(p.P.shape[0] == q.P.shape[0] and np.abs(p.boundary("v1") - q.boundary("v0")).max() < tol,
                            f"patches ({r},{c}) and ({r + 1},{c}) do not share their boundary")

    def enforce_g1(self) -> "MultiPatchSurface":
        """Collinear control rows across every interior boundary (one ratio per boundary)."""
        rows, cols = len(self.patches), len(self.patches[0])
        for r in range(rows):
            for c in range(cols - 1):
                P, Q = self.patches[r][c].P, self.patches[r][c + 1].P
                a = P[-1] - P[-2]
                b = Q[1] - Q[0]
                ratio = float(np.linalg.norm(b, axis=-1).mean() / max(np.linalg.norm(a, axis=-1).mean(), 1e-12))
                Q[1] = Q[0] + a * ratio
        for r in range(rows - 1):
            for c in range(cols):
                P, Q = self.patches[r][c].P, self.patches[r + 1][c].P
                a = P[:, -1] - P[:, -2]
                b = Q[:, 1] - Q[:, 0]
                ratio = float(np.linalg.norm(b, axis=-1).mean() / max(np.linalg.norm(a, axis=-1).mean(), 1e-12))
                Q[:, 1] = Q[:, 0] + a * ratio
        return self

    def continuity(self, n: int = 25) -> list[dict]:
        out = []
        t = np.linspace(0, 1, n)
        rows, cols = len(self.patches), len(self.patches[0])
        for r in range(rows):
            for c in range(cols):
                p = self.patches[r][c]
                for (q, uvp, uvq, name) in (
                    ([None if c + 1 >= cols else self.patches[r][c + 1]][0], (np.ones(n), t), (np.zeros(n), t), f"({r},{c})|({r},{c + 1})"),
                    ([None if r + 1 >= rows else self.patches[r + 1][c]][0], (t, np.ones(n)), (t, np.zeros(n)), f"({r},{c})|({r + 1},{c})"),
                ):
                    if q is None:
                        continue
                    g0 = np.linalg.norm(p.eval(*uvp) - q.eval(*uvq), axis=1).max()
                    ang = np.degrees(np.arccos(np.clip((p.normal(*uvp) * q.normal(*uvq)).sum(1), -1, 1))).max()
                    kp, kq = p.curvature(*uvp), q.curvature(*uvq)
                    g2 = float(np.abs(kp["H"] - kq["H"]).max())
                    out.append({"boundary": name, "g0_gap": float(g0), "g1_angle_deg": float(ang), "g2_mean_curvature_jump": g2})
        return out

    def mesh(self, nu: int = 9, nv: int = 9) -> tuple[np.ndarray, list[tuple[int, int, int, int]], np.ndarray]:
        """Welded quad mesh: nu x nv samples per patch; returns verts, faces, per-vertex (r, c, u, v)."""
        rows, cols = len(self.patches), len(self.patches[0])
        U, V = cols * (nu - 1) + 1, rows * (nv - 1) + 1
        verts = np.zeros((V, U, 3))
        meta = np.zeros((V, U, 4))
        for r in range(rows):
            for c in range(cols):
                g = self.patches[r][c].grid(nu, nv)  # (nu, nv, 3)
                for i in range(nu):
                    for j in range(nv):
                        verts[r * (nv - 1) + j, c * (nu - 1) + i] = g[i, j]
                        meta[r * (nv - 1) + j, c * (nu - 1) + i] = (r, c, i / (nu - 1), j / (nv - 1))
        idx = np.arange(U * V).reshape(V, U)
        faces = [(int(idx[j, i]), int(idx[j, i + 1]), int(idx[j + 1, i + 1]), int(idx[j + 1, i])) for j in range(V - 1) for i in range(U - 1)]
        return verts.reshape(-1, 3), faces, meta.reshape(-1, 4)


def bezier_curve(P, t) -> np.ndarray:
    P = np.asarray(P, float)
    return _bern(len(P) - 1, np.atleast_1d(t)) @ P
