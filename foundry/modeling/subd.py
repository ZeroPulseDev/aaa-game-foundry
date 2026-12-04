"""Catmull-Clark subdivision with semi-sharp creases (Lane B core), numpy only.

Rules (DeRose, Kass and Truong 1998, as used by OpenSubdiv with "edge and corner" boundary
interpolation, which is Blender's Subdivision Surface default *Keep Corners*):

* face point: centroid of the face.
* edge point: smooth edges (v0 + v1 + f0 + f1) / 4; sharp edges (sharpness >= 1) and boundary
  edges the midpoint; 0 < s < 1 blends the two.
* vertex point, by the number of incident sharp edges (boundary edges count as infinitely sharp):
  0 or 1 -> smooth rule (Q + 2R + (n - 3) v) / n; 2 -> crease rule (e0 + 6 v + e1) / 8;
  3 or more, a boundary vertex with only two edges, or a declared corner -> unchanged.
  A crease vertex whose mean incident sharpness is below 1 blends smooth and crease rules.
* child edges inherit max(s - 1, 0) (infinitely sharp stays infinite, >= 10).

Vertex ordering: the subdivided mesh lists the parent vertices first (same indices), then edge
points, then face points, so landmarks and corner sets keep their indices across levels.

``limit_positions`` pushes the vertices of a subdivided all-quad mesh to the limit surface with the
standard stencils (smooth (n^2 v + 4 sum e + sum f) / (n (n + 5)); crease (e0 + 4 v + e1) / 6;
corner fixed). Blender's modifier evaluates the limit surface by default (``use_limit_surface``).
"""

from __future__ import annotations

import numpy as np

from .mesh import INF_SHARP, PolyMesh, edge_key


