"""Geometry queries shared by the modeling lanes (numpy only)."""

from __future__ import annotations

import numpy as np

from .mesh import PolyMesh


def tri_closest(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Closest points on triangles (a, b, c) to points p; all (n, 3) (Ericson, vectorised)."""
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = (ab * ap).sum(-1), (ac * ap).sum(-1)
    bp = p - b
    d3, d4 = (ab * bp).sum(-1), (ac * bp).sum(-1)
    cp = p - c
    d5, d6 = (ab * cp).sum(-1), (ac * cp).sum(-1)
    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2
    den = np.where(np.abs(va + vb + vc) > 1e-300, va + vb + vc, 1e-300)
    q = a + ab * (vb / den)[..., None] + ac * (vc / den)[..., None]
    m1 = (d1 <= 0) & (d2 <= 0)
    m2 = (d3 >= 0) & (d4 <= d3)
    m3 = (d6 >= 0) & (d5 <= d6)
    t = d1 / np.where(d1 - d3 != 0, d1 - d3, 1e-300)
    m4 = (vc <= 0) & (d1 >= 0) & (d3 <= 0)
    q = np.where(m4[..., None], a + ab * t[..., None], q)
    t = d2 / np.where(d2 - d6 != 0, d2 - d6, 1e-300)
    m5 = (vb <= 0) & (d2 >= 0) & (d6 <= 0)
    q = np.where(m5[..., None], a + ac * t[..., None], q)
    t = (d4 - d3) / np.where((d4 - d3) + (d5 - d6) != 0, (d4 - d3) + (d5 - d6), 1e-300)
    m6 = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0)
    q = np.where(m6[..., None], b + (c - b) * t[..., None], q)
    q = np.where(m3[..., None], c, q)
    q = np.where(m2[..., None], b, q)
    q = np.where(m1[..., None], a, q)
    return q


class TriGrid:
    """Uniform grid over triangle bounding boxes for nearest-point queries."""

    def __init__(self, verts: np.ndarray, tris: np.ndarray, cell: float | None = None):
        self.V = np.asarray(verts, float)
        self.T = np.asarray(tris, int)
        A, B, C = self.V[self.T[:, 0]], self.V[self.T[:, 1]], self.V[self.T[:, 2]]
        self.A, self.B, self.C = A, B, C
        if cell is None:
            el = np.linalg.norm(B - A, axis=1).mean() if len(A) else 1.0
            cell = max(2.5 * el, 1e-4)
        self.cell = cell
        lo = np.floor(np.minimum(np.minimum(A, B), C) / cell).astype(np.int64)
        hi = np.floor(np.maximum(np.maximum(A, B), C) / cell).astype(np.int64)
        keys, tids = [], []
        span = hi - lo + 1
        for dx in range(int(span[:, 0].max())):
            for dy in range(int(span[:, 1].max())):
                for dz in range(int(span[:, 2].max())):
                    m = (dx < span[:, 0]) & (dy < span[:, 1]) & (dz < span[:, 2])
                    idx = np.nonzero(m)[0]
                    keys.append(self._key(lo[idx] + np.array([dx, dy, dz])))
                    tids.append(idx)
        k = np.concatenate(keys)
        t = np.concatenate(tids)
        o = np.argsort(k, kind="stable")
        self.k, self.t = k[o], t[o]
        fn = np.cross(B - A, C - A)
        self.fn = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-30)

    @staticmethod
    def _key(g):
        return (g[:, 0] + 200000) * 400000 * 400000 + (g[:, 1] + 200000) * 400000 + (g[:, 2] + 200000)

    def nearest(self, P: np.ndarray):
        """Returns (closest points, triangle index, distance)."""
        P = np.asarray(P, float)
        n = len(P)
        best_d = np.full(n, np.inf)
        best_q = np.zeros((n, 3))
        best_t = np.full(n, -1)
        g = np.floor(P / self.cell).astype(np.int64)
        cells, inv = np.unique(g, axis=0, return_inverse=True)
        inv = inv.ravel()
        offs = np.array([[dx, dy, dz] for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)])
        order = np.argsort(inv, kind="stable")
        bounds = np.searchsorted(inv[order], np.arange(len(cells) + 1))
        for ci in range(len(cells)):
            pts = order[bounds[ci]:bounds[ci + 1]]
            kk = self._key(cells[ci] + offs)
            l = np.searchsorted(self.k, kk, "left")
            r = np.searchsorted(self.k, kk, "right")
            cand = np.unique(np.concatenate([self.t[a:b] for a, b in zip(l, r)])) if np.any(r > l) else np.zeros(0, int)
            if not len(cand):
                continue
            p = P[pts][:, None, :]
            q = tri_closest(p, self.A[cand][None], self.B[cand][None], self.C[cand][None])
            d = np.linalg.norm(q - p, axis=2)
            j = np.argmin(d, axis=1)
            best_d[pts] = d[np.arange(len(pts)), j]
            best_q[pts] = q[np.arange(len(pts)), j]
            best_t[pts] = cand[j]
        far = np.nonzero(best_d > self.cell)[0]
        for s in range(0, len(far), 64):
            pts = far[s:s + 64]
            for c0 in range(0, len(self.A), 20000):
                sl = slice(c0, c0 + 20000)
                p = P[pts][:, None, :]
                q = tri_closest(p, self.A[sl][None], self.B[sl][None], self.C[sl][None])
                d = np.linalg.norm(q - p, axis=2)
                j = np.argmin(d, axis=1)
                dj = d[np.arange(len(pts)), j]
                better = dj < best_d[pts]
                best_d[pts[better]] = dj[better]
                best_q[pts[better]] = q[np.arange(len(pts)), j][better]
                best_t[pts[better]] = (c0 + j)[better]
        return best_q, best_t, best_d


def closest_points(target: PolyMesh, P: np.ndarray):
    T = target.triangles()
    g = TriGrid(target.verts, T)
    q, t, d = g.nearest(P)
    vn = target.vertex_normals()
    # interpolate vertex normals barycentrically for a smooth projection direction
    A, B, C = target.verts[T[t, 0]], target.verts[T[t, 1]], target.verts[T[t, 2]]
    w = barycentric(q, A, B, C)
    n = vn[T[t, 0]] * w[:, :1] + vn[T[t, 1]] * w[:, 1:2] + vn[T[t, 2]] * w[:, 2:]
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
    return q, n


def barycentric(p, a, b, c):
    v0, v1, v2 = b - a, c - a, p - a
    d00, d01, d11 = (v0 * v0).sum(1), (v0 * v1).sum(1), (v1 * v1).sum(1)
    d20, d21 = (v2 * v0).sum(1), (v2 * v1).sum(1)
    den = np.where(np.abs(d00 * d11 - d01 * d01) > 1e-300, d00 * d11 - d01 * d01, 1e-300)
    v = (d11 * d20 - d01 * d21) / den
    w = (d00 * d21 - d01 * d20) / den
    return np.stack([1 - v - w, v, w], 1)


def distance_to_mesh(target: PolyMesh, P: np.ndarray) -> np.ndarray:
    g = TriGrid(target.verts, target.triangles())
    return g.nearest(P)[2]
