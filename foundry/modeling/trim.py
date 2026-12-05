"""Conforming trims and recesses for precision surfaces (Phase 2B.2.3).

The 2B.2.2 band trim matched the rim loop one-to-one to the grid's staircase border, so the rim
spacing (and every roll and wall ring built from it) inherited the staircase's irregularity: rim
vertices bunched where the staircase ran across the outline and spread where it ran along it.
That irregular spacing is what showed as stepped zebra stripes around the rim. The local density
box also switched the grid spacing abruptly, which showed as a line in the wireframe.

This module builds the trimmed region so that nothing near the rim depends on the grid:

* the **rim** is sampled on the exact outline with even metric spacing, refined by turning angle
  at corners; sharp corners can be kept exactly (``corner_mode='mitre'``);
* two **offset rings** outside the rim, sampled one-to-one with it, give a strip of rim-aligned
  quads on the exact surface (the first surface row next to the roll is regular);
* the grid cells beyond a margin are kept untouched and joined to the outer ring by a
  **zipper triangulation** (two closed loops, any vertex counts, every triangle checked for
  orientation in the surface's metric uv);
* the **section profile** (entry roll, drafted wall, optional floor fillet) is exact circular arcs
  and lines in each rim vertex's (inward, normal) plane;
* the **floor** is meshed in uv: grid cells strictly inside the floor footprint (rim moved inward
  by the wall offset) are kept as quads and zipped to the footprint loop, or, for narrow slots,
  the footprint loop is zipped across itself. The footprint is checked for self-intersection
  before anything is built, so a floor cannot fold (the 2B.2.2 floor was remapped grid faces
  relaxed by Jacobi smoothing, which folded at fine densities);
* grid spacing changes are **graded** (spacing grows by at most ``grade`` per sample away from
  the dense region).

All positions lie on the exact surface (or its offset, for the floor); normals are never edited.
"""

from __future__ import annotations

import math

import numpy as np

from .mesh import PolyMesh, edge_key
from .registry import OpError


# ------------------------------------------------------------------------------- surface access
def frame(s, uv: np.ndarray):
    """Point, first derivatives and unit normal (Su x Sv) at uv; works for B-spline and composite
    surfaces (anything with ``derivs`` or the B-spline attributes)."""
    uv = np.atleast_2d(np.asarray(uv, float))
    if hasattr(s, "derivs"):
        P, Su, Sv = s.derivs(uv)
    else:
        from .nurbs import basis
        Bu = basis(s.U, s.pu, uv[:, 0], 1)
        Bv = basis(s.V, s.pv, uv[:, 1], 1)
        P = np.einsum("ni,ijk,nj->nk", Bu[0], s.P, Bv[0])
        Su = np.einsum("ni,ijk,nj->nk", Bu[1], s.P, Bv[0])
        Sv = np.einsum("ni,ijk,nj->nk", Bu[0], s.P, Bv[1])
    n = np.cross(Su, Sv)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
    return P, Su, Sv, n


def project_points(s, X, n_seed: int = 64, iterations: int = 20):
    """Closest points on a (B-spline or composite) surface: dense-grid seed, then Gauss-Newton on
    |S(u,v) - X|^2 clamped to [0,1]^2. Returns (uv (n,2), distance (n,) in metres)."""
    X = np.atleast_2d(np.asarray(X, float))
    g = np.linspace(0, 1, n_seed)
    G = s.grid(g, g).reshape(-1, 3)
    UVg = np.stack(np.meshgrid(g, g, indexing="ij"), -1).reshape(-1, 2)
    uv = np.empty((len(X), 2))
    for a in range(0, len(X), 256):
        d = np.linalg.norm(G[None] - X[a:a + 256, None], axis=2)
        uv[a:a + 256] = UVg[np.argmin(d, axis=1)]
    for _ in range(iterations):
        P, Su, Sv, _n = frame(s, uv)
        r = X - P
        J = np.stack([Su, Sv], 2)  # (n,3,2)
        JtJ = np.einsum("nki,nkj->nij", J, J) + 1e-12 * np.eye(2)
        step = np.linalg.solve(JtJ, np.einsum("nki,nk->ni", J, r)[..., None])[..., 0]
        uv = np.clip(uv + step, 0.0, 1.0)
        if np.abs(step).max() < 1e-12:
            break
    P = frame(s, uv)[0]
    return uv, np.linalg.norm(X - P, axis=1)