def _topology(m: PolyMesh):
    fs = np.array([len(f) for f in m.faces], int)
    fo = np.concatenate([[0], np.cumsum(fs)[:-1]])
    fv = np.fromiter((i for f in m.faces for i in f), int, count=int(fs.sum()))
    fid = np.repeat(np.arange(len(fs)), fs)
    loc = np.arange(len(fv)) - fo[fid]
    nxt = fv[fo[fid] + (loc + 1) % fs[fid]]
    a, b = np.minimum(fv, nxt), np.maximum(fv, nxt)
    key = a.astype(np.int64) * (len(m.verts) + 1) + b
    ukey, ce = np.unique(key, return_inverse=True)
    ce = ce.ravel()
    E = np.stack([ukey // (len(m.verts) + 1), ukey % (len(m.verts) + 1)], 1).astype(int)
    efc = np.bincount(ce, minlength=len(E))
    return fs, fo, fv, fid, loc, ce, E, efc


def _sharpness(m: PolyMesh, E: np.ndarray, efc: np.ndarray) -> np.ndarray:
    s = np.zeros(len(E))
    if m.creases:
        lut = {k: v for k, v in m.creases.items()}
        for i, (a, b) in enumerate(E):
            v = lut.get((int(a), int(b)))
            if v:
                s[i] = v
    s[efc == 1] = np.inf  # boundary edges: infinitely sharp
    return s


def subdivide(m: PolyMesh, levels: int = 1) -> PolyMesh:
    out = m
    for _ in range(int(levels)):
        out = _cc_step(out)
    return out


def _cc_step(m: PolyMesh) -> PolyMesh:
    V = m.verts
    nv = len(V)
    fs, fo, fv, fid, loc, ce, E, efc = _topology(m)
    nf, ne = len(fs), len(E)
    s = _sharpness(m, E, efc)
    # face points
    FP = np.zeros((nf, 3))
    np.add.at(FP, fid, V[fv])
    FP /= fs[:, None]
    # edge points
    fsum = np.zeros((ne, 3))
    np.add.at(fsum, ce, FP[fid])
    mid = 0.5 * (V[E[:, 0]] + V[E[:, 1]])
    smooth_e = np.where(efc[:, None] >= 2, (V[E[:, 0]] + V[E[:, 1]] + fsum) / np.maximum(efc[:, None] + 2, 1), mid)
    w = np.clip(s, 0, 1)[:, None]
    EP = (1 - w) * smooth_e + w * mid
    # vertex points
    val = np.bincount(E.ravel(), minlength=nv).astype(float)
    sharp_e = s > 0
    nsharp = np.bincount(E[sharp_e].ravel(), minlength=nv)
    ssum = np.bincount(E[sharp_e].ravel(), weights=np.repeat(np.minimum(s[sharp_e], INF_SHARP), 2), minlength=nv)
    # Q: mean of incident face points; R: mean of incident edge midpoints
    nfv = np.bincount(fv, minlength=nv).astype(float)
    Q = np.zeros((nv, 3))
    np.add.at(Q, fv, FP[fid])
    Q /= np.maximum(nfv, 1)[:, None]
    R = np.zeros((nv, 3))
    np.add.at(R, E[:, 0], mid)
    np.add.at(R, E[:, 1], mid)
    R /= np.maximum(val, 1)[:, None]
    n = np.maximum(val, 1)[:, None]
    VS = (Q + 2 * R + (n - 3) * V) / n
    # crease rule: sum of the two sharp-edge neighbours
    nb = np.zeros((nv, 3))
    np.add.at(nb, E[sharp_e, 0], V[E[sharp_e, 1]])
    np.add.at(nb, E[sharp_e, 1], V[E[sharp_e, 0]])
    VC = (nb + 6 * V) / 8
    VP = VS.copy()
    crease = nsharp == 2
    vs = np.where(nsharp > 0, ssum / np.maximum(nsharp, 1), 0)
    bw = np.clip(vs, 0, 1)[:, None]
    VP[crease] = ((1 - bw) * VS + bw * VC)[crease]
    boundary_v = np.zeros(nv, bool)
    boundary_v[E[efc == 1].ravel()] = True
    corner = (nsharp >= 3) | (boundary_v & (val == 2))
    if m.corners:
        corner[list(m.corners)] = True
    VP[corner] = V[corner]
    unused = nfv == 0
    VP[unused] = V[unused]
    # new mesh: [vertex points | edge points | face points]
    newV = np.vstack([VP, EP, FP])
    prev_c = fo[fid] + (loc - 1) % fs[fid]
    q0 = fv
    q1 = nv + ce
    q2 = nv + ne + fid
    q3 = nv + ce[prev_c]
    faces = list(map(tuple, np.stack([q0, q1, q2, q3], 1).tolist()))
    tags = list(np.repeat(np.array(m.face_tags, dtype=object), fs))
    creases = {}
    for i in np.nonzero(sharp_e & (efc >= 2))[0]:
        sc = s[i] if s[i] >= INF_SHARP else max(s[i] - 1.0, 0.0)
        if sc > 0:
            a, b = int(E[i, 0]), int(E[i, 1])
            creases[edge_key(a, nv + i)] = float(sc)
            creases[edge_key(nv + i, b)] = float(sc)
    uv = None
    if m.uv is not None:
        uvF = np.zeros((nf, 2))
        np.add.at(uvF, fid, m.uv[fv])
        uvF /= fs[:, None]
        uv = np.vstack([m.uv, 0.5 * (m.uv[E[:, 0]] + m.uv[E[:, 1]]), uvF])
    return PolyMesh(newV, faces, creases, dict(m.landmarks), uv, tags, set(m.corners), dict(m.meta))


def limit_positions(m: PolyMesh) -> np.ndarray:
    """Limit-surface positions for an all-quad mesh (apply after >= 1 subdivision level)."""
    V = m.verts
    nv = len(V)
    fs, fo, fv, fid, loc, ce, E, efc = _topology(m)
    if np.any(fs != 4):
        raise ValueError("limit_positions needs an all-quad mesh (subdivide at least once)")
    s = _sharpness(m, E, efc)
    val = np.bincount(E.ravel(), minlength=nv).astype(float)
    esum = np.zeros((nv, 3))
    np.add.at(esum, E[:, 0], V[E[:, 1]])
    np.add.at(esum, E[:, 1], V[E[:, 0]])
    opp = fv[fo[fid] + (loc + 2) % 4]
    fsum = np.zeros((nv, 3))
    np.add.at(fsum, fv, V[opp])
    n = np.maximum(val, 1)[:, None]
    L = (n * n * V + 4 * esum + fsum) / (n * (n + 5))
    sharp_e = s >= 1
    nsharp = np.bincount(E[sharp_e].ravel(), minlength=nv)
    nb = np.zeros((nv, 3))
    np.add.at(nb, E[sharp_e, 0], V[E[sharp_e, 1]])
    np.add.at(nb, E[sharp_e, 1], V[E[sharp_e, 0]])
    crease = nsharp == 2
    L[crease] = ((nb + 4 * V) / 6)[crease]
    boundary_v = np.zeros(nv, bool)
    boundary_v[E[efc == 1].ravel()] = True
    corner = (nsharp >= 3) | (boundary_v & (val == 2))
    if m.corners:
        corner[list(m.corners)] = True
    L[corner] = V[corner]
    return L


def evaluate(cage: PolyMesh, levels: int = 3, limit: bool = True) -> PolyMesh:
    """Subdivide ``levels`` times and (optionally) project to the limit surface."""
    m = subdivide(cage, levels)
    if limit and levels >= 1:
        m.verts = limit_positions(m)
    m.meta = dict(cage.meta, subdivision_levels=int(levels), limit_surface=bool(limit and levels >= 1))
    return m


def fit_to_targets(cage: PolyMesh, targets: np.ndarray, levels: int = 3, iterations: int = 12,
                   fixed: np.ndarray | None = None, tol: float = 1e-5) -> tuple[PolyMesh, dict]:
    """Move cage vertices so the limit surface passes through ``targets`` (one per cage vertex).

    Cage vertices are kept by index through subdivision, so the limit position of cage vertex i
    is vertex i of the evaluated mesh. A fixed-point iteration v <- v + (target - limit(v)) is a
    Jacobi solve of the (diagonally dominant) limit-stencil system; ``fixed`` vertices do not move.
    Returns the fitted cage and a report with the residual history (measured)."""
    c = cage.copy()
    T = np.asarray(targets, float)
    hist = []
    for _ in range(int(iterations)):
        lim = evaluate(c, levels, True).verts[: len(c.verts)]
        r = T - lim
        if fixed is not None:
            r[fixed] = 0
        err = float(np.abs(r).max())
        hist.append(err)
        if err < tol:
            break
        c.verts = c.verts + r
    lim = evaluate(c, levels, True).verts[: len(c.verts)]
    res = T - lim
    if fixed is not None:
        res[fixed] = 0
    return c, {"iterations": len(hist), "max_residual_m": float(np.abs(res).max()), "history_m": [round(h, 7) for h in hist]}


def subdivision_matrix(cage: PolyMesh, levels: int = 3, limit: bool = True) -> tuple[np.ndarray, PolyMesh]:
    """Linear operator W with evaluate(cage).verts == W @ cage.verts (Catmull-Clark with the cage's
    creases is linear in the vertex positions for fixed topology). Built column-block by
    column-block from the identity. Returns (W, evaluated topology mesh)."""
    n = len(cage.verts)
    topo = evaluate(cage, levels, limit)
    W = np.zeros((len(topo.verts), n))
    probe = cage.copy()
    for k in range(0, n, 3):
        E = np.zeros((n, 3))
        cols = min(3, n - k)
        E[k:k + cols, :cols] = np.eye(cols)
        probe.verts = E
        W[:, k:k + cols] = evaluate(probe, levels, limit).verts[:, :cols]
    return W, topo


def fit_least_squares(cage: PolyMesh, shape, levels: int = 3, smooth: float = 0.02, fit_tags=None, iterations: int = 4,
                      dense: int = 260) -> tuple[PolyMesh, dict]:
    """Approximating fit of the limit surface to a design shape (u, v) -> xyz.

    Minimises |W C - T|^2 over the evaluated vertices of the fitted region plus
    smooth * |L (C - C0)|^2 (uniform cage Laplacian). T starts as shape(uv) and is then replaced,
    for ``iterations - 1`` rounds, by the closest point on a dense sampling of the shape (an
    iterative closest-point fit), so only the distance *to the surface* is penalised, not the
    tangential parameterisation (Catmull-Clark does not reproduce non-uniform parameter spacing).
    Never forces the surface through closely spaced rows, so it does not ripple. The reported
    deviation is the measured distance from evaluated vertices to the dense shape surface."""
    from .geom import TriGrid
    if cage.uv is None:
        raise ValueError("fit_least_squares needs cage uv")
    W, topo = subdivision_matrix(cage, levels, True)
    n = len(cage.verts)
    tags = np.array(topo.face_tags, dtype=object)
    mask_f = np.ones(len(topo.faces), bool) if not fit_tags else np.isin(tags, list(fit_tags))
    vin = np.zeros(len(topo.verts), bool)
    for f, ok in zip(topo.faces, mask_f):
        if ok:
            vin[list(f)] = True
    uv = topo.uv[vin]
    T = np.asarray(shape(uv[:, 0], uv[:, 1]), float)
    g = np.linspace(0, 1, dense)
    GU, GV = np.meshgrid(g, g, indexing="ij")
    S = np.asarray(shape(GU.ravel(), GV.ravel()), float)
    I, J = np.meshgrid(np.arange(dense - 1), np.arange(dense - 1), indexing="ij")
    a = (I * dense + J).ravel()
    b, c, d = a + dense, a + dense + 1, a + 1
    grid = TriGrid(S, np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)]))
    A = W[vin]
    Lm = np.zeros((n, n))
    for a, b in cage.edges():
        Lm[a, b] -= 1
        Lm[b, a] -= 1
        Lm[a, a] += 1
        Lm[b, b] += 1
    deg = np.maximum(np.diag(Lm), 1)
    Lm = Lm / deg[:, None]
    AtA = A.T @ A
    lam = smooth * float(np.mean(np.diag(AtA)))
    LL = Lm.T @ Lm
    M = AtA + lam * LL + 1e-12 * np.eye(n)
    C0 = cage.verts
    C = C0.copy()
    hist = []
    from .geom import barycentric
    GUV = np.stack([GU.ravel(), GV.ravel()], 1)
    Tri = grid.T
    for it in range(max(1, iterations)):
        C = np.linalg.solve(M, A.T @ T + lam * LL @ C0)
        P = A @ C
        q, ti, d = grid.nearest(P)
        hist.append(round(float(np.sqrt((d ** 2).mean())), 7))
        # exact target on the analytic shape: barycentric uv of the closest grid point
        w = barycentric(q, S[Tri[ti, 0]], S[Tri[ti, 1]], S[Tri[ti, 2]])
        uvq = GUV[Tri[ti, 0]] * w[:, :1] + GUV[Tri[ti, 1]] * w[:, 1:2] + GUV[Tri[ti, 2]] * w[:, 2:]
        T = np.asarray(shape(uvq[:, 0], uvq[:, 1]), float)
    out = cage.copy()
    out.verts = C
    P = A @ C
    d = grid.nearest(P)[2]
    return out, {"evaluated_vertices_fitted": int(vin.sum()), "max_dev_m": round(float(d.max()), 6), "rms_dev_m": round(float(np.sqrt((d ** 2).mean())), 6),
                 "p95_dev_m": round(float(np.percentile(d, 95)), 6), "smooth": smooth, "iterations": iterations, "rms_history_m": hist,
                 "label": "measured: distance from fitted evaluated vertices to the design shape surface"}
