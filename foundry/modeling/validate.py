"""Lane V: curvature, topology, continuity and intersection validation for modeling outputs.

Every number produced here is a *measurement* of generated geometry. Definitions:

* **Needle / degenerate**: the V2 polygon-quality rule (``automotive.validate.polygon_quality``).
* **Sharp edge off declared lines**: interior edge with dihedral angle > ``threshold_deg`` (8 deg,
  the V2 threshold) whose both vertices are not on a declared crease (mesh creases or tags).
* **Section inflections** ("curvature defects"): the mesh is sliced by planes; along each slice
  the signed curvature of the planar polyline is computed (after resampling at ``step``) and the
  number of sign changes with |k| above ``k_min`` on both sides (hysteresis) is counted. A smooth
  convex panel should give 0; a designed shoulder over a concave scallop gives 1 per crossing.
  The benchmark states the intended count per section and reports the excess as defects.
* **Mean curvature noise**: |H_i - mean(H_neighbours)| per vertex (cotan Laplacian H), 95th
  percentile, excluding vertices on creases / boundaries.
* **Seam normal jump**: max angle between vertex normals of coincident boundary vertices of two
  meshes (or of two face-tag regions).
* **Self-intersections**: edge/triangle crossings between non-adjacent elements of one mesh.
"""

from __future__ import annotations

import math

import numpy as np

from .geom import TriGrid
from .mesh import PolyMesh, edge_key
from .registry import op


def topology(m: PolyMesh) -> dict:
    ef = m.edge_faces()
    nonman = sum(1 for fs in ef.values() if len(fs) > 2)
    # winding consistency: an interior edge must be used once in each direction
    dir_count = {}
    for f in m.faces:
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            dir_count[(a, b)] = dir_count.get((a, b), 0) + 1
    flipped = sum(1 for (a, b), c in dir_count.items() if c > 1 or (a < b and (b, a) not in dir_count and len(ef[edge_key(a, b)]) == 2))
    st = m.stats()
    return {**st, "non_manifold_edges": int(nonman), "inconsistent_winding_edges": int(flipped),
            "quad_ratio": round(st["quads"] / max(st["faces"], 1), 4)}


def quality(m: PolyMesh) -> dict:
    from ..automotive.validate import polygon_quality
    return polygon_quality(m.verts, m.faces)


def dihedral(m: PolyMesh, threshold_deg: float = 8.0, declared_vertices: set | None = None) -> dict:
    fn = m.face_normals()
    ef = m.edge_faces()
    crease_v = set(i for (a, b), s in m.creases.items() if s > 0 for i in (a, b))
    dv = crease_v | (declared_vertices or set())
    ang_all, off = [], []
    for e, fs in ef.items():
        if len(fs) != 2:
            continue
        c = float(np.clip(fn[fs[0]] @ fn[fs[1]], -1, 1))
        a = math.degrees(math.acos(c))
        ang_all.append(a)
        if a > threshold_deg and not (e[0] in dv and e[1] in dv):
            off.append((round(a, 2), [round(float(x), 4) for x in 0.5 * (m.verts[e[0]] + m.verts[e[1]])]))
    off.sort(key=lambda t: -t[0])
    arr = np.array(ang_all) if ang_all else np.zeros(1)
    return {"threshold_deg": threshold_deg, "interior_edges": len(ang_all), "max_dihedral_deg": round(float(arr.max()), 3),
            "p99_dihedral_deg": round(float(np.percentile(arr, 99)), 3), "sharp_off_declared": len(off), "examples": off[:8]}


