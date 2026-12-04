"""Shell-aware thickness for evaluated surfaces (any lane).

A uniform offset folds wherever the surface curves toward the offset side with a radius smaller
than the thickness (a recess lip with a 2 mm entry radius cannot carry a 4 mm uniform inner
offset). ``mesh.shell`` measures, per vertex, the smallest radius of curvature on the offset side,
limits the local thickness to ``frac`` of it, slope-limits the thickness field along the surface
(no steps), offsets along even-thickness vertex normals (mitre-corrected at creases), and closes
every boundary loop with a rim wall. ``mode="strict"`` refuses to thin anywhere; ``min_thickness``
is a hard floor in both modes. The report says how much of the shell is thinner than requested, so
a part that only "builds" is never reported as meeting its thickness specification.
"""
from __future__ import annotations

import numpy as np

from .mesh import PolyMesh
from .registry import OpError, op


def _vertex_normals_even(m: PolyMesh):
    fn = m.face_normals()
    n = m.vertex_normals()
    worst = np.ones(len(m.verts))
    for fi, f in enumerate(m.faces):
        d = (n[list(f)] * fn[fi]).sum(1)
        worst[list(f)] = np.minimum(worst[list(f)], d)
    scale = 1.0 / np.clip(worst, 0.5, 1.0)  # even thickness at creases, capped at 2x
    return n, scale


def _edge_kmax(m: PolyMesh, n: np.ndarray, sign: float) -> np.ndarray:
    E = m.edges()
    V = m.verts
    d = V[E[:, 1]] - V[E[:, 0]]
    L2 = np.maximum((d * d).sum(1), 1e-30)
    # kappa_ij > 0 when the surface bends toward sign * n
    k = ((n[E[:, 1]] - n[E[:, 0]]) * d).sum(1) / L2 * (-sign)
    kmax = np.zeros(len(V))
    np.maximum.at(kmax, E[:, 0], k)
    np.maximum.at(kmax, E[:, 1], k)
    return kmax


def _quadric_kmax(m: PolyMesh, n: np.ndarray, sign: float, max_nb: int = 48) -> np.ndarray:
    """Largest principal curvature toward sign * n from a least-squares quadric height field
    h = a x^2 + b xy + c y^2 + d x + e y over each vertex's 2-ring (in its tangent frame). Unlike a
    per-edge normal difference it is not fooled by short edges / anisotropic triangles (a 50 mm
    sphere is recovered within 0.6 %)."""
    V = m.verts
    E = m.edges()
    nv = len(V)
    a = np.concatenate([E[:, 0], E[:, 1]])
    b = np.concatenate([E[:, 1], E[:, 0]])
    o = np.argsort(a, kind="stable")
    a, b = a[o], b[o]
    start = np.searchsorted(a, np.arange(nv + 1))
    one = [b[start[i]:start[i + 1]] for i in range(nv)]
    nb = np.full((nv, max_nb), -1, np.int64)
    for i in range(nv):
        s = np.unique(np.concatenate([one[i]] + [one[j] for j in one[i]])) if len(one[i]) else one[i]
        s = s[s != i][:max_nb]
        nb[i, :len(s)] = s
    valid = nb >= 0
    idx = np.where(valid, nb, 0)
    t1 = np.cross(n, [1.0, 0.0, 0.0])
    bad = np.linalg.norm(t1, axis=1) < 0.3
    t1[bad] = np.cross(n[bad], [0.0, 1.0, 0.0])
    t1 /= np.maximum(np.linalg.norm(t1, axis=1, keepdims=True), 1e-30)
    t2 = np.cross(n, t1)
    D = V[idx] - V[:, None, :]
    x = (D * t1[:, None]).sum(2)
    y = (D * t2[:, None]).sum(2)
    h = (D * n[:, None]).sum(2)
    sc = np.sqrt(((x * x + y * y) * valid).sum(1) / np.maximum(valid.sum(1), 1)) + 1e-12
    x, y, h = x / sc[:, None], y / sc[:, None], h / sc[:, None]
    A = np.stack([x * x, x * y, y * y, x, y], 2) * valid[..., None]
    AtA = np.einsum("nki,nkj->nij", A, A) + np.eye(5) * 1e-9
    Atb = np.einsum("nki,nk->ni", A, h * valid)
    c = np.linalg.solve(AtA, Atb[..., None])[..., 0]
    H = np.stack([np.stack([2 * c[:, 0], c[:, 1]], 1), np.stack([c[:, 1], 2 * c[:, 2]], 1)], 1) / sc[:, None, None]
    kmax = np.linalg.eigvalsh(sign * H)[:, 1]
    kmax[valid.sum(1) < 5] = _edge_kmax(m, n, sign)[valid.sum(1) < 5]
    return kmax


