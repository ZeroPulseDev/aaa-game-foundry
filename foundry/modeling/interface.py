"""Mating interfaces between components (Lane E): seating, clearance and spanning, measured on the
actual host geometry.

An insert (lens, glazing pane, light guide, slat) is placed from the host's real surface, never
from a mean-normal guess. ``interface.seat_loop`` moves each point of an aperture outline down by a
stated depth (along a draw direction or the local normal) and then inward until it is exactly
``clearance`` away from the host. The result is a loop inside the aperture that cannot intersect
the aperture wall. ``interface.span_aperture`` finds a duct's walls at a stated depth by ray
casting and spans them with straight members whose ends are embedded by a stated amount (a bonded
joint with a declared depth). ``interface.clearance`` measures the smallest distance and any
crossings between two meshes. Every op reports what it measured, so a contract can be checked
against it.
"""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

from .mesh import PolyMesh
from .registry import OpError, op


def _tris(m: PolyMesh) -> np.ndarray:
    V = np.asarray(m.verts, float)
    T = []
    for f in m.faces:
        for k in range(1, len(f) - 1):
            T.append((f[0], f[k], f[k + 1]))
    T = np.asarray(T, int)
    return V[T]


def point_tri_dist(p, a, b, c):
    """Closest points from p (n,3) to triangles a,b,c (n,3) each: returns (distance, closest point)."""
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = (ab * ap).sum(1), (ac * ap).sum(1)
    bp = p - b
    d3, d4 = (ab * bp).sum(1), (ac * bp).sum(1)
    cp = p - c
    d5, d6 = (ab * cp).sum(1), (ac * cp).sum(1)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    den = np.maximum(va + vb + vc, 1e-300)
    q = a + ab * (vb / den)[:, None] + ac * (vc / den)[:, None]
    m1 = (d1 <= 0) & (d2 <= 0)
    q[m1] = a[m1]
    m2 = (d3 >= 0) & (d4 <= d3)
    q[m2] = b[m2]
    m3 = (d6 >= 0) & (d5 <= d6)
    q[m3] = c[m3]
    m4 = (vc <= 0) & (d1 >= 0) & (d3 <= 0) & ~(m1 | m2 | m3)
    t = d1 / np.maximum(d1 - d3, 1e-300)
    q[m4] = (a + ab * t[:, None])[m4]
    m5 = (vb <= 0) & (d2 >= 0) & (d6 <= 0) & ~(m1 | m2 | m3 | m4)
    t = d2 / np.maximum(d2 - d6, 1e-300)
    q[m5] = (a + ac * t[:, None])[m5]
    m6 = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0) & ~(m1 | m2 | m3 | m4 | m5)
    t = (d4 - d3) / np.maximum((d4 - d3) + (d5 - d6), 1e-300)
    q[m6] = (b + (c - b) * t[:, None])[m6]
    return np.linalg.norm(p - q, axis=1), q