def cotan_curvature(m: PolyMesh):
    """Mean curvature (magnitude, signed by the vertex normal) and Gaussian curvature per vertex."""
    V = m.verts
    T = m.triangles()
    n = len(V)
    L = np.zeros((n, 3))
    area = np.zeros(n)
    ang_sum = np.zeros(n)
    for k in range(3):
        i, j, l = T[:, k], T[:, (k + 1) % 3], T[:, (k + 2) % 3]
        a, b = V[j] - V[i], V[l] - V[i]
        cos = (a * b).sum(1)
        sin = np.linalg.norm(np.cross(a, b), axis=1)
        ang = np.arctan2(sin, cos)
        np.add.at(ang_sum, i, ang)
        cot = cos / np.maximum(sin, 1e-30)
        # edge j-l is opposite vertex i
        w = 0.5 * cot
        d = V[l] - V[j]
        np.add.at(L, j, w[:, None] * d)
        np.add.at(L, l, -w[:, None] * d)
        np.add.at(area, i, sin / 6.0)
    area = np.maximum(area, 1e-30)
    Hn = L / (2 * area[:, None])
    vn = m.vertex_normals()
    H = np.sign((Hn * vn).sum(1)) * np.linalg.norm(Hn, axis=1)
    K = (2 * np.pi - ang_sum) / area
    bverts = set(i for e in m.boundary_edges() for i in e)
    mask = np.ones(n, bool)
    mask[list(bverts)] = False
    K[~mask] = np.nan
    return H, K, mask


def curvature_noise(m: PolyMesh) -> dict:
    H, K, mask = cotan_curvature(m)
    crease_v = set(i for (a, b), s in m.creases.items() if s > 0 for i in (a, b))
    nb = {}
    for a, b in m.edges():
        nb.setdefault(a, []).append(b)
        nb.setdefault(b, []).append(a)
    excl = set(crease_v)
    for i in list(crease_v) + [i for i in range(len(H)) if not mask[i]]:
        excl.update(nb.get(i, []))
        excl.add(i)
    r = [abs(H[i] - np.mean(H[nb[i]])) for i in range(len(H)) if i in nb and i not in excl and mask[i]]
    r = np.array(r) if r else np.zeros(1)
    return {"mean_curvature_noise_p95_per_m": round(float(np.percentile(r, 95)), 4), "max_per_m": round(float(r.max()), 4),
            "H_range_per_m": [round(float(np.nanmin(H[mask])), 3), round(float(np.nanmax(H[mask])), 3)] if mask.any() else None,
            "sampled_vertices": int(len(r))}


def slice_mesh(m: PolyMesh, normal, offset: float) -> list:
    """Polylines where the plane n.x = offset cuts the mesh (chained segments)."""
    n = np.asarray(normal, float)
    n = n / np.linalg.norm(n)
    T = m.triangles()
    d = m.verts @ n - offset
    segs = []
    for t in T:
        dv = d[t]
        if (dv > 0).all() or (dv < 0).all():
            continue
        pts = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            if (dv[a] > 0) != (dv[b] > 0):
                s = dv[a] / (dv[a] - dv[b])
                pts.append(m.verts[t[a]] * (1 - s) + m.verts[t[b]] * s)
        if len(pts) == 2:
            segs.append(pts)
    if not segs:
        return []
    # chain by rounded endpoints
    key = lambda p: tuple(np.round(p / 1e-7).astype(np.int64))  # noqa: E731
    adj = {}
    for i, (p, q) in enumerate(segs):
        adj.setdefault(key(p), []).append((i, 0))
        adj.setdefault(key(q), []).append((i, 1))
    used = np.zeros(len(segs), bool)
    lines = []
    for s0 in range(len(segs)):
        if used[s0]:
            continue
        used[s0] = True
        chain = [segs[s0][0], segs[s0][1]]
        for end in (1, 0):
            while True:
                tip = chain[-1] if end == 1 else chain[0]
                nxt = None
                for i, w in adj.get(key(tip), []):
                    if not used[i]:
                        nxt = (i, w)
                        break
                if nxt is None:
                    break
                i, w = nxt
                used[i] = True
                other = segs[i][1 - w]
                if end == 1:
                    chain.append(other)
                else:
                    chain.insert(0, other)
        lines.append(np.array(chain))
    return lines