def offset_side_radius(m: PolyMesh, n: np.ndarray, sign: float = -1.0, method: str = "quadric") -> np.ndarray:
    """Smallest radius of curvature, per vertex, toward the offset side (sign * n).
    method "quadric" (default): 2-ring quadric fit; "edge": per-edge normal difference (cheap, but
    over-estimates curvature on short edges of anisotropic meshes)."""
    k = _quadric_kmax(m, n, sign) if method == "quadric" else _edge_kmax(m, n, sign)
    return np.where(k > 1e-9, 1.0 / np.maximum(k, 1e-9), np.inf)


def _slope_limit(t, m: PolyMesh, slope: float, iters: int = 60):
    E = m.edges()
    L = np.linalg.norm(m.verts[E[:, 1]] - m.verts[E[:, 0]], axis=1)
    for _ in range(iters):
        a = np.minimum(t[E[:, 0]], t[E[:, 1]] + slope * L)
        b = np.minimum(t[E[:, 1]], t[E[:, 0]] + slope * L)
        t2 = t.copy()
        np.minimum.at(t2, E[:, 0], a)
        np.minimum.at(t2, E[:, 1], b)
        if np.allclose(t2, t):
            break
        t = t2
    return t


@op("mesh.shell", "E", "Shell-aware thickness: local thickness limited to a fraction of the offset-side curvature radius (no fold where a uniform offset would exceed it), slope-limited, even-thickness normals, rim walls on every boundary loop; reports how much of the shell is thinner than requested.",
    params={"mesh": {"type": "mesh"}, "thickness": {"type": "number", "min": 0.0001, "max": 0.2},
            "side": {"type": "enum", "enum": ["inside", "outside"], "default": "inside", "doc": "offset against (inside) or along (outside) the vertex normals"},
            "mode": {"type": "enum", "enum": ["clamp", "strict"], "default": "clamp", "doc": "clamp: thin locally where curvature requires; strict: E_GEOMETRY instead"},
            "frac": {"type": "number", "min": 0.1, "max": 0.95, "default": 0.8, "doc": "local thickness <= frac x offset-side radius"},
            "min_thickness": {"type": "number", "min": 0.0, "max": 0.2, "default": 0.0, "doc": "hard floor: E_GEOMETRY if any vertex needs less"},
            "slope": {"type": "number", "min": 0.05, "max": 2.0, "default": 0.5, "doc": "max |d thickness / d s| along the surface"},
            "min_compression": {"type": "number", "min": 0.05, "max": 0.9, "default": 0.2, "doc": "measured guard: every inner edge keeps >= this fraction of its outer length (thickness reduced locally until it does)"}},
    returns={"type": "mesh", "doc": "closed solid (outer, inner, rim walls); meta.shell has requested / min / median thickness, thinned fraction, and the radius that limited it"},
    failure_modes=[{"code": "E_GEOMETRY", "when": "strict mode and the curvature needs thinning, or min_thickness cannot be met", "hint": "raise the entry / fillet radii to >= thickness / frac, or use a thinner shell"}])