class TriGrid:
    """Uniform-grid index over a triangle soup: nearest distance and ray casting."""

    def __init__(self, T: np.ndarray, cell: float = 0.02):
        self.T = np.asarray(T, float)
        self.cell = float(cell)
        self.grid = defaultdict(list)
        lo = np.floor(self.T.min(1) / cell).astype(int)
        hi = np.floor(self.T.max(1) / cell).astype(int)
        for i in range(len(self.T)):
            for gx in range(lo[i, 0], hi[i, 0] + 1):
                for gy in range(lo[i, 1], hi[i, 1] + 1):
                    for gz in range(lo[i, 2], hi[i, 2] + 1):
                        self.grid[(gx, gy, gz)].append(i)

    @classmethod
    def of(cls, mesh: PolyMesh, cell: float = 0.02):
        return cls(_tris(mesh), cell)

    def _cand(self, lo, hi):
        a, b = np.floor(np.asarray(lo) / self.cell).astype(int), np.floor(np.asarray(hi) / self.cell).astype(int)
        s = set()
        for gx in range(a[0], b[0] + 1):
            for gy in range(a[1], b[1] + 1):
                for gz in range(a[2], b[2] + 1):
                    s.update(self.grid.get((gx, gy, gz), ()))
        return np.fromiter(s, int) if s else np.zeros(0, int)

    def nearest(self, pts, radius=0.05):
        pts = np.atleast_2d(np.asarray(pts, float))
        d_out = np.full(len(pts), np.inf)
        q_out = np.full((len(pts), 3), np.nan)
        for i, p in enumerate(pts):
            idx = self._cand(p - radius, p + radius)
            if not len(idx):
                continue
            T = self.T[idx]
            d, q = point_tri_dist(np.repeat(p[None], len(idx), 0), T[:, 0], T[:, 1], T[:, 2])
            k = int(np.argmin(d))
            d_out[i], q_out[i] = d[k], q[k]
        return d_out, q_out

    def raycast(self, origins, dirs, max_dist):
        """First hit distance along each unit ray (inf if none within max_dist)."""
        O = np.atleast_2d(np.asarray(origins, float))
        Dn = np.atleast_2d(np.asarray(dirs, float))
        out = np.full(len(O), np.inf)
        for i in range(len(O)):
            o, d = O[i], Dn[i]
            e = o + d * max_dist
            idx = self._cand(np.minimum(o, e), np.maximum(o, e))
            if not len(idx):
                continue
            T = self.T[idx]
            v0, e1, e2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
            pv = np.cross(d[None], e2)
            det = (e1 * pv).sum(1)
            ok = np.abs(det) > 1e-14
            inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
            tv = o[None] - v0
            u = (tv * pv).sum(1) * inv
            qv = np.cross(tv, e1)
            v = (qv * d[None]).sum(1) * inv
            t = (e2 * qv).sum(1) * inv
            hit = ok & (u >= -1e-12) & (v >= -1e-12) & (u + v <= 1 + 1e-12) & (t > 1e-9) & (t <= max_dist)
            if hit.any():
                out[i] = float(t[hit].min())
        return out


def _resample_closed(P, n):
    Q = np.vstack([P, P[:1]])
    sl = np.r_[0, np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))]
    t = np.linspace(0, sl[-1], n + 1)[:-1]
    return np.stack([np.interp(t, sl, Q[:, k]) for k in range(3)], 1)


def _loop_frames(L, normals):
    """Unit tangent and inward (left of travel, for a loop seen CCW from the normal side) direction per point."""
    t = np.roll(L, -1, 0) - np.roll(L, 1, 0)
    t = t - (t * normals).sum(1, keepdims=True) * normals
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-300)
    w = np.cross(normals, t)
    # orient inward: towards the loop centroid on average
    c = L.mean(0)
    if ((c[None] - L) * w).sum() < 0:
        w = -w
    return t, w


def host_normals(host: PolyMesh, pts, surface_tag=None, radius=0.012):
    """Area-weighted normals of the host faces (optionally only those tagged ``surface_tag``) near each
    point, oriented consistently with the host's face winding."""
    V = np.asarray(host.verts, float)
    keep = [i for i, t in enumerate(host.face_tags) if surface_tag is None or t == surface_tag]
    F = [host.faces[i] for i in keep]
    sub = PolyMesh(V, F)
    fn = sub.face_normals()
    T = _tris(sub)
    area = 0.5 * np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1)
    fi = np.repeat(np.arange(len(F)), [len(f) - 2 for f in F])
    cen = T.mean(1)
    grid = TriGrid(T, max(radius, 0.01))
    out = np.zeros((len(pts), 3))
    for i, p in enumerate(np.asarray(pts, float)):
        idx = grid._cand(p - radius, p + radius)
        idx = idx[np.linalg.norm(cen[idx] - p, axis=1) <= radius] if len(idx) else idx
        if not len(idx):
            raise OpError("E_GEOMETRY", f"no host surface faces within {radius * 1000:.0f} mm of {np.round(p, 4).tolist()}", "check the outline lies on the host")
        n = (fn[fi[idx]] * area[idx, None]).sum(0)
        out[i] = n / np.linalg.norm(n)
    return out