def planar_curvature(line: np.ndarray, normal, step: float) -> np.ndarray:
    from .cage import resample_polyline
    L = np.linalg.norm(np.diff(line, axis=0), axis=1).sum()
    n = max(int(L / step), 5)
    p = resample_polyline(line, n)
    nrm = np.asarray(normal, float) / np.linalg.norm(normal)
    t1 = p[1:-1] - p[:-2]
    t2 = p[2:] - p[1:-1]
    cr = np.cross(t1, t2) @ nrm
    ds = 0.5 * (np.linalg.norm(t1, axis=1) + np.linalg.norm(t2, axis=1))
    ang = np.arctan2(cr, (t1 * t2).sum(1))
    return ang / np.maximum(ds, 1e-30)


def inflections(k: np.ndarray, k_min: float) -> int:
    sgn = 0
    count = 0
    for x in k:
        if abs(x) < k_min:
            continue
        s = 1 if x > 0 else -1
        if sgn and s != sgn:
            count += 1
        sgn = s
    return count


@op("validate.sections", "V", "Slice a mesh with planes and count curvature sign changes (inflections) along each slice - the curvature-defect measure.",
    params={"mesh": {"type": "mesh"}, "normal": {"type": "vec3"}, "offsets": {"type": "list", "min_items": 1},
            "step": {"type": "number", "min": 0.001, "max": 0.2, "default": 0.01}, "k_min": {"type": "number", "min": 0, "default": 0.15,
                                                                                                 "doc": "curvature (1/m) below which the sign is ignored"}},
    returns={"type": "object", "doc": "{sections: [{offset, length_m, inflections, k_range}]}"})
def sections(mesh, normal, offsets, step=0.01, k_min=0.15):
    out = []
    for off in offsets:
        lines = slice_mesh(mesh, normal, float(off))
        for ln in lines:
            if len(ln) < 4:
                continue
            k = planar_curvature(ln, normal, step)
            # trim the ends (boundary rolls / support rings are features, not waviness)
            if len(k) > 8:
                k = k[2:-2]
            out.append({"offset": float(off), "length_m": round(float(np.linalg.norm(np.diff(ln, axis=0), axis=1).sum()), 4),
                        "inflections": inflections(k, k_min), "k_range": [round(float(k.min()), 3), round(float(k.max()), 3)]})
    return {"sections": out, "k_min_per_m": k_min, "step_m": step}


def seam_jump(a: PolyMesh, b: PolyMesh, tol: float = 1e-5) -> dict:
    na, nb_ = a.vertex_normals(), b.vertex_normals()
    ba = sorted(set(i for e in a.boundary_edges() for i in e))
    bb = sorted(set(i for e in b.boundary_edges() for i in e))
    if not ba or not bb:
        return {"shared_vertices": 0}
    g = TriGrid(b.verts, b.triangles())
    q, t, d = g.nearest(a.verts[ba])
    pairs = []
    for k, i in enumerate(ba):
        if d[k] < tol:
            j = bb[int(np.argmin(np.linalg.norm(b.verts[bb] - a.verts[i], axis=1)))]
            if np.linalg.norm(b.verts[j] - a.verts[i]) < tol:
                pairs.append((i, j))
    if not pairs:
        return {"shared_vertices": 0}
    ang = [math.degrees(math.acos(np.clip(abs(na[i] @ nb_[j]), -1, 1))) for i, j in pairs]
    return {"shared_vertices": len(pairs), "normal_jump_deg_max": round(max(ang), 3), "normal_jump_deg_mean": round(float(np.mean(ang)), 3)}


def tag_seam_jumps(m: PolyMesh) -> list:
    """Normal jump across edges shared by faces of different tags (welded patches)."""
    fn = m.face_normals()
    ef = m.edge_faces()
    acc = {}
    for e, fs in ef.items():
        if len(fs) != 2:
            continue
        ta, tb = m.face_tags[fs[0]], m.face_tags[fs[1]]
        if ta == tb:
            continue
        k = tuple(sorted((ta, tb)))
        a = math.degrees(math.acos(np.clip(fn[fs[0]] @ fn[fs[1]], -1, 1)))
        crease = m.creases.get(e, 0) > 0
        acc.setdefault(k, []).append((a, crease))
    return [{"tags": list(k), "edges": len(v), "max_deg": round(max(a for a, _ in v), 3),
             "max_uncreased_deg": round(max([a for a, c in v if not c] or [0.0]), 3)} for k, v in acc.items()]