def shell(mesh, thickness, side="inside", mode="clamp", frac=0.8, min_thickness=0.0, slope=0.5, min_compression=0.2):
    m = mesh
    n, sc = _vertex_normals_even(m)
    sign = -1.0 if side == "inside" else 1.0
    R = offset_side_radius(m, n, sign)
    t = np.minimum(thickness, frac * R)
    t = _slope_limit(t, m, slope)
    # measured guard: the estimate above is local; on the actual offset no edge may shrink below
    # min_compression of its outer length or flip direction (a needle / fold in the inner skin)
    E = m.edges()
    d_out = m.verts[E[:, 1]] - m.verts[E[:, 0]]
    L_out = np.maximum(np.linalg.norm(d_out, axis=1), 1e-30)
    guard_iters = 0
    for guard_iters in range(1, 41):
        inner = m.verts + sign * (t * sc)[:, None] * n
        d_in = inner[E[:, 1]] - inner[E[:, 0]]
        ratio = (d_in * d_out).sum(1) / (L_out * L_out)
        bad = ratio < min_compression
        if not bad.any():
            break
        f = np.ones(len(t))
        np.minimum.at(f, E[bad, 0], 0.85)
        np.minimum.at(f, E[bad, 1], 0.85)
        t = _slope_limit(t * f, m, slope)
    else:
        guard_iters = -1
    thin = t < thickness * (1 - 1e-6)
    tmin = float(t.min())
    worst = int(np.argmin(t))
    if mode == "strict" and thin.any():
        raise OpError("E_GEOMETRY", f"{int(thin.sum())} vertices need a thinner shell (min {tmin * 1000:.2f} mm of {thickness * 1000:.2f} mm; offset-side radius "
                                    f"{R[worst] * 1000:.2f} mm at {np.round(m.verts[worst], 4).tolist()})",
                      "raise the entry / fillet radii to >= thickness / frac, or use a thinner shell")
    if min_thickness and tmin < min_thickness:
        raise OpError("E_GEOMETRY", f"shell needs {tmin * 1000:.2f} mm at {np.round(m.verts[worst], 4).tolist()} (< min_thickness {min_thickness * 1000:.2f} mm; "
                                    f"offset-side radius {R[worst] * 1000:.2f} mm)", "raise the local radii to >= min_thickness / frac")
    if guard_iters < 0:
        raise OpError("E_GEOMETRY", "inner skin still folds after 40 guard iterations", "smooth the surface or use a thinner shell")
    nv = len(m.verts)
    faces = [tuple(f) for f in m.faces] + [tuple(int(i) + nv for i in f[::-1]) for f in m.faces]
    tags = list(m.face_tags) + [t_ + "_inner" for t_ in m.face_tags]
    loops = m.boundary_loops()
    for lp in loops:
        for k in range(len(lp)):
            a, b = int(lp[k]), int(lp[(k + 1) % len(lp)])
            faces.append((b, a, a + nv, b + nv))
            tags.append("shell_rim")
    from .cage import _orient_consistent
    out = _orient_consistent(PolyMesh(np.vstack([m.verts, inner]), faces, {}, {}, None, tags))
    # outward orientation: the outer copy keeps the input winding
    if out.faces[0] != tuple(m.faces[0]):
        out = PolyMesh(out.verts, [f[::-1] for f in out.faces], {}, {}, None, out.face_tags)
    out.meta = dict(m.meta)
    out.meta["shell"] = {"requested_m": thickness, "min_m": round(tmin, 6), "median_m": round(float(np.median(t)), 6),
                         "thinned_vertices": int(thin.sum()), "thinned_fraction": round(float(thin.mean()), 5),
                         "limiting_radius_m": round(float(R[worst]), 6) if np.isfinite(R[worst]) else None,
                         "limiting_point": np.round(m.verts[worst], 5).tolist(), "rim_loops": len(loops), "mode": mode, "frac": frac,
                         "meets_requested_thickness": bool(not thin.any()),
                         "curvature_estimator": "quadric 2-ring", "guard_iterations": guard_iters,
                         "min_edge_compression": round(float(ratio.min()), 4)}
    return out


def _dist_to_polyline(X, P):
    """Distance of each point X to the closed polyline P."""
    A, B = P, np.roll(P, -1, 0)
    d = B - A
    out = np.empty(len(X))
    for c in range(0, len(X), 256):
        x = X[c:c + 256]
        s = np.clip(((x[:, None] - A[None]) * d[None]).sum(2) / np.maximum((d * d).sum(1), 1e-30)[None], 0, 1)
        out[c:c + 256] = np.linalg.norm(x[:, None] - (A[None] + s[..., None] * d[None]), axis=2).min(1)
    return out