def seat_loop_points(host: PolyMesh, outline, depth, clearance, direction=None, surface_tag=None, max_inset=0.05, normals=None, smooth=0):
    L = np.asarray(outline, float)
    if np.linalg.norm(L[0] - L[-1]) < 1e-12:
        L = L[:-1]
    n = np.asarray(normals, float) if normals is not None else host_normals(host, L, surface_tag)
    sink = np.repeat(np.asarray(direction, float)[None] / np.linalg.norm(direction), len(L), 0) if direction is not None else n
    _, w = _loop_frames(L, n)
    w = w - (w * sink).sum(1, keepdims=True) * sink  # move inward in the plane across the sink direction
    w /= np.maximum(np.linalg.norm(w, axis=1, keepdims=True), 1e-300)
    grid = TriGrid.of(host, 0.02)
    A = L - sink * depth
    t_wall = grid.raycast(A, w, max_inset)
    miss = ~np.isfinite(t_wall)
    if miss.any():
        k = int(np.argmax(miss))
        raise OpError("E_GEOMETRY", f"no aperture wall within {max_inset * 1000:.0f} mm inward of outline point {k} at depth {depth * 1000:.1f} mm "
                      f"({int(miss.sum())} of {len(L)} points)", "the depth may be below the pocket floor or outside a through duct; reduce depth or check the outline")
    # march past the wall until the point is exactly `clearance` from the host (bisection on the true distance)
    lo = t_wall.copy()
    hi = t_wall + 4 * clearance + 1e-4
    dh, _ = grid.nearest(A + w * hi[:, None], radius=0.05)
    for _ in range(40):
        bad = dh < clearance
        if not bad.any():
            break
        hi[bad] += 2 * clearance
        dh[bad], _ = grid.nearest(A[bad] + w[bad] * hi[bad, None], radius=0.05)
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        dm, _ = grid.nearest(A + w * mid[:, None], radius=0.05)
        far = dm >= clearance
        hi = np.where(far, mid, hi)
        lo = np.where(far, lo, mid)
    P = A + w * hi[:, None]
    if smooth:
        # even arc-length spacing, then Taubin smoothing (removes the corner bunching / jitter of the inward
        # march); smoothing pulls convex corners inward, i.e. away from the wall. Points that end up closer
        # than `clearance` are pushed inward again.
        P = _resample_closed(P, len(P))
        for _ in range(int(smooth)):
            for lam in (0.5, -0.53):
                P = P + lam * (0.5 * (np.roll(P, 1, 0) + np.roll(P, -1, 0)) - P)
        P = _resample_closed(P, len(P))
        _, w2 = _loop_frames(P, np.repeat(sink.mean(0, keepdims=True), len(P), 0) if direction is not None else host_normals(host, P + sink[:1] * depth, surface_tag, 0.03))
        dd, _ = grid.nearest(P, radius=0.05)
        for _ in range(60):
            bad = dd < clearance
            if not bad.any():
                break
            P[bad] += w2[bad] * (clearance - dd[bad] + 2e-6)[:, None]
            dd[bad], _ = grid.nearest(P[bad], radius=0.05)
    d, _ = grid.nearest(P, radius=0.05)
    rep = {"points": int(len(P)), "depth_m": float(depth), "clearance_requested_m": float(clearance), "smooth_iterations": int(smooth),
           "clearance_min_m": float(d.min()), "clearance_max_m": float(d.max()), "inset_from_outline_m": [float(hi.min()), float(hi.max())],
           "sink": "direction" if direction is not None else "local host normal"}
    return P, rep