def reference_deviation(m: PolyMesh, curves: dict, sample: float = 0.005) -> dict:
    """Distance (m) from target reference polylines to the mesh surface."""
    from .cage import resample_polyline
    g = TriGrid(m.verts, m.triangles())
    out = {}
    allv = []
    for name, c in curves.items():
        c = np.asarray(c, float)
        L = np.linalg.norm(np.diff(c, axis=0), axis=1).sum()
        p = resample_polyline(c, max(int(L / sample), 4))
        d = g.nearest(p)[2]
        allv.append(d)
        out[name] = {"max_mm": round(float(d.max() * 1000), 3), "rms_mm": round(float(np.sqrt((d ** 2).mean()) * 1000), 3)}
    a = np.concatenate(allv) if allv else np.zeros(1)
    return {"curves": out, "max_mm": round(float(a.max() * 1000), 3), "rms_mm": round(float(np.sqrt((a ** 2).mean()) * 1000), 3)}


def _hash_tris(V, T, cell):
    A, B, C = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    lo = np.floor(np.minimum(np.minimum(A, B), C) / cell).astype(np.int64)
    hi = np.floor(np.maximum(np.maximum(A, B), C) / cell).astype(np.int64)
    ks, ts = [], []
    span = hi - lo + 1
    for dx in range(int(span[:, 0].max())):
        for dy in range(int(span[:, 1].max())):
            for dz in range(int(span[:, 2].max())):
                mm = (dx < span[:, 0]) & (dy < span[:, 1]) & (dz < span[:, 2])
                idx = np.nonzero(mm)[0]
                ks.append(_hkey(lo[idx] + np.array([dx, dy, dz])))
                ts.append(idx)
    ks = np.concatenate(ks)
    ts = np.concatenate(ts)
    o = np.argsort(ks, kind="stable")
    return ks[o], ts[o], (A, B, C)


def _hkey(g):
    return (g[:, 0] + 200000) * 400000 * 400000 + (g[:, 1] + 200000) * 400000 + (g[:, 2] + 200000)


def edge_tri_hits(Ve, E, Vt, T, exclude_shared: bool = False, eps: float = 1e-6) -> np.ndarray:
    """Points where edges (Ve, E) cross triangles (Vt, T) (strictly inside the edge). Long edges are
    split into cell-sized pieces so every piece is looked up in the cell of its midpoint."""
    from ..automotive.intersect import _seg_tri
    if not len(T) or not len(E):
        return np.zeros((0, 3))
    el = np.linalg.norm(Ve[E[:, 1]] - Ve[E[:, 0]], axis=1)
    tl = np.linalg.norm(Vt[T[:, 1]] - Vt[T[:, 0]], axis=1)
    cell = max(float(np.median(np.concatenate([el, tl]))) * 2.0, 1e-4)
    ks, ts, (A, B, C) = _hash_tris(Vt, T, cell)
    k = np.maximum(1, np.ceil(el / cell)).astype(int)
    rep = np.repeat(np.arange(len(E)), k)
    j = np.concatenate([np.arange(n) for n in k])
    kk = k[rep]
    p0, p1 = Ve[E[rep, 0]], Ve[E[rep, 1]]
    s0 = p0 + (p1 - p0) * np.maximum(0.0, (j - 0.02) / kk)[:, None]
    s1 = p0 + (p1 - p0) * np.minimum(1.0, (j + 1.02) / kk)[:, None]
    # pieces only report hits strictly inside the original edge
    mid = 0.5 * (s0 + s1)
    ek = _hkey(np.floor(mid / cell).astype(np.int64))
    l = np.searchsorted(ks, ek, "left")
    r = np.searchsorted(ks, ek, "right")
    cnt = r - l
    out = []
    order = np.arange(len(rep))
    for c0 in range(0, len(order), 200000):
        sl = order[c0:c0 + 200000]
        c = cnt[sl]
        sg = np.repeat(sl, c)
        first = np.repeat(l[sl], c)
        within = np.arange(len(sg)) - np.repeat(np.cumsum(c) - c, c)
        tri = ts[first + within]
        if exclude_shared:
            e = E[rep[sg]]
            share = (T[tri] == e[:, 0:1]).any(1) | (T[tri] == e[:, 1:2]).any(1)
            sg, tri = sg[~share], tri[~share]
        if not len(sg):
            continue
        o_ = s0[sg]
        d_ = s1[sg] - o_
        h = _seg_tri(o_, d_, A[tri], B[tri], C[tri], eps)
        if h.any():
            # the hit point
            e1, e2 = B[tri[h]] - A[tri[h]], C[tri[h]] - A[tri[h]]
            nrm = np.cross(e1, e2)
            t = ((A[tri[h]] - o_[h]) * nrm).sum(1) / np.where(np.abs((d_[h] * nrm).sum(1)) > 1e-300, (d_[h] * nrm).sum(1), 1e-300)
            q = o_[h] + d_[h] * t[:, None]
            # strictly inside the original edge
            P0, P1 = Ve[E[rep[sg[h]], 0]], Ve[E[rep[sg[h]], 1]]
            L = np.linalg.norm(P1 - P0, axis=1)
            along = ((q - P0) * (P1 - P0)).sum(1) / np.maximum(L * L, 1e-300)
            ok = (along > eps) & (along < 1 - eps)
            out.append(q[ok])
    if not out:
        return np.zeros((0, 3))
    q = np.vstack(out)
    # pieces overlap by 2 %: merge duplicates
    return np.unique(np.round(q / 1e-7).astype(np.int64), axis=0) * 1e-7 if len(q) else q