def _inset_loop(P0, b, nrm, want, corner_deg=25.0):
    """Inset displacement of a closed boundary loop: mitred offset (limit 2.5x), then per span between corners
    the vertices are re-spaced by their original arc-length fraction along the offset polyline with any
    folded-back vertices removed, so vertices closer to a corner than the inset do not cross (no swallowtail)."""
    N = len(P0)
    e1, e0 = np.roll(P0, -1, 0) - P0, P0 - np.roll(P0, 1, 0)
    c = (e1 * e0).sum(1) / np.maximum(np.linalg.norm(e1, axis=1) * np.linalg.norm(e0, axis=1), 1e-30)
    turn = np.degrees(np.arccos(np.clip(c, -1, 1)))
    cosh = np.clip(np.sqrt(np.maximum(0.5 * (1 + c), 0)), 0.4, 1.0)
    D = -b * (want / cosh)[:, None]
    D -= nrm * (D * nrm).sum(1, keepdims=True)
    Q = P0 + D
    corners = list(np.where(turn > corner_deg)[0])
    spans = [list(range(N)) + [0]] if not corners else         [[(corners[i] + j) % N for j in range((corners[(i + 1) % len(corners)] - corners[i]) % N or N) ] + [corners[(i + 1) % len(corners)]]
         for i in range(len(corners))]
    Qn = Q.copy()
    for I in spans:
        if len(I) < 3:
            continue
        Pi, Qi = P0[I], Q[I]
        keep = [0]
        for j in range(1, len(I) - 1):
            if np.dot(Qi[j] - Qi[keep[-1]], Pi[j] - Pi[keep[-1]]) > 0 and np.dot(Qi[-1] - Qi[j], Pi[-1] - Pi[j]) > 0:
                keep.append(j)
        keep.append(len(I) - 1)
        C = Qi[keep]
        sp = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(Pi, axis=0), axis=1))])
        sc = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(C, axis=0), axis=1))])
        if sp[-1] <= 0 or sc[-1] <= 0:
            continue
        tgt = sp / sp[-1] * sc[-1]
        new = np.stack([np.interp(tgt, sc, C[:, a]) for a in range(3)], 1)
        for j in range(1, len(I) - 1):
            Qn[I[j]] = new[j]
    return Qn - P0, len(corners)


def _loop_frames(m: PolyMesh, lp, n):
    """Per boundary vertex: unit tangent and in-surface outward direction (away from the panel)."""
    P = m.verts[lp]
    e1, e0 = np.roll(P, -1, 0) - P, P - np.roll(P, 1, 0)
    # sum of the unit edge directions: the true bisector even where the two edges differ in length
    t = e1 / np.maximum(np.linalg.norm(e1, axis=1, keepdims=True), 1e-30) + e0 / np.maximum(np.linalg.norm(e0, axis=1, keepdims=True), 1e-30)
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-30)
    b = np.cross(t, n[lp])
    b /= np.maximum(np.linalg.norm(b, axis=1, keepdims=True), 1e-30)
    # orientation: b must point away from the faces next to the loop
    vf = {}
    for fi, f in enumerate(m.faces):
        for i in f:
            vf.setdefault(i, fi)
    cen = np.array([m.verts[list(m.faces[vf[int(i)]])].mean(0) for i in lp])
    if float(((P - cen) * b).sum(1).mean()) < 0:
        b = -b
    return t, b


@op("mesh.panel_edge", "E", "Panel shut-line edge: insets a panel's boundary by gap/2 + radius along the surface and adds a rolled return flange (quarter roll of the given radius, then a flange down to depth), so two panels cut from one surface show a consistent gap with rolled edges.",
    params={"mesh": {"type": "mesh"}, "gap": {"type": "number", "min": 0.0, "max": 0.02, "default": 0.0035, "doc": "visible gap between neighbouring panels (m)"},
            "radius": {"type": "number", "min": 0.0002, "max": 0.01, "default": 0.0018, "doc": "edge roll radius (m)"},
            "depth": {"type": "number", "min": 0.001, "max": 0.05, "default": 0.009, "doc": "flange depth below the surface (m)"},
            "roll_rows": {"type": "int", "min": 1, "max": 8, "default": 3},
            "loops": {"type": "any", "default": "all", "doc": "'all', 'outer' (longest loop), 'lowest' (lowest mean z) or a list of loop indices"}},
    returns={"type": "mesh", "doc": "mesh with inset boundary and return flanges; meta.panel_edge has the achieved inset per loop (exact; nearby interior vertices relax monotonically so nothing folds)"},
    failure_modes=[{"code": "E_GEOMETRY", "when": "the mesh has no boundary loop", "hint": "panel edges apply to open panels"}])