@op("interface.seat_loop", "E", "Seat an insert's rim inside an aperture: each outline point moves down by `depth` (along a draw direction or the local host normal), then inward past the aperture wall until it is exactly `clearance` from the host. The loop cannot intersect the wall; the achieved clearance is measured.",
    params={"host": {"type": "mesh"}, "outline": {"type": "polyline3", "min_points": 3, "doc": "aperture outline on the host (closed loop)"},
            "depth": {"type": "number", "min": 0.0, "max": 0.5, "doc": "how far below the outline the rim sits (m)"},
            "clearance": {"type": "number", "min": 0.0001, "max": 0.05, "doc": "gap between the rim and the host (m)"},
            "direction": {"type": "any", "default": None, "doc": "outward draw direction [x,y,z]; None = local host normal"},
            "surface_tag": {"type": "any", "default": None, "doc": "host face tag used for normals (skip roll / wall faces)"},
            "max_inset": {"type": "number", "min": 0.001, "max": 0.5, "default": 0.05},
            "smooth": {"type": "integer", "min": 0, "max": 200, "default": 0, "doc": "Taubin smoothing passes after even resampling (removes corner bunching); clearance re-enforced"}},
    returns={"type": "polyline3", "doc": "seated loop; the measured report comes from interface.seat_loop_points"},
    validation=["achieved clearance within 1e-5 m of the request at every point", "no point leaves the aperture"],
    failure_modes=[{"code": "E_GEOMETRY", "when": "no aperture wall is found inward of an outline point at that depth, or no host faces near the outline",
                    "hint": "reduce depth (it may be below a pocket floor), check the outline lies on the host"}])
def seat_loop(host, outline, depth, clearance, direction=None, surface_tag=None, max_inset=0.05, smooth=0):
    P, _ = seat_loop_points(host, outline, depth, clearance, direction, surface_tag, max_inset, smooth=smooth)
    return P


def span_aperture_paths(host: PolyMesh, outline, direction, levels, back, embed, n=24, axis=(0.0, 0.0, 1.0), max_span=2.0, inset=0.0):
    """Straight members across a duct: at each level (fraction of the outline's extent along `axis`),
    the member lies `back` behind the outline along -direction and runs between the two duct walls,
    each end embedded `embed` into the wall."""
    L = np.asarray(outline, float)
    D = np.asarray(direction, float) / np.linalg.norm(direction)
    ax = np.asarray(axis, float)
    ax = ax - (ax @ D) * D
    ax /= np.linalg.norm(ax)
    lat = np.cross(D, ax)
    h = L @ ax
    grid = TriGrid.of(host, 0.02)
    paths, rep = [], []
    for f in levels:
        hv = h.min() + (h.max() - h.min()) * float(f)
        # the outline's crossings of this level give the member's lateral extent and centre
        s = (h - hv)
        cr = []
        for i in range(len(L)):
            j = (i + 1) % len(L)
            if s[i] == 0 or s[i] * s[j] < 0:
                t = s[i] / (s[i] - s[j]) if s[i] != s[j] else 0.0
                cr.append(L[i] + (L[j] - L[i]) * t)
        if len(cr) < 2:
            raise OpError("E_GEOMETRY", f"level {f} does not cross the outline twice", "keep levels strictly inside (0, 1)")
        cr = np.asarray(cr)
        pl = cr @ lat
        a, b = cr[int(np.argmin(pl))], cr[int(np.argmax(pl))]
        c = 0.5 * (a + b) - D * back
        t1 = grid.raycast(c[None], (-lat)[None], max_span)[0]
        t2 = grid.raycast(c[None], lat[None], max_span)[0]
        if not (np.isfinite(t1) and np.isfinite(t2)):
            raise OpError("E_GEOMETRY", f"level {f}: duct wall not found {back * 1000:.0f} mm behind the outline", "reduce back (the duct may be shorter)")
        p0, p1 = c - lat * (t1 + embed - inset), c + lat * (t2 + embed - inset)
        paths.append(p0[None] + (p1 - p0)[None] * np.linspace(0, 1, n)[:, None])
        rep.append({"level": float(f), "span_m": float(t1 + t2), "embed_m": float(embed)})
    return paths, rep