def self_intersections(m: PolyMesh, max_report: int = 10) -> dict:
    """Edge/triangle crossings between non-adjacent elements of one mesh."""
    q = edge_tri_hits(m.verts, m.edges(), m.verts, m.triangles(), exclude_shared=True)
    return {"hits": int(len(q)), "examples": [[round(float(x), 4) for x in p] for p in q[:max_report]],
            "label": "measured (edge/triangle, non-adjacent)"}


def cross_hits(a: PolyMesh, b: PolyMesh) -> np.ndarray:
    """Crossing points between two meshes (edges of a vs triangles of b and vice versa)."""
    q1 = edge_tri_hits(a.verts, a.edges(), b.verts, b.triangles())
    q2 = edge_tri_hits(b.verts, b.edges(), a.verts, a.triangles())
    return np.vstack([q1, q2])


@op("validate.mesh", "V", "Full validation report for a mesh: topology, polygon quality, dihedral (sharp edges off declared creases), curvature noise and self-intersections.",
    params={"mesh": {"type": "mesh"}, "threshold_deg": {"type": "number", "min": 1, "max": 45, "default": 8.0},
            "check_self_intersections": {"type": "boolean", "default": True}},
    returns={"type": "object", "doc": "report dict; 'passed' is true when there are no non-manifold edges, needles, degenerate faces, inconsistent windings or self-intersections"})
def validate_mesh(mesh, threshold_deg=8.0, check_self_intersections=True):
    return report(mesh, threshold_deg, check_self_intersections)


def report(mesh: PolyMesh, threshold_deg: float = 8.0, self_x: bool = True) -> dict:
    top = topology(mesh)
    q = quality(mesh)
    dh = dihedral(mesh, threshold_deg)
    cn = curvature_noise(mesh)
    sx = self_intersections(mesh) if self_x else None
    passed = (top["non_manifold_edges"] == 0 and top["inconsistent_winding_edges"] == 0 and q["needles"] == 0 and q["degenerate"] == 0
              and (sx is None or sx["hits"] == 0))
    return {"topology": top, "quality": q, "dihedral": dh, "curvature": cn, "self_intersections": sx, "passed": bool(passed)}