def panel_edge(mesh, gap=0.0035, radius=0.0018, depth=0.009, roll_rows=3, loops="all"):
    m = mesh
    allp = m.boundary_loops()
    if not allp:
        raise OpError("E_GEOMETRY", "mesh has no boundary loop", "panel edges apply to open panels")
    if loops == "all":
        sel = list(range(len(allp)))
    elif loops == "outer":
        sel = [int(np.argmax([np.linalg.norm(np.diff(m.verts[lp + lp[:1]], axis=0), axis=1).sum() for lp in allp]))]
    elif loops == "lowest":
        sel = [int(np.argmin([m.verts[lp][:, 2].mean() for lp in allp]))]
    else:
        sel = [int(i) for i in loops]
    n = m.vertex_normals()
    V = m.verts.copy()
    want = gap / 2 + radius
    # 1. exact inset by band relaxation: every boundary vertex moves inward by `want` (mitred at corners),
    #    and vertices within a band of 4x that displacement follow with a linearly decaying share, so the
    #    distance-to-edge map d -> d + |D|(1 - d/B) stays monotone (no fold) and the gap is uniform
    #    (no clamping where the boundary faces are small).
    frames, segs, frames_corners = {}, [], {}
    for k in sel:
        lp = [int(i) for i in allp[k]]
        t, b = _loop_frames(m, lp, n)
        P0 = V[lp]
        dq, nc = _inset_loop(P0, b, n[lp], want)
        frames_corners[k] = nc
        Q = P0 + dq
        D = Q - P0
        frames[k] = (lp, t, b, D, P0)
        segs.append((P0, np.roll(P0, -1, 0), D, np.roll(D, -1, 0)))
    A0 = np.vstack([q[0] for q in segs]); A1 = np.vstack([q[1] for q in segs])
    D0 = np.vstack([q[2] for q in segs]); D1 = np.vstack([q[3] for q in segs])
    bset = {int(i) for k in sel for i in allp[k]}
    Bmax = 4.0 * float(np.linalg.norm(np.vstack([D0, D1]), axis=1).max())
    lo, hi = A0.min(0) - Bmax, A0.max(0) + Bmax
    cand = [i for i in np.where(np.all((V > lo) & (V < hi), axis=1))[0] if int(i) not in bset]
    moved = 0
    sdir = A1 - A0
    sl2 = np.maximum((sdir * sdir).sum(1), 1e-30)
    for c0 in range(0, len(cand), 512):
        ids = np.array(cand[c0:c0 + 512], int)
        X = V[ids]
        s_ = np.clip(((X[:, None] - A0[None]) * sdir[None]).sum(2) / sl2[None], 0, 1)
        Q = A0[None] + s_[..., None] * sdir[None]
        d = np.linalg.norm(X[:, None] - Q, axis=2)
        j = np.argmin(d, axis=1)
        dj, sj = d[np.arange(len(ids)), j], s_[np.arange(len(ids)), j]
        Dj = (1 - sj)[:, None] * D0[j] + sj[:, None] * D1[j]
        Bj = 4.0 * np.linalg.norm(Dj, axis=1)
        w = np.clip(1 - dj / np.maximum(Bj, 1e-30), 0, 1)
        disp = Dj * w[:, None]
        disp -= n[ids] * (disp * n[ids]).sum(1, keepdims=True)  # stay in the local tangent plane
        V[ids] = X + disp
        moved += int((w > 0).sum())
    faces = [tuple(f) for f in m.faces]
    tags = list(m.face_tags)
    newV = [V]
    base = len(V)
    rep = []
    tag0 = (m.face_tags[0] if m.face_tags else "panel")
    for k in sel:
        lp, t, b, D, P0 = frames[k]
        P = P0 + D
        V[lp] = P
        nn = n[lp]
        rows = []
        for a in np.linspace(0, np.pi / 2, roll_rows + 1)[1:]:
            rows.append(P + b * (radius * np.sin(a)) - nn * (radius * (1 - np.cos(a))))
        rows.append(P + b * radius - nn * depth)
        prev = np.array(lp)
        N = len(lp)
        for ri, R in enumerate(rows):
            ids = np.arange(base, base + N)
            newV.append(R)
            base += N
            for i in range(N):
                j = (i + 1) % N
                faces.append((int(prev[j]), int(prev[i]), int(ids[i]), int(ids[j])))
                tags.append(tag0.split("_")[0] + ("_edge_roll" if ri < roll_rows else "_edge_flange"))
            prev = ids
        ins = _dist_to_polyline(P, P0)  # achieved inset: true distance of the new edge to the original boundary
        rep.append({"loop": k, "vertices": N, "inset_requested_m": want, "inset_min_m": round(float(ins.min()), 6),
                    "inset_max_m": round(float(ins.max()), 6),
                    "corners": int(frames_corners.get(k, 0)), "clamped_vertices": 0})
    newV[0] = V
    out = PolyMesh(np.vstack(newV), faces, {}, {}, None, tags)
    from .cage import _orient_consistent
    out = _orient_consistent(out)
    if out.faces[0] != faces[0]:
        out = PolyMesh(out.verts, [f[::-1] for f in out.faces], {}, {}, None, out.face_tags)
    out.meta = dict(m.meta)
    out.meta["panel_edge"] = {"gap_m": gap, "radius_m": radius, "depth_m": depth, "loops": rep,
                              "method": "band relaxation (exact mitred inset; interior band of 4x the inset follows monotonically)",
                              "band_vertices_moved": moved}
    return out