@op("interface.span_aperture", "E", "Straight members (slats, louvres, bars) across a through duct: at each level they sit `back` behind the outline along the draw direction and run wall to wall (found by ray casting the real duct), each end embedded `embed` into the wall (a bonded joint of declared depth).",
    params={"host": {"type": "mesh"}, "outline": {"type": "polyline3", "min_points": 3}, "direction": {"type": "vec3", "doc": "outward draw direction of the duct"},
            "levels": {"type": "list", "min_items": 1, "doc": "fractions (0,1) of the outline's extent along axis"},
            "back": {"type": "number", "min": 0.0, "max": 0.5}, "embed": {"type": "number", "min": 0.0, "max": 0.05},
            "n": {"type": "integer", "min": 2, "max": 200, "default": 24}, "axis": {"type": "vec3", "default": [0.0, 0.0, 1.0]},
            "max_span": {"type": "number", "min": 0.01, "max": 5.0, "default": 2.0}, "inset": {"type": "number", "min": 0.0, "max": 0.05, "default": 0.0}},
    returns={"type": "list", "doc": "one polyline per level (member centre line)"},
    failure_modes=[{"code": "E_GEOMETRY", "when": "a level does not cross the outline twice, or no duct wall is found behind it", "hint": "keep levels inside (0,1); reduce back"}])
def span_aperture(host, outline, direction, levels, back, embed, n=24, axis=(0.0, 0.0, 1.0), max_span=2.0, inset=0.0):
    paths, _ = span_aperture_paths(host, outline, direction, levels, back, embed, n, axis, max_span, inset)
    return [p.tolist() for p in paths]


def clearance_report(a: PolyMesh, b: PolyMesh, sample_step=1, radius=0.05):
    """Smallest distance from a's vertices to b's surface and from b's to a's, plus crossing count."""
    from .validate import cross_hits
    ga, gb = TriGrid.of(a, 0.02), TriGrid.of(b, 0.02)
    da, _ = gb.nearest(np.asarray(a.verts, float)[::sample_step], radius)
    db, _ = ga.nearest(np.asarray(b.verts, float)[::sample_step], radius)
    hits = cross_hits(a, b)
    return {"min_m": float(min(da.min(), db.min())), "a_to_b_min_m": float(da.min()), "b_to_a_min_m": float(db.min()),
            "crossings": int(len(hits)), "search_radius_m": radius}


@op("interface.clearance", "V", "Clearance between two meshes: smallest vertex-to-surface distance both ways and the number of edge/triangle crossings (an intersection shows as crossings > 0 even when the vertex distance is small).",
    params={"a": {"type": "mesh"}, "b": {"type": "mesh"}, "radius": {"type": "number", "min": 0.001, "max": 1.0, "default": 0.05}},
    returns={"type": "any", "doc": "{min_m, a_to_b_min_m, b_to_a_min_m, crossings, search_radius_m} (inf when nothing is within radius)"},
    failure_modes=[])
def clearance(a, b, radius=0.05):
    return clearance_report(a, b, 1, radius)