def local_metric(s, lo, hi) -> np.ndarray:
    """Metres per unit u and per unit v, averaged over the box [lo, hi] (widened a little)."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    w = (hi - lo) * 0.25
    gu = np.linspace(max(lo[0] - w[0], 0), min(hi[0] + w[0], 1), 7)
    gv = np.linspace(max(lo[1] - w[1], 0), min(hi[1] + w[1], 1), 7)
    UV = np.array([[a, b] for a in gu for b in gv])
    _, Su, Sv, _ = frame(s, UV)
    return np.array([np.linalg.norm(Su, axis=1).mean(), np.linalg.norm(Sv, axis=1).mean()])


def tangent_to_uv(Su, Sv, t3):
    """uv direction whose image under the surface Jacobian is the tangent vector t3."""
    a11, a12, a22 = (Su * Su).sum(1), (Su * Sv).sum(1), (Sv * Sv).sum(1)
    b1, b2 = (Su * t3).sum(1), (Sv * t3).sum(1)
    det = a11 * a22 - a12 * a12
    return np.stack([(a22 * b1 - a12 * b2) / det, (a11 * b2 - a12 * b1) / det], 1)


# ------------------------------------------------------------------------------- spacing
def graded_params(s, direction: str, base, lo: float, hi: float, h_fine: float, grade: float = 0.3, margin: float = 0.25,
                  n_eval: int = 2000) -> np.ndarray:
    """Parameters with spacing <= h_fine (m) inside [lo, hi] (+ margin) and growing by at most
    ``grade`` per sample outside it until the base spacing is reached (no abrupt density step).
    ``base`` is the curvature-adaptive sampling; the result is never coarser than it."""
    base = np.asarray(base, float)
    w = (hi - lo) * margin
    a, b = max(0.0, lo - w), min(1.0, hi + w)
    x = np.linspace(0, 1, n_eval)
    other = np.linspace(0.05, 0.95, 7)
    P = s.grid(x, other) if direction == "u" else s.grid(other, x).transpose(1, 0, 2)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=2).max(1)
    speed = np.concatenate([seg[:1], 0.5 * (seg[1:] + seg[:-1]), seg[-1:]]) / (x[1] - x[0])  # m per unit parameter
    k = np.clip(np.searchsorted(base, x, side="right") - 1, 0, len(base) - 2)
    h_base = (base[k + 1] - base[k]) * speed  # metres
    dist = np.maximum(np.maximum(a - x, x - b), 0.0) * speed  # metres outside the dense box
    h = np.minimum(h_base, h_fine + grade * dist)
    m = np.concatenate([[0], np.cumsum(0.5 * (1 / h[1:] + 1 / h[:-1]) * np.diff(x) * speed[1:])])
    n = max(int(math.ceil(m[-1])), 2)
    return np.interp(np.linspace(0, m[-1], n + 1), m, x)


# ------------------------------------------------------------------------------- loop sampling
def _signed_area(P2):
    x, y = P2[:, 0], P2[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _turn(P2):
    a = P2 - np.roll(P2, 1, 0)
    b = np.roll(P2, -1, 0) - P2
    cr = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    dt = (a * b).sum(1)
    return np.degrees(np.arctan2(cr, dt))  # signed exterior turning angle (+ = left / convex for CCW)


def _resample(chain, n):
    seg = np.linalg.norm(np.diff(chain, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    t = np.linspace(0, s[-1], n + 1)
    return np.stack([np.interp(t, s, chain[:, k]) for k in range(2)], 1)


def _smooth_chain(dm, h, closed):
    """Smoothed unit tangents and signed curvature (1/m, + = left turn) along a dense metric chain.
    Positions are not moved; the tangent field is averaged over +-h/2 of arc length so the kinks of
    a polyline outline spread over their arc instead of concentrating at single vertices."""
    n = len(dm)
    if closed:
        d = np.roll(dm, -1, 0) - dm
    else:
        d = np.vstack([np.diff(dm, axis=0), (dm[-1] - dm[-2])[None]])
    ds = np.maximum(np.linalg.norm(d, axis=1), 1e-15)
    step = float(np.median(ds))
    k = max(3, int(round(0.5 * h / step)))
    T = d / ds[:, None]
    if closed:
        idx = (np.arange(n)[:, None] + np.arange(-k, k + 1)[None]) % n
        Ts = T[idx].sum(1)
    else:
        c = np.vstack([np.zeros((1, 2)), np.cumsum(T, 0)])
        lo = np.clip(np.arange(n) - k, 0, n)
        hi = np.clip(np.arange(n) + k + 1, 0, n)
        Ts = c[hi] - c[lo]
    Ts /= np.maximum(np.linalg.norm(Ts, axis=1, keepdims=True), 1e-15)
    ang = np.unwrap(np.arctan2(Ts[:, 1], Ts[:, 0]))
    if closed:
        dang = (np.diff(np.concatenate([ang, [ang[0]]])) + np.pi) % (2 * np.pi) - np.pi
    else:
        dang = np.concatenate([np.diff(ang), [0.0]])
    kap = dang / ds
    return Ts, kap, ds


def _smooth_chain3(dm3, nrm, h, closed):
    """3D version of _smooth_chain: smoothed unit tangents (3D) and signed curvature about the
    surface normal (1/m), arc length measured on the surface."""
    n = len(dm3)
    d = (np.roll(dm3, -1, 0) - dm3) if closed else np.vstack([np.diff(dm3, axis=0), (dm3[-1] - dm3[-2])[None]])
    ds = np.maximum(np.linalg.norm(d, axis=1), 1e-15)
    step = float(np.median(ds))
    k = max(3, int(round(0.5 * h / step)))
    T = d / ds[:, None]
    if closed:
        idx = (np.arange(n)[:, None] + np.arange(-k, k + 1)[None]) % n
        Ts = T[idx].sum(1)
    else:
        c = np.vstack([np.zeros((1, 3)), np.cumsum(T, 0)])
        lo = np.clip(np.arange(n) - k, 0, n)
        hi = np.clip(np.arange(n) + k + 1, 0, n)
        Ts = c[hi] - c[lo]
    Ts /= np.maximum(np.linalg.norm(Ts, axis=1, keepdims=True), 1e-15)
    Tn = np.roll(Ts, -1, 0) if closed else np.vstack([Ts[1:], Ts[-1:]])
    dang = np.arctan2((np.cross(Ts, Tn) * nrm).sum(1), (Ts * Tn).sum(1))
    return Ts, dang / ds, ds


def sample_loop(outline_uv, S, h: float, max_turn_deg: float = 7.5, corner_deg: float = 25.0, keep_corners: bool = False, surface=None):
    """Evenly spaced (metric) samples of a closed uv outline, refined by turning angle. Points lie
    on the given outline; tangents and curvature come from a smoothed tangent field.

    Returns a dict: uv (N,2) counter-clockwise in metric uv, tangent (N,2) unit metric tangents,
    kappa (N,) signed curvature 1/m (+ = convex for CCW), corner (N,) flags, corner_turn (N,) deg."""
    poly = np.asarray(outline_uv, float)
    if np.linalg.norm(poly[0] - poly[-1]) < 1e-12:
        poly = poly[:-1]
    if _signed_area(poly * S) < 0:
        poly = poly[::-1]
    if surface is not None:  # turning on the surface (true metric)
        Q3, _, _, nq = frame(surface, poly)
        qa, qb = Q3 - np.roll(Q3, 1, 0), np.roll(Q3, -1, 0) - Q3
        tv = np.degrees(np.arctan2((np.cross(qa, qb) * nq).sum(1), (qa * qb).sum(1)))
    else:
        tv = _turn(poly * S)
    corners = np.where(np.abs(tv) > corner_deg)[0] if keep_corners else np.array([], int)
    if len(corners) == 0:
        chains = [np.vstack([poly, poly[:1]])]
        closed = True
    else:
        chains = []
        for k in range(len(corners)):
            i0, i1 = corners[k], corners[(k + 1) % len(corners)]
            idx = list(range(i0, i1 + 1)) if i1 > i0 else list(range(i0, len(poly))) + list(range(0, i1 + 1))
            chains.append(poly[idx])
        closed = False
    out_uv, out_t, out_k, flags, angs = [], [], [], [], []
    for ci, ch in enumerate(chains):
        L = float(np.linalg.norm(np.diff(ch * S, axis=0), axis=1).sum())
        nd = int(np.clip(L / (h / 40.0), 400, 20000))
        dense = _resample(ch, nd)
        if closed:
            dense = dense[:-1]
        if surface is not None:
            P3, _, _, n3d = frame(surface, dense)
            Ts, kap, ds = _smooth_chain3(P3, n3d, h, closed)
        else:
            dm = dense * S
            Ts, kap, ds = _smooth_chain(dm, h, closed)
        # target spacing: h on straight parts, <= max_turn of arc on curved parts, graded so
        # neighbouring spacings differ by at most `grade` (no abrupt jumps into the corners)
        hs = np.minimum(h, math.radians(max_turn_deg) / np.maximum(np.abs(kap), 1e-9))
        s_ = np.concatenate([[0], np.cumsum(ds)])[:-1]
        g = 0.25
        for _ in range(2):
            for i in range(1, len(hs)):
                hs[i] = min(hs[i], hs[i - 1] + g * ds[i - 1])
            for i in range(len(hs) - 2, -1, -1):
                hs[i] = min(hs[i], hs[i + 1] + g * ds[i])
            if closed:
                hs[0] = min(hs[0], hs[-1] + g * ds[-1])
                hs[-1] = min(hs[-1], hs[0] + g * ds[-1])
        dens = ds / hs
        m = np.concatenate([[0], np.cumsum(dens)])
        n = max(int(math.ceil(m[-1])), 8 if closed else 1)
        nn = len(dense)
        pos = np.arange(nn + (1 if closed else 0), dtype=float)
        fr = np.interp(np.linspace(0, m[-1], n + 1), m[:len(pos)] if not closed else m, pos)[:-1]
        ext = np.vstack([dense, dense[:1]]) if closed else dense
        Text = np.vstack([Ts, Ts[:1]]) if closed else Ts  # 2D metric tangents, or 3D tangents with a surface
        kext = np.concatenate([kap, kap[:1]]) if closed else kap
        pts = np.stack([np.interp(fr, np.arange(len(ext)), ext[:, k]) for k in range(2)], 1)
        tt = np.stack([np.interp(fr, np.arange(len(ext)), Text[:, k]) for k in range(Text.shape[1])], 1)
        tt /= np.maximum(np.linalg.norm(tt, axis=1, keepdims=True), 1e-15)
        kk = np.interp(fr, np.arange(len(ext)), kext)
        out_uv.append(pts)
        out_t.append(tt)
        out_k.append(kk)
        f = np.zeros(len(pts), bool)
        a = np.zeros(len(pts))
        if not closed:
            f[0] = True
            a[0] = tv[corners[ci]]
        flags.append(f)
        angs.append(a)
    tang = np.vstack(out_t)
    return {"uv": np.vstack(out_uv), "tangent": tang if surface is None else None, "tangent3": tang if surface is not None else None,
            "kappa": np.concatenate(out_k), "corner": np.concatenate(flags), "corner_turn": np.concatenate(angs)}


def loop_radius(loop_uv, S, k: int = 2):
    """Signed radius of curvature at each vertex of an evenly sampled closed loop (metric uv;
    + = convex for a CCW loop, inf where straight)."""
    P = loop_uv * S
    A, B, C = np.roll(P, k, 0), P, np.roll(P, -k, 0)
    a_, b_, c_ = np.linalg.norm(B - C, axis=1), np.linalg.norm(A - C, axis=1), np.linalg.norm(A - B, axis=1)
    cr = (B - A)[:, 0] * (C - A)[:, 1] - (B - A)[:, 1] * (C - A)[:, 0]
    R = np.where(np.abs(cr) > 1e-16, a_ * b_ * c_ / np.maximum(2 * np.abs(cr), 1e-30), np.inf)
    return np.where(cr > 0, R, -R)


def taper_limit(offset, rho, ds=None, slope: float = 0.35, frac: float = 0.7):
    """Offset limited to ``frac`` of the local radius on the side being offset into (offsetting a
    convex curve inward by more than its radius folds it), then slope-limited along the closed
    loop: |d offset / d s| <= ``slope`` (forward/backward passes that only lower values, so the
    radius bound still holds). The slope limit keeps the offset curve free of concave dips where
    the limit switches on. ``ds`` = loop edge lengths (m); uniform spacing if omitted."""
    offset = np.broadcast_to(np.asarray(offset, float), rho.shape).copy()
    lim = np.minimum(offset, frac * rho)
    if np.all(lim >= offset - 1e-15):
        return offset
    N = len(lim)
    if ds is None:
        ds = np.full(N, float(np.median(offset)) * 0.5)
    for _ in range(3):
        for i in range(1, 2 * N):
            k, km = i % N, (i - 1) % N
            lim[k] = min(lim[k], lim[km] + slope * ds[km])
        for i in range(2 * N - 2, -1, -1):
            k, kp = i % N, (i + 1) % N
            lim[k] = min(lim[k], lim[kp] + slope * ds[k])
    return np.minimum(lim, offset)


# ------------------------------------------------------------------------------- polygon checks
def _seg_cross(P, closed=True):
    """Number of proper crossings between non-adjacent segments of a polyline (O(n^2) vectorised)."""
    Q = np.vstack([P, P[:1]]) if closed else P
    A, B = Q[:-1], Q[1:]
    n = len(A)
    hits = 0
    for i in range(n):
        j = np.arange(i + 2, n)
        if closed and i == 0:
            j = j[j != n - 1]
        if len(j) == 0:
            continue
        a, b, c, d = A[i], B[i], A[j], B[j]

        def orient(p, q, r):
            return (q[..., 0] - p[..., 0]) * (r[..., 1] - p[..., 1]) - (q[..., 1] - p[..., 1]) * (r[..., 0] - p[..., 0])
        o1, o2 = orient(a, b, c), orient(a, b, d)
        o3, o4 = orient(c, d, a[None]), orient(c, d, b[None])
        hits += int(np.sum((o1 * o2 < 0) & (o3 * o4 < 0)))
    return hits


def _inside(poly2, pts):
    x, y = pts[:, 0], pts[:, 1]
    ins = np.zeros(len(pts), bool)
    n = len(poly2)
    for i in range(n):
        x0, y0 = poly2[i]
        x1, y1 = poly2[(i + 1) % n]
        c = ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / np.where(y1 != y0, y1 - y0, 1e-30) + x0)
        ins ^= c
    return ins


def _decimate_loop(X, cur, corner, min_edge):
    """Arc-length-aware subset of a closed loop: walk the loop (positions X[cur], in order) and keep a
    vertex once it is at least ``min_edge`` along the loop from the last kept one; corners are always
    kept and the closing edge is checked too. ``min_edge`` may be a per-rim-index array (graded rim
    sampling: the threshold follows the local rim spacing, so curvature-refined corners keep their
    resolution). Returns the kept indices (a subset of ``cur``, in order). Keeps at least 8 vertices
    (no decimation on tiny loops)."""
    cur = np.asarray(cur)
    M = len(cur)
    if M <= 8:
        return cur
    Q = X[cur]
    seg = np.linalg.norm(np.roll(Q, -1, 0) - Q, axis=1)
    me = np.broadcast_to(np.asarray(min_edge, float), (len(X),))[cur] if np.ndim(min_edge) else np.full(M, float(min_edge))
    if np.all(seg >= me):
        return cur
    cz = corner[cur]
    start = int(np.nonzero(cz)[0][0]) if cz.any() else int(np.argmax(seg + np.roll(seg, 1)))
    keep = [start]
    acc = 0.0
    for jj in range(1, M):
        j = (start + jj) % M
        acc += seg[(j - 1) % M]
        if cz[j] or acc >= me[j]:
            keep.append(j)
            acc = 0.0
    # closing edge: drop trailing non-corner vertices too close to the start
    while len(keep) > 8:
        last = keep[-1]
        close = float(np.sum(seg[[(last + t) % M for t in range((start - last) % M)]]))
        if close >= me[last] or cz[last]:
            break
        keep.pop()
    if len(keep) < 8:
        return cur
    keep.sort()
    return cur[np.array(keep)]


def _dist_to_loop(pts, loop):
    """Distance from points to a closed polyline (same coordinates)."""
    A = loop
    B = np.roll(loop, -1, 0)
    best = np.full(len(pts), np.inf)
    e = B - A
    L2 = np.maximum((e * e).sum(1), 1e-30)
    step = max(1, 2_000_000 // max(len(loop), 1))  # bound the (points x segments x dim) temporaries to ~50 MB
    for s0 in range(0, len(pts), step):
        q = pts[s0:s0 + step]
        t = np.clip(((q[:, None] - A[None]) * e[None]).sum(2) / L2[None], 0, 1)
        d = np.linalg.norm(q[:, None] - (A[None] + t[..., None] * e[None]), axis=2)
        best[s0:s0 + step] = d.min(1)
    return best


# ------------------------------------------------------------------------------- zipper
def _bad(p, q, r, a):
    """Triangle badness: longest edge squared over (area x 4/sqrt 3); 1 for equilateral, large for slivers."""
    L = max(float((p - q) @ (p - q)), float((q - r) @ (q - r)), float((r - p) @ (r - p)))
    return min(L / (a * 2.3094010767585), 1e6)


def _dp_strip(A, B, closedA, closedB, sign):
    """Optimal triangulation of the strip between chains A (n+1 pts) and B (m+1 pts) that run the
    same way (A[0]~B[0], A[-1]~B[-1]): dynamic programming over (i, j), cost = sum of triangle
    badness (aspect), triangles with the wrong orientation sign are forbidden. Returns the moves
    ('A' or 'B') or None if no valid triangulation exists."""
    n, m = len(A) - 1, len(B) - 1
    INF = np.inf
    C = np.full((n + 1, m + 1), INF)
    mv = np.zeros((n + 1, m + 1), np.int8)
    C[0, 0] = 0.0

    def area(p, q, r):
        return 0.5 * ((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))
    for i in range(n + 1):
        for j in range(m + 1):
            if i == 0 and j == 0:
                continue
            best, how = INF, 0
            if i > 0 and C[i - 1, j] < INF:
                a = area(A[i - 1], A[i], B[j]) * sign
                if a > 1e-14:
                    c = C[i - 1, j] + _bad(A[i - 1], A[i], B[j], a)
                    if c < best:
                        best, how = c, 1
            if j > 0 and C[i, j - 1] < INF:
                a = area(A[i], B[j], B[j - 1]) * sign
                if a > 1e-14:
                    c = C[i, j - 1] + _bad(A[i], B[j], B[j - 1], a)
                    if c < best:
                        best, how = c, 2
            C[i, j], mv[i, j] = best, how
    if not np.isfinite(C[n, m]):
        return None
    moves = []
    i, j = n, m
    while i or j:
        if mv[i, j] == 1:
            moves.append("A")
            i -= 1
        else:
            moves.append("B")
            j -= 1
    return moves[::-1]


def zipper(inner, outer, start_outer=None):
    """Triangulate the ring between two closed CCW loops (inner inside outer) in 2D: optimal
    strip triangulation (dynamic programming minimising triangle badness, no inverted triangle allowed), trying a few start
    correspondences. Returns triangles as ((loop, idx) x 3) with loop 'I' or 'O'. Raises
    OpError(E_GEOMETRY) if no orientation-valid triangulation exists."""
    N, M = len(inner), len(outer)
    d0 = np.linalg.norm(outer - inner[0], axis=1)
    starts = [int(np.argmin(d0))] if start_outer is None else [start_outer]
    for k in np.argsort(d0)[1:6]:
        if int(k) not in starts:
            starts.append(int(k))
    for i_shift in (0, N // 4, N // 2, 3 * N // 4):
        for j0 in starts:
            I = np.roll(inner, -i_shift, 0)
            if i_shift:
                j0 = int(np.argmin(np.linalg.norm(outer - I[0], axis=1)))
            A = np.vstack([I, I[:1]])
            O = np.roll(outer, -j0, 0)
            B = np.vstack([O, O[:1]])
            moves = _dp_strip(A, B, True, True, -1.0)
            if moves is None:
                continue
            tris = []
            i = j = 0
            for mvv in moves:
                if mvv == "A":
                    tris.append((("I", (i + i_shift) % N), ("I", (i + 1 + i_shift) % N), ("O", (j + j0) % M)))
                    i += 1
                else:
                    tris.append((("I", (i + i_shift) % N), ("O", (j + 1 + j0) % M), ("O", (j + j0) % M)))
                    j += 1
            return tris
    raise OpError("E_GEOMETRY", "trim band could not be triangulated without inverted triangles",
                  "raise the trim density (trim_max_edge) or smooth the outline")



def _zipper_worst_ratio(tris, inner, outer) -> float:
    """Worst area / longest-edge^2 over zipper triangles (3D points): needle check."""
    worst = 1.0
    for tri in tris:
        P = np.array([inner[k] if lab == "I" else outer[k] for lab, k in tri])
        a = 0.5 * np.linalg.norm(np.cross(P[1] - P[0], P[2] - P[0]))
        L = max(np.linalg.norm(P[0] - P[1]), np.linalg.norm(P[1] - P[2]), np.linalg.norm(P[2] - P[0]))
        worst = min(worst, a / max(L * L, 1e-30))
    return worst

def zipper_open(A, B):
    """Triangulate between two open chains running the same way (A[0]~B[0], A[-1]~B[-1]);
    every triangle must have the same orientation sign."""
    N, M = len(A) - 1, len(B) - 1
    i = j = 0
    tris = []

    def area(p, q, r):
        return 0.5 * ((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))
    sign = None
    while i < N or j < M:
        opts = []
        if i < N:
            opts.append(("A", area(A[i], A[i + 1], B[j]), np.linalg.norm(A[i + 1] - B[j])))
        if j < M:
            opts.append(("B", area(A[i], B[j + 1], B[j]), np.linalg.norm(A[i] - B[j + 1])))
        if sign is None:
            sign = np.sign(sum(o[1] for o in opts)) or 1.0
        ok = [o for o in opts if o[1] * sign > 1e-14]
        if not ok:
            raise OpError("E_GEOMETRY", "narrow floor could not be triangulated without inverted triangles",
                          "raise the trim density or widen the opening")
        best = min(ok, key=lambda o: o[2])
        if best[0] == "A":
            tris.append((("A", i), ("A", i + 1), ("B", j)))
            i += 1
        else:
            tris.append((("A", i), ("B", j + 1), ("B", j)))
            j += 1
    return tris


# ------------------------------------------------------------------------------- grid regions
def grid_faces(nu: int, nv: int):
    return [(j * nu + i, j * nu + i + 1, (j + 1) * nu + i + 1, (j + 1) * nu + i) for j in range(nv - 1) for i in range(nu - 1)]


def clean_region(faces, sel, max_iter: int = 30):
    """Remove pinches from a selected face region (selected faces around a vertex must form one
    edge-connected fan) by *deselecting*, then keep the largest edge-connected component."""
    sel = sel.copy()
    vf = {}
    for fi, f in enumerate(faces):
        for v in f:
            vf.setdefault(v, []).append(fi)
    fe = [set(edge_key(f[k], f[(k + 1) % 4]) for k in range(4)) for f in faces]
    for _ in range(max_iter):
        changed = False
        for v, fs in vf.items():
            s_ = [f for f in fs if sel[f]]
            if len(s_) >= 2 and len(s_) < len(fs):
                comp = [s_[0]]
                rest = set(s_[1:])
                grow = True
                while grow:
                    grow = False
                    for f in list(rest):
                        if any(fe[f] & fe[g] for g in comp):
                            comp.append(f)
                            rest.discard(f)
                            grow = True
                if rest:
                    for f in rest:
                        sel[f] = False
                    changed = True
        if not changed:
            break
    # largest component
    idx = np.where(sel)[0]
    if len(idx) == 0:
        return sel
    edge_f = {}
    for f in idx:
        for e in fe[f]:
            edge_f.setdefault(e, []).append(f)
    seen, best = set(), []
    for f in idx:
        if f in seen:
            continue
        comp, stack = [], [f]
        seen.add(f)
        while stack:
            g = stack.pop()
            comp.append(g)
            for e in fe[g]:
                for h in edge_f[e]:
                    if h not in seen:
                        seen.add(h)
                        stack.append(h)
        if len(comp) > len(best):
            best = comp
    out = np.zeros_like(sel)
    out[best] = True
    return out


def boundary_loops(faces):
    cnt = {}
    for f in faces:
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            cnt[(a, b)] = cnt.get((a, b), 0) + 1
    bd = [(a, b) for (a, b) in cnt if (b, a) not in cnt]
    nxt = {}
    for a, b in bd:
        nxt.setdefault(a, []).append(b)
    loops, used = [], set()
    for a, b in bd:
        if (a, b) in used:
            continue
        loop = [a]
        cur = (a, b)
        while cur not in used:
            used.add(cur)
            loop.append(cur[1])
            c = cur[1]
            cands = [x for x in nxt.get(c, []) if (c, x) not in used]
            if not cands:
                break
            cur = (c, cands[0])
        loops.append(loop[:-1] if loop[-1] == loop[0] else loop)
    return loops


# ------------------------------------------------------------------------------- section profile
def section_profile(depth, draft_deg, r_entry, entry_rows, r_floor=0.0, floor_rows=0, wall_rows=2):
    """(offset, depth) samples of the recess section in a rim vertex's (inward, normal) plane:
    entry roll (circular arc tangent to the surface), straight drafted wall, optional floor fillet
    (circular arc tangent to the wall and the floor). Excludes the rim point itself; the last
    sample is the floor ring. Raises E_GEOMETRY if the radii do not fit the depth."""
    d = math.radians(draft_deg)
    aw = math.pi / 2 - d  # tangent angle of the wall from the surface tangent
    c = 1 - math.cos(aw)
    need = (r_entry + r_floor) * c
    if depth < need - 1e-12:
        raise OpError("E_GEOMETRY", f"depth {depth * 1000:.2f} mm is too shallow for the entry radius {r_entry * 1000:.2f} mm "
                      f"and floor radius {r_floor * 1000:.2f} mm at {draft_deg} deg draft (needs >= {need * 1000:.2f} mm)",
                      "reduce entry_radius / floor_radius or deepen the recess")
    pts = []
    for a in np.linspace(0, aw, entry_rows + 1)[1:]:
        pts.append((r_entry * math.sin(a), r_entry * (1 - math.cos(a))))
    E = np.array([r_entry * math.sin(aw), r_entry * c])
    Qd = depth - r_floor * c
    L = (Qd - E[1]) / max(math.cos(d), 1e-12)
    Q = E + L * np.array([math.sin(d), math.cos(d)])
    for k in range(1, wall_rows + 1):
        if r_floor > 0 and k == wall_rows:
            pts.append(tuple(Q))
        elif r_floor == 0 and k == wall_rows:
            pts.append(tuple(Q))
        else:
            pts.append(tuple(E + (Q - E) * k / wall_rows))
    if r_floor > 0:
        for ph in np.linspace(aw, 0, floor_rows + 1)[1:]:
            pts.append((Q[0] + r_floor * (math.sin(aw) - math.sin(ph)), Q[1] + r_floor * (math.cos(ph) - math.cos(aw))))
    return np.array(pts)


# ------------------------------------------------------------------------------- the recess
OPENING_KEYS = {"outline_uv", "depth", "draft_deg", "entry_radius", "entry_rows", "floor_radius", "floor_rows", "wall_rows", "corner_mode",
                "corner_deg", "max_turn_deg", "depth_end", "depth_axis", "through", "name", "draw_direction"}


def _mitre_monotone(X, ref, is_corner, frac=0.5):
    """Inner offset rows of a mitred outline: samples closer to a corner than about the offset
    land beyond the mitre point and fold the row. For each corner and side, points are kept where
    their progress along the edge is >= frac x the rim's; the overshooting ones in between are
    redistributed along the segment from the mitre point to the first valid point (same count,
    monotone, no zero-length edges)."""
    X = np.array(X, float)
    N = len(X)
    cs = np.where(is_corner)[0]
    if len(cs) == 0:
        return X
    cset = set(int(c) for c in cs)
    for c in cs:
        for sg in (1, -1):
            e = ref[(c + sg) % N] - ref[c]
            e = e / max(np.linalg.norm(e), 1e-30)
            run = []
            jstar = None
            for st in range(1, N // 2):
                j = (c + sg * st) % N
                if j in cset:
                    break
                dj = float((ref[j] - ref[c]) @ e)
                qj = float((X[j] - X[c]) @ e)
                if dj > 0 and qj >= frac * dj:
                    jstar = j
                    break
                run.append((j, dj))
            if jstar is None or not run:
                continue
            dstar = float((ref[jstar] - ref[c]) @ e)
            for j, dj in run:
                X[j] = X[c] + (X[jstar] - X[c]) * max(dj, 1e-9) / max(dstar, 1e-9)
    return X


def _prep_opening(s, o, u, v, UV0, h_trim, n_vis_sign, V0=None):
    """Everything about one opening that does not depend on the others: rim sampling on the exact
    outline, section profiles, feasibility checks, floor footprint, outer band rings and the grid
    vertices its trim band removes."""
    depth = float(o["depth"])
    draft_deg = float(o.get("draft_deg", 8.0))
    entry_radius = float(o.get("entry_radius", 0.006))
    entry_rows = int(o.get("entry_rows", 3))
    floor_radius = float(o.get("floor_radius", 0.0))
    floor_rows = int(o.get("floor_rows", 0))
    wall_rows = int(o.get("wall_rows", 2))
    corner_mode = o.get("corner_mode", "round")
    corner_deg = float(o.get("corner_deg", 25.0))
    max_turn_deg = float(o.get("max_turn_deg", 7.5))
    depth_end = o.get("depth_end")
    depth_axis = o.get("depth_axis", "u")
    through = bool(o.get("through", False))
    draw = o.get("draw_direction")  # optional die-draw direction (outward, unit): walls/floor sink along it, not along local normals
    outline = np.asarray(o["outline_uv"], float)
    if np.linalg.norm(outline[0] - outline[-1]) < 1e-12:
        outline = outline[:-1]
    lo, hi = outline.min(0), outline.max(0)
    if lo.min() <= 0 or hi.max() >= 1:
        raise OpError("E_TOPOLOGY", "outline touches the surface border", "keep the outline inside (0,1)^2")
    S = local_metric(s, lo, hi)
    # local cell size near the outline (m)
    inb = (u >= lo[0]) & (u <= hi[0])
    jnb = (v >= lo[1]) & (v <= hi[1])
    du = np.diff(u)[inb[:-1] | inb[1:]] if (inb[:-1] | inb[1:]).any() else np.diff(u)
    dv = np.diff(v)[jnb[:-1] | jnb[1:]] if (jnb[:-1] | jnb[1:]).any() else np.diff(v)
    h_grid = float(max(np.median(du) * S[0], np.median(dv) * S[1]))
    h = float(h_trim) if h_trim else h_grid
    h = min(h, h_grid)
    # ---- rim
    keep = corner_mode == "mitre"
    smp = sample_loop(outline, S, h, max_turn_deg, corner_deg, keep, surface=s)
    rim_uv, is_corner, corner_turn = smp["uv"], smp["corner"], smp["corner_turn"]
    N = len(rim_uv)
    if keep and np.any(is_corner & (np.abs(corner_turn) > 160)):
        raise OpError("E_GEOMETRY", "a mitred corner is sharper than 20 deg (interior angle)", "round that corner or widen the angle")
    P, Su, Sv, n_uv = frame(s, rim_uv)
    T3 = smp["tangent3"] - (smp["tangent3"] * n_uv).sum(1, keepdims=True) * n_uv  # sampled on the surface: 3D tangent, kept in the tangent plane
    t3 = np.cross(n_uv, T3)  # left of travel = inward for a CCW loop
    t3 /= np.maximum(np.linalg.norm(t3, axis=1, keepdims=True), 1e-30)
    scale = np.ones(N)
    if keep and is_corner.any():
        for i in np.where(is_corner)[0]:
            a3 = Su[i] * (rim_uv[i] - rim_uv[i - 1])[0] + Sv[i] * (rim_uv[i] - rim_uv[i - 1])[1]
            b3 = Su[i] * (rim_uv[(i + 1) % N] - rim_uv[i])[0] + Sv[i] * (rim_uv[(i + 1) % N] - rim_uv[i])[1]
            ti = np.cross(n_uv[i], a3)
            to = np.cross(n_uv[i], b3)
            ti /= np.linalg.norm(ti)
            to /= np.linalg.norm(to)
            bis = ti + to
            bis /= np.linalg.norm(bis)
            t3[i] = bis
            scale[i] = 1.0 / max(float(bis @ ti), 0.2)
    n_vis = n_uv * n_vis_sign
    # rim curvature on the 3D samples (true metric; scaled uv is distorted on sheared grids):
    # signed turning about the surface normal per unit arc, lightly smoothed
    a3c, b3c = P - np.roll(P, 1, 0), np.roll(P, -1, 0) - P
    ang3 = np.arctan2((np.cross(a3c, b3c) * n_uv).sum(1), (a3c * b3c).sum(1))
    L3 = 0.5 * (np.linalg.norm(a3c, axis=1) + np.linalg.norm(b3c, axis=1))
    kap = ang3 / np.maximum(L3, 1e-12)
    kap = (np.roll(kap, 1) + 2 * kap + np.roll(kap, -1)) / 4
    R = np.where(np.abs(kap) > 1e-9, 1.0 / np.where(np.abs(kap) > 1e-9, kap, 1.0), np.inf)
    if keep:
        near_c = np.zeros(N, bool)
        for i in np.where(is_corner)[0]:
            for k_ in range(-2, 3):
                near_c[(i + k_) % N] = True
        R = np.where(near_c, np.inf, R)
    rho_in = np.where(R > 0, R, np.inf)
    rho_out = np.where(R < 0, -R, np.inf)
    ds_rim = np.linalg.norm(np.roll(P, -1, 0) - P, axis=1)

    def depth_at(uvs):
        if depth_end is None:
            return np.full(len(uvs), depth)
        ax = 0 if depth_axis == "u" else 1
        w = np.clip((uvs[:, ax] - lo[ax]) / max(hi[ax] - lo[ax], 1e-12), 0, 1)
        return depth + (float(depth_end) - depth) * w

    D_rim = depth_at(rim_uv)
    r = min(entry_radius, float(D_rim.min()) * 0.45)
    prof = np.stack([section_profile(dd, draft_deg, r, entry_rows, floor_radius, floor_rows if floor_radius > 0 else 0, wall_rows) for dd in D_rim])
    o_floor = prof[:, -1, 0]
    # raw outline checks (the smoothed tangent field must not hide a sharp or tight corner)
    raw = outline if _signed_area(outline * S) > 0 else outline[::-1]
    rawm = raw * S
    # turning and circumradius on the 3D outline (true metric: the uv grid may be sheared, which
    # distorts angles measured in scaled uv)
    R3, _, _, n3 = frame(s, raw)
    a3_, b3_ = R3 - np.roll(R3, 1, 0), np.roll(R3, -1, 0) - R3
    tv_raw = np.degrees(np.arctan2((np.cross(a3_, b3_) * n3).sum(1), (a3_ * b3_).sum(1)))
    rawm = R3
    if not keep and np.any(tv_raw > corner_deg) and not through:
        k_ = int(np.argmax(tv_raw))
        raise OpError("E_GEOMETRY", f"outline has a sharp convex corner ({tv_raw[k_]:.0f} deg turn at uv {np.round(raw[k_], 4).tolist()}): "
                      "the walls would fold at the corners", "round the outline corners (curve.rounded_outline) or use corner_mode 'mitre'")
    A_, B_, C_ = np.roll(rawm, 1, 0), rawm, np.roll(rawm, -1, 0)
    a_, b_, c_ = np.linalg.norm(B_ - C_, axis=1), np.linalg.norm(A_ - C_, axis=1), np.linalg.norm(A_ - B_, axis=1)
    cr_ = np.linalg.norm(np.cross(B_ - A_, C_ - A_), axis=1)
    R_raw = np.where((tv_raw > 0.5) & (np.abs(tv_raw) <= corner_deg), a_ * b_ * c_ / np.maximum(2 * cr_, 1e-30), np.inf)
    rho_check = min(float(rho_in.min()), float(R_raw.min()))
    if rho_check < 0.4 * float(o_floor.max()) and not through:
        raise OpError("E_GEOMETRY", f"outline corner radius {rho_check * 1000:.2f} mm is too small for the wall offset "
                      f"{float(o_floor.max()) * 1000:.2f} mm (entry radius + draft over the depth): the walls would fold at the corners",
                      f"round the outline corners to >= {0.4 * float(o_floor.max()) * 1000:.1f} mm, use corner_mode 'mitre' for sharp "
                      "corners, or reduce draft / entry radius")
    # ---- floor footprint (uv) and feasibility
    t_uv = tangent_to_uv(Su, Sv, t3)
    D_draw = None
    if draw is not None:
        D_draw = np.asarray(draw, float)
        D_draw = D_draw / max(float(np.linalg.norm(D_draw)), 1e-30)
        cmin = float((n_vis @ D_draw).min())
        if cmin < 0.2:
            raise OpError("E_GEOMETRY", f"draw_direction is {np.degrees(np.arccos(max(cmin, -1.0))):.0f} deg from the surface normal at the rim: "
                          "the pocket would leave the skin sideways", "pick a draw direction within ~75 deg of every rim normal (e.g. the outline's mean normal)")
    lim_floor = taper_limit(o_floor, rho_in, ds_rim) * scale if not keep else np.where(is_corner, o_floor * scale, taper_limit(o_floor, rho_in, ds_rim))
    foot = rim_uv + t_uv * lim_floor[:, None]
    if keep and is_corner.any():
        foot = _mitre_monotone(foot * S, rim_uv * S, is_corner) / S
    if _seg_cross(foot * S) or _signed_area(foot * S) <= 0:
        raise OpError("E_GEOMETRY", "the floor outline (rim moved inward by the wall offset) self-intersects: the opening is too narrow "
                      "for this draft and entry radius", "widen the opening, reduce draft_deg / entry_radius, or make it a through opening")
    # ---- outer band rings (outside the rim)
    d_out = np.array([0.45 * h, 0.95 * h])
    rings_out = []
    for dd in d_out:
        lim = taper_limit(np.full(N, dd), rho_out, ds_rim)
        if keep:
            lim = np.where(is_corner, dd * scale, lim)
        rings_out.append(rim_uv - t_uv * lim[:, None])
    for ro in rings_out:
        if _seg_cross(ro * S):
            raise OpError("E_GEOMETRY", "the trim band self-intersects at a concave part of the outline", "round concave corners of the outline")
        if ro.min() <= 0 or ro.max() >= 1:
            raise OpError("E_TOPOLOGY", "the trim band reaches the surface border", "keep the outline further inside (0,1)^2")
    dense = _resample(np.vstack([outline, outline[:1]]), 4000)[:-1]
    # band removal by TRUE distance (3D) to the outline: scaled uv is distorted on sheared grids
    dist = _dist_to_loop(V0, s.points(dense)) if V0 is not None else _dist_to_loop(UV0 * S, dense * S)
    gone_v = _inside(outline, UV0) | (dist < d_out[-1] + 0.5 * h)
    return dict(name=o.get("name", ""), depth=depth, draft_deg=draft_deg, entry_rows=entry_rows, wall_rows=wall_rows, floor_radius=floor_radius,
                corner_mode=corner_mode, through=through, keep=keep, S=S, h=h, rim_uv=rim_uv, is_corner=is_corner, N=N, P=P, t3=t3, scale=scale,
                n_vis=n_vis, rho_in=rho_in, ds_rim=ds_rim, depth_at=depth_at, D_rim=D_rim, r=r, prof=prof, foot=foot, rings_out=rings_out,
                dense=dense, gone_v=gone_v, t_uv=t_uv, draw=D_draw, rim_uv_raw=rim_uv)


def conform_openings(s, openings, u, v, h_trim=None, tag="panel", n_vis_sign=None):
    """One trimmed surface with several recessed or through openings, each with its own conforming
    trim (rim on the exact outline, rim-aligned rings, zipper to the shared grid), walls and floor.
    Openings whose trim bands would touch are rejected (E_GEOMETRY), never merged."""
    u, v = np.asarray(u, float), np.asarray(v, float)
    nu, nv = len(u), len(v)
    G = s.grid(u, v)  # (nu, nv, 3)
    V0 = np.array([G[i, j] for j in range(nv) for i in range(nu)])
    UV0 = np.array([[uu, vv] for vv in v for uu in u])
    F0 = grid_faces(nu, nv)
    # visible side: recesses go against the panel's visible normal (grid winding)
    if n_vis_sign is None:
        f = F0[0]
        p = V0[list(f)]
        fn = np.cross(p[1] - p[0], p[3] - p[0])
        _, _, _, n0 = frame(s, UV0[[f[0]]])
        n_vis_sign = 1.0 if (fn @ n0[0]) >= 0 else -1.0
    preps = []
    for k, o in enumerate(openings):
        try:
            preps.append(_prep_opening(s, o, u, v, UV0, h_trim, n_vis_sign, V0))
        except OpError as e:
            if len(openings) == 1:
                raise
            raise OpError(e.code, f"opening {o.get('name') or k}: {e.message}", e.hint) from None
    # ---- grid cells removed by each opening's trim band (cleaned to one simple disc each)
    rem_sel, rem_verts, stairs = [], [], []
    for k, p in enumerate(preps):
        sel = clean_region(F0, np.array([p["gone_v"][list(f)].any() for f in F0]))
        loops = boundary_loops([f for f, x in zip(F0, sel) if x])
        if len(loops) != 1:
            raise OpError("E_TOPOLOGY", f"the trimmed region of opening {p['name'] or k} is not a single disc in the tessellation",
                          "keep the outline inside the surface; raise trim density")
        stair = loops[0]
        if _signed_area(UV0[stair] * p["S"]) < 0:
            stair = stair[::-1]
        if any((UV0[i] <= 0).any() or (UV0[i] >= 1).any() for i in stair):
            raise OpError("E_TOPOLOGY", "the trim reaches the surface border", "keep the outline further inside (0,1)^2")
        vs = set(i for f, x in zip(F0, sel) if x for i in f)
        for j, w in enumerate(rem_verts):
            if vs & w:
                raise OpError("E_GEOMETRY", f"openings {preps[j]['name'] or j} and {p['name'] or k} are too close: their trim bands touch",
                              "move the openings apart (about 2 x trim_max_edge clear between outlines), lower trim_max_edge, or merge them into one outline")
        rem_sel.append(sel)
        rem_verts.append(vs)
        stairs.append(stair)
    removed_any = np.any(np.stack(rem_sel), axis=0)
    verts, uvs, faces, tags = [V0], [UV0], [], []
    kept = [f for f, x in zip(F0, removed_any) if not x]
    faces += kept
    tags += [tag] * len(kept)
    base = len(V0)
    metas, trims, rims = [], [], []
    for p, stair in zip(preps, stairs):
        N, S, h, P, t3, n_vis, prof = p["N"], p["S"], p["h"], p["P"], p["t3"], p["n_vis"], p["prof"]
        ptag = tag + (f"_{p['name']}" if p["name"] else "")
        rim_ids = np.arange(base, base + N)
        verts.append(s.points(p["rim_uv"]))
        uvs.append(p["rim_uv"])
        base += N
        ring_ids = []
        for ro in p["rings_out"]:
            ring_ids.append(np.arange(base, base + N))
            verts.append(s.points(ro))
            uvs.append(ro)
            base += N
        prev = rim_ids
        for ids in ring_ids:
            for i in range(N):
                faces.append((int(prev[i]), int(prev[(i + 1) % N]), int(ids[(i + 1) % N]), int(ids[i])))
                tags.append(tag)
            prev = ids
        zt = zipper(p["rings_out"][-1] * S, UV0[stair] * S)
        outer_ids = np.array(stair)
        for tri in zt:
            faces.append(tuple(int(ring_ids[-1][k]) if lab == "I" else int(outer_ids[k]) for lab, k in tri))
            tags.append(tag)
        # ---- walls
        # Rows offset inward shrink where the rim turns tightly (slot ends): with N vertices per row the
        # inner rows bunch to sub-millimetre edges and every triangulation of the floor ring then holds
        # a needle. Each row keeps an arc-length-spaced subset of the previous row's vertices (edges
        # >= keep_frac x rim spacing, mitre corners always kept); dropped vertices close with fan triangles.
        prev = rim_ids
        lims = []
        er, wr = p["entry_rows"], p["wall_rows"]
        cur = np.arange(N)  # rim indices present in the previous row (loop order)
        prev_id = {int(i): int(rim_ids[i]) for i in range(N)}
        corner = p["is_corner"] if p["keep"] else np.zeros(N, bool)
        ds_loc = np.minimum(p["ds_rim"], np.roll(p["ds_rim"], 1))  # local rim spacing (graded sampling: the finer neighbour)
        min_edge = 0.45 * np.minimum(ds_loc, h)
        decimated = 0
        Xr = P
        for rr in range(prof.shape[1]):
            o = prof[:, rr, 0]
            lim = taper_limit(o, p["rho_in"], p["ds_rim"])
            if p["keep"]:
                lim = np.where(p["is_corner"], o * p["scale"], lim)
            lims.append(lim)
            if p["draw"] is None:
                Xr = P + t3 * lim[:, None] - n_vis * prof[:, rr, 1][:, None]
            else:
                # drawn pocket: offset along the surface (uv), then sink along a direction that turns from
                # the rim normal into the draw direction across the entry roll (G1 with the skin at the rim)
                b = prof[:, rr, 1]
                beta = np.clip(b / max(p["r"], 1e-9), 0.0, 1.0)
                beta = beta * beta * (3 - 2 * beta)
                dd = (1 - beta)[:, None] * n_vis + beta[:, None] * p["draw"][None]
                dd /= np.maximum(np.linalg.norm(dd, axis=1, keepdims=True), 1e-30)
                Xr = s.points(np.clip(p["rim_uv"] + p["t_uv"] * lim[:, None], 1e-9, 1 - 1e-9)) - dd * b[:, None]
            if p["keep"] and p["is_corner"].any():
                Xr = _mitre_monotone(Xr, P, p["is_corner"])
            nxt = _decimate_loop(Xr, cur, corner, min_edge)
            decimated += len(cur) - len(nxt)
            new_id = {int(i): base + k_ for k_, i in enumerate(nxt)}
            verts.append(Xr[nxt])
            uvs.append(np.full((len(nxt), 2), np.nan))
            base += len(nxt)
            part = "_roll" if rr < er else ("_wall" if rr < er + wr else "_fillet")
            kept = set(int(i) for i in nxt)
            owner = int(nxt[-1])  # last kept index at or before the loop position (wraps)
            first_kept_pos = int(np.nonzero(np.isin(cur, nxt))[0][0])
            M = len(cur)
            for jj in range(M):
                j = (first_kept_pos + jj) % M
                a, b = int(cur[j]), int(cur[(j + 1) % M])
                if a in kept:
                    owner = a
                if b in kept:
                    faces.append((prev_id[a], prev_id[b], new_id[b], new_id[owner]))
                else:
                    faces.append((prev_id[a], prev_id[b], new_id[owner]))
                tags.append(ptag + part)
            cur = np.asarray(nxt)
            prev_id = new_id
        X_floor_full = Xr
        floor_idx = cur  # rim indices that survive to the floor ring
        floor_ring = np.array([prev_id[int(i)] for i in floor_idx])
        # ---- floor (meshed in uv inside the footprint, mapped to the offset surface)
        floor_mode = "none"
        if not p["through"]:
            foot = p["foot"][floor_idx]
            fS = foot * S
            inside_f = _inside(foot, UV0)
            dfoot = _dist_to_loop(UV0 * S, fS)
            zf = None
            # the floor ring's true positions (wall profile) can bunch where the taper limit varies; the
            # zipper triangulates their projected uv, falling back to the nominal footprint
            Xring = np.vstack(verts)[floor_ring]
            uv_true, _ = project_points(s, Xring)
            rings_uv = [uv_true * S, fS] if _signed_area(uv_true * S) > 0 else [fS]
            best = None  # (worst triangle ratio, margin, faces, inner loop, zipper): the first sliver-free margin wins
            for marg in (0.5, 1.0, 1.6, 2.4):
                ok_v = inside_f & (dfoot > marg * h)
                sel_f = np.array([ok_v[list(f)].all() for f in F0])
                sel_f = clean_region(F0, sel_f) if sel_f.any() else sel_f
                fg = [f for f, x in zip(F0, sel_f) if x]
                loops_f = boundary_loops(fg) if fg else []
                if len(loops_f) != 1:
                    break
                il = loops_f[0]
                if _signed_area(UV0[il] * S) < 0:
                    il = il[::-1]
                Pi, _, _, ni_ = frame(s, UV0[il])  # needle check on the real 3D floor (ring from the wall profile)
                Xi = Pi - ((ni_ * n_vis_sign) if p["draw"] is None else p["draw"][None]) * p["depth_at"](UV0[il])[:, None]
                for ruv in rings_uv:
                    try:
                        z_ = zipper(UV0[il] * S, ruv)
                    except OpError:
                        continue
                    q_ = _zipper_worst_ratio(z_, Xi, Xring)
                    if best is None or q_ > best[0]:
                        best = (q_, marg, fg, il, z_)
                if best is not None and best[0] >= 0.002:
                    break
            if best is not None:
                _, floor_margin, floor_faces_grid, inner_loop, zf = best
            if zf is not None:
                floor_mode = f"grid+zipper (margin {floor_margin} h)"
                used = sorted(set(i for f in floor_faces_grid for i in f))
                fuv = UV0[used]
                Pf, _, _, nf = frame(s, fuv)
                Xf = Pf - ((nf * n_vis_sign) if p["draw"] is None else p["draw"][None]) * p["depth_at"](fuv)[:, None]
                gmap = {gi: base + k_ for k_, gi in enumerate(used)}
                verts.append(Xf)
                uvs.append(np.full((len(used), 2), np.nan))
                base += len(used)
                for f in floor_faces_grid:
                    faces.append(tuple(gmap[i] for i in f))
                    tags.append(ptag + "_floor")
                for tri in zf:
                    faces.append(tuple(gmap[inner_loop[k]] if lab == "I" else int(floor_ring[k]) for lab, k in tri))
                    tags.append(ptag + "_floor")
            else:
                floor_mode = "strip"
                ax = np.linalg.svd(fS - fS.mean(0), full_matrices=False)[2][0]
                pr = fS @ ax
                p0, p1 = int(np.argmin(pr)), int(np.argmax(pr))
                Nf = len(fS)
                ch1 = [(p0 + k_) % Nf for k_ in range((p1 - p0) % Nf + 1)]
                ch2 = [(p0 - k_) % Nf for k_ in range((p0 - p1) % Nf + 1)]
                for tri in zipper_open(fS[ch1], fS[ch2]):
                    faces.append(tuple(int(floor_ring[ch1[k]]) if lab == "A" else int(floor_ring[ch2[k]]) for lab, k in tri))
                    tags.append(ptag + "_floor")
        Vfl = X_floor_full if not p["through"] else None
        rim_uv, dense, is_corner = p["rim_uv"], p["dense"], p["is_corner"]
        trim_err = float(np.max(_dist_to_loop(rim_uv * S, dense * S)))
        trim_err_uv = float(np.max(_dist_to_loop(rim_uv, dense)))
        meas = (float(np.max(((P - Vfl) * (n_vis if p["draw"] is None else p["draw"][None])).sum(1))) if not p["through"]
                else float(np.max(prof[:, -1, 1])))
        wi = er + wr - 1  # last straight-wall row (before any floor fillet)
        eff = np.degrees(np.arctan(np.maximum(lims[wi] - lims[er - 1], 0) / np.maximum(prof[:, wi, 1] - prof[:, er - 1, 1], 1e-9)))
        D_rim = p["D_rim"]
        metas.append({"name": p["name"],
                      "depth_m": round(meas, 6), "depth_min_m": round(float(D_rim.min()), 6), "depth_max_m": round(float(D_rim.max()), 6),
                      "trim_uv_max_error": trim_err_uv, "trim_max_error_m": trim_err, "rim_vertices": N, "draft_deg": p["draft_deg"],
                      "entry_radius_m": p["r"], "floor_radius_m": p["floor_radius"], "min_effective_draft_deg": round(float(eff.min()), 2),
                      "rim_vertices_with_reduced_offset": int((lims[-1] < prof[:, -1, 0] * np.where(is_corner, p["scale"], 1) - 1e-9).sum()),
                      "corner_mode": p["corner_mode"], "mitred_corners": int(is_corner.sum()), "through": p["through"]})
        trims.append({"mode": "conform", "rim_spacing_m": round(h, 5), "band_rings": len(p["rings_out"]), "zipper_triangles": len(zt),
                      "staircase_vertices": len(stair), "floor_mode": floor_mode, "wall_vertices_decimated": int(decimated),
                      "floor_ring_vertices": int(len(floor_idx)),
                      "note": "rim sampled evenly on the exact outline; rim-aligned quad rings; grid joined by an orientation-checked zipper; floor meshed in uv"})
        rims.append(np.array(P))
    V = np.vstack(verts)
    UVall = np.vstack(uvs)
    from .cage import _orient_consistent
    out = PolyMesh(V, faces, {}, {}, UVall, tags)
    out = _orient_consistent(out.compact())
    # orient so the panel faces the visible side
    fi = next(k for k, t in enumerate(out.face_tags) if t == tag)
    f = out.faces[fi]
    pp = out.verts[list(f)]
    fn = np.cross(pp[1] - pp[0], pp[2] - pp[0])
    if out.uv is not None and not np.isnan(out.uv[f[0]]).any():
        _, _, _, nn = frame(s, out.uv[[f[0]]])
        if (fn @ (nn[0] * n_vis_sign)) < 0:
            out.faces = [tuple(reversed(ff)) for ff in out.faces]
    out.meta.update(lane="C", openings=metas, trims=trims, surface=getattr(s, "name", "surface"))
    out.meta["rims_xyz"] = rims
    return out


def conform_recess(s, outline_uv, depth, u, v, draft_deg=8.0, entry_radius=0.006, entry_rows=3, floor_radius=0.0, floor_rows=0,
                   wall_rows=2, h_trim=None, corner_mode="round", corner_deg=25.0, max_turn_deg=7.5, depth_end=None, depth_axis="u",
                   through=False, tag="panel", n_vis_sign=None):
    """Build surface + roll + walls (+ fillet) + floor with a conforming trim (one opening)."""
    o = dict(outline_uv=outline_uv, depth=depth, draft_deg=draft_deg, entry_radius=entry_radius, entry_rows=entry_rows, floor_radius=floor_radius,
             floor_rows=floor_rows, wall_rows=wall_rows, corner_mode=corner_mode, corner_deg=corner_deg, max_turn_deg=max_turn_deg,
             depth_end=depth_end, depth_axis=depth_axis, through=through, name="")
    out = conform_openings(s, [o], u, v, h_trim, tag, n_vis_sign)
    rec = dict(out.meta.pop("openings")[0])
    rec.pop("name")
    out.meta["recess"] = rec
    out.meta["trim"] = out.meta.pop("trims")[0]
    out.meta["rim_xyz"] = out.meta.pop("rims_xyz")[0]
    return out