def angle_weighted_normals(V: np.ndarray, T: np.ndarray) -> np.ndarray:
    """Vertex normals weighted by each triangle's corner angle (Blender's default smooth normals)."""
    n = np.zeros_like(V)
    fn = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-30)
    for k in range(3):
        a, b, c = T[:, k], T[:, (k + 1) % 3], T[:, (k + 2) % 3]
        e1, e2 = V[b] - V[a], V[c] - V[a]
        cosw = (e1 * e2).sum(1) / np.maximum(np.linalg.norm(e1, axis=1) * np.linalg.norm(e2, axis=1), 1e-30)
        np.add.at(n, a, fn * np.arccos(np.clip(cosw, -1, 1))[:, None])
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)


def shading_normal_error(m: PolyMesh, surface, outline_uv=None, band_m: float = 0.02) -> dict:
    """Angle between the mesh's smooth (angle-weighted) vertex normals and the exact surface normal
    at every vertex that lies on the surface (finite ``uv``). This is what a zebra render shows as
    stripe distortion on the surface part of a trimmed panel. Reported for all surface vertices and
    for those within ``band_m`` of the outline (the trim band). Measured, not a visual score."""
    from .trim import frame, local_metric, _dist_to_loop, _resample
    if m.uv is None:
        return {"available": False}
    ok = np.isfinite(m.uv).all(1)
    idx = np.where(ok)[0]
    # vertices on the surface border have one-sided normals: exclude them
    bd = set(i for e in m.boundary_edges() for i in e)
    idx = np.array([i for i in idx if i not in bd])
    vn = angle_weighted_normals(m.verts, m.triangles())
    _, _, _, ns = frame(surface, m.uv[idx])
    c = (vn[idx] * ns).sum(1)
    if np.median(c) < 0:
        c = -c
    ang = np.degrees(np.arccos(np.clip(c, -1, 1)))

    def st(a):
        return {"vertices": int(len(a)), "p50_deg": round(float(np.percentile(a, 50)), 4), "p95_deg": round(float(np.percentile(a, 95)), 4),
                "max_deg": round(float(a.max()), 4)} if len(a) else {"vertices": 0}
    # rim vertices: on the surface but shared with faces that are not (roll / wall): their smooth
    # normal is the shading transition across the G1 rim
    rimv = set()
    for f in m.faces:
        flags = [bool(ok[i]) for i in f]
        if any(flags) and not all(flags):
            rimv.update(i for i in f if ok[i])
    is_rim = np.array([i in rimv for i in idx])
    out = {"available": True, "surface": st(ang[~is_rim]), "rim": st(ang[is_rim]),
           "label": "measured: smooth (angle-weighted) vertex normal vs exact surface normal; rim = surface vertices shared with roll faces"}
    if outline_uv is not None:
        o = np.asarray(outline_uv, float)
        S = local_metric(surface, o.min(0), o.max(0))
        d = _dist_to_loop(m.uv[idx] * S, _resample(np.vstack([o, o[:1]]), 2000)[:-1] * S)
        out["trim_band"] = st(ang[(d < band_m) & ~is_rim])
        out["trim_band"]["band_m"] = band_m
    return out


def loop_regularity(points: np.ndarray) -> dict:
    """Spacing regularity of a closed vertex loop (e.g. a recess rim): ratio of longest to shortest
    edge and coefficient of variation of edge lengths. Irregular rim spacing is inherited by every
    roll and wall ring built from the rim."""
    e = np.linalg.norm(np.roll(points, -1, 0) - points, axis=1)
    r = np.maximum(e, np.roll(e, 1)) / np.maximum(np.minimum(e, np.roll(e, 1)), 1e-12)  # adjacent edge-length ratio
    return {"edges": int(len(e)), "min_m": round(float(e.min()), 6), "max_m": round(float(e.max()), 6),
            "max_over_min": round(float(e.max() / max(e.min(), 1e-12)), 3), "cv": round(float(e.std() / max(e.mean(), 1e-12)), 4),
            "adjacent_ratio_p95": round(float(np.percentile(r, 95)), 3), "adjacent_ratio_max": round(float(r.max()), 3),
            "note": "adjacent ratio measures abrupt spacing jumps (stair-induced); max/min also counts intended corner refinement"}