# ------------------------------------------------------------------------------------------------ seam metrics
def seam_metrics(EA, NA, EB, NB, edge_radius, inset, closed_a=True):
    """Per-point measurements of a shut line between panel A and panel B.

    EA / NA: A's edge points and outward surface normals (the surface rows where the edge roll starts); EB / NB the
    same for B. ``inset``: how far each panel edge is set back from the shared design line inside its own surface
    (gap / 2 + edge radius). For each A point the nearest point on B's edge polyline is paired with it.

    flush_normal: |(qB - EA) . NA| - the step measured along A's normal (the original V3 measurement). On a crease
    seam it also contains the two set-backs, (inset) sin(theta) for normals theta apart, so it is only a flush on
    tangent seams.
    flush_section: each panel's edge is extrapolated along its own surface, normal to the seam, by ``inset`` to where
    it places the design line (P*); flush_section = |(PB* - PA*) . n_bis| / cos(theta / 2), n_bis the bisector of the
    two normals. It equals flush_normal on tangent seams, is 0 for an exact crease, and reads a step of one panel
    along its own normal at full size on any crease."""
    EA, NA, EB, NB = (np.asarray(a, float) for a in (EA, NA, EB, NB))
    A0 = EB
    A1 = np.roll(EB, -1, 0) if closed_a else np.vstack([EB[1:], EB[-1:]])
    d = A1 - A0
    dd = np.maximum((d * d).sum(1), 1e-30)
    s = np.clip(((EA[:, None] - A0[None]) * d[None]).sum(2) / dd[None], 0, 1)
    Q = A0[None] + s[..., None] * d[None]
    dist = np.linalg.norm(EA[:, None] - Q, axis=2)
    k = dist.argmin(1)
    i = np.arange(len(EA))
    q, ds, sk = Q[i, k], dist[i, k], s[i, k]
    nb = NB[k] * (1 - sk)[:, None] + NB[(k + 1) % len(NB)] * sk[:, None]
    nb /= np.maximum(np.linalg.norm(nb, axis=1, keepdims=True), 1e-30)
    na = NA / np.maximum(np.linalg.norm(NA, axis=1, keepdims=True), 1e-30)
    T = np.roll(EA, -1, 0) - np.roll(EA, 1, 0)
    T[0] = EA[1] - EA[0] if not closed_a else T[0]
    T[-1] = EA[-1] - EA[-2] if not closed_a else T[-1]
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-30)
    gap_dir = q - EA

    def out_dir(n, toward):
        u = np.cross(T, n)
        u /= np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-30)
        return u * np.where((u * toward).sum(1) < 0, -1.0, 1.0)[:, None]
    ua, ub = out_dir(na, gap_dir), out_dir(nb, -gap_dir)
    PA, PB = EA + inset * ua, q + inset * ub
    cosang = np.clip((na * nb).sum(1), -1, 1)
    theta = np.arccos(cosang)
    bis = na + nb
    bis /= np.maximum(np.linalg.norm(bis, axis=1, keepdims=True), 1e-30)
    flush_section = np.abs(((PB - PA) * bis).sum(1)) / np.maximum(np.cos(theta / 2), 0.0872)  # theta capped at 170 deg
    return {"distance": ds, "visible_gap": ds - 2 * edge_radius, "flush_normal": np.abs((gap_dir * na).sum(1)),
            "flush_section": flush_section, "normal_angle_deg": np.degrees(theta), "pair_index": k}


@op("interface.seam_metrics", "V", "Shut-line measurements between two panel edges: visible gap, flush along A's normal (valid on tangent seams), section flush (each edge extrapolated in its own surface to the design line; valid on tangent and crease seams), and the normal angle across the seam.",
    params={"edge_a": {"type": "polyline3"}, "normals_a": {"type": "polyline3", "doc": "outward unit normals at edge_a"},
            "edge_b": {"type": "polyline3"}, "normals_b": {"type": "polyline3", "doc": "outward unit normals at edge_b"},
            "edge_radius": {"type": "number", "min": 0.0, "max": 0.05, "default": 0.0018},
            "inset": {"type": "number", "min": 0.0, "max": 0.05, "default": 0.00355, "doc": "set-back of each edge from the design line inside its surface (gap / 2 + edge radius)"},
            "closed": {"type": "boolean", "default": False}},
    returns={"type": "any", "doc": "{visible_gap_m, flush_normal_m, flush_section_m, normal_angle_deg}: each {median, p95, max} (gap also p5, min)"},
    validation=["synthetic fixtures (tests/test_seam_metrics.py): coplanar, coplanar with a known step, 40 / 90 deg creases with and without a step, a tangent cylinder seam"],
    failure_modes=[{"code": "E_PARAM", "when": "point / normal counts differ", "hint": "pass one normal per edge point"}])
def seam_metrics_op(edge_a, normals_a, edge_b, normals_b, edge_radius=0.0018, inset=0.00355, closed=False):
    if len(edge_a) != len(normals_a) or len(edge_b) != len(normals_b):
        raise OpError("E_PARAM", "point / normal counts differ", "pass one normal per edge point")
    r = seam_metrics(edge_a, normals_a, edge_b, normals_b, edge_radius, inset, closed)

    def st(a, low=False):
        o = {"median": float(np.median(a)), "p95": float(np.percentile(a, 95)), "max": float(a.max())}
        if low:
            o.update(p5=float(np.percentile(a, 5)), min=float(a.min()))
        return o
    return {"visible_gap_m": st(r["visible_gap"], True), "flush_normal_m": st(r["flush_normal"]), "flush_section_m": st(r["flush_section"]),
            "normal_angle_deg": st(r["normal_angle_deg"])}
