"""Component interpenetration check (Phase 2B.2.1).

Every mesh edge of every component is tested against the triangles of every *other* component
(segment / triangle intersection, Moller-Trumbore, vectorised). A hit counts only when it lies
strictly inside the segment (``eps`` margins), so parts that merely touch end-on are not reported;
on the triangle the test is inclusive, because neighbouring panels often share sample stations and
a crossing can run exactly along a triangle edge. Coplanar contact (zero determinant) is ignored.

Candidate pairs come from a uniform spatial hash: triangles are registered in every cell their
bounding box (grown by half a cell) touches; edges longer than a cell are split into pieces, and
each piece is looked up only in the cell holding its midpoint. Pairs are joined in chunks so
memory stays bounded.

Some contacts are deliberate mountings (a wheel rim seated in its tyre, a light guide inside its
lamp housing). They are listed explicitly in :data:`INTENDED_CONTACT` with the reason; everything
else that intersects is reported as unintended. Nothing is hidden: intended pairs are reported
too, with their counts.
"""

from __future__ import annotations

import fnmatch
import math

import numpy as np

# (pattern A, pattern B, reason). Patterns match component names (fnmatch, either order).
INTENDED_CONTACT = [
    ("rim_*", "tyre_*", "rim bead seated inside the tyre (wheel package)"),
    ("brake_disc_*", "caliper_*", "caliper modelled straddling the disc (wheel package simplification)"),
    ("side_skirt_*", "sill_*", "skirt blade root bonded into the sill (embedded by design)"),
    ("side_skirt_*", "fender_front_*", "skirt blade root bonded into the sill line (embedded by design)"),
    ("side_skirt_*", "quarter_*", "skirt blade root bonded into the sill line (embedded by design)"),
    ("mirror_?", "door_?", "mirror arm root mounted into the door skin"),
    ("mirror_glass_*", "mirror_?", "mirror glass seated in the pod"),
    ("door_handle_*", "door_?", "flush handle seated in the door skin (handle pocket not modelled: logged)"),
    ("*_housing", "*_lens", "lens seated on the housing walls"),
    ("*_housing", "*_projectors", "projector bowls mounted through the housing floor"),
    ("*_housing", "*_drl", "light guide mounted in the housing"),
    ("*_housing", "*_light_guides", "light guide mounted in the housing"),
    ("grille_bezel", "grille_*", "grille mesh / slats mounted in the bezel"),
    ("intake_*_duct", "intake_*_mesh", "mesh mounted in the duct"),
    ("intake_*_duct", "intake_*_blades", "blades mounted between the duct walls"),
    ("exhaust_*_recess", "exhaust_*_tips", "tips pass through the recess floor (mounted)"),
    ("rear_diffuser", "diffuser_strakes", "strakes mounted on the diffuser ramp"),
    ("underbody_centre", "diffuser_strakes", "strakes mounted to the floor"),
]


def _unique_edges(faces) -> np.ndarray:
    e = set()
    for f in faces:
        n = len(f)
        for k in range(n):
            a, b = int(f[k]), int(f[(k + 1) % n])
            e.add((a, b) if a < b else (b, a))
    return np.array(sorted(e), int).reshape(-1, 2)


def _tris(faces) -> np.ndarray:
    t = []
    for f in faces:
        for k in range(1, len(f) - 1):
            t.append((f[0], f[k], f[k + 1]))
    return np.array(t, int).reshape(-1, 3)


def _seg_tri(o, d, a, b, c, eps):
    e1, e2 = b - a, c - a
    p = np.cross(d, e2)
    det = (e1 * p).sum(1)
    ok = np.abs(det) > 1e-14
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    tv = o - a
    u = (tv * p).sum(1) * inv
    q = np.cross(tv, e1)
    v = (d * q).sum(1) * inv
    t = (e2 * q).sum(1) * inv
    # Strict on the segment (an end touching a surface is contact, not penetration), inclusive on
    # the triangle: neighbouring panels often share sample stations, so a crossing can run
    # exactly along a triangle edge.
    tol = 1e-9
    return ok & (u >= -tol) & (v >= -tol) & (u + v <= 1 + tol) & (t > eps) & (t < 1 - eps)


def intended_reason(a: str, b: str):
    for pa, pb, why in INTENDED_CONTACT:
        if (fnmatch.fnmatch(a, pa) and fnmatch.fnmatch(b, pb)) or (fnmatch.fnmatch(a, pb) and fnmatch.fnmatch(b, pa)):
            return why
    return None


def _hit_record(s0, s1, e0, e1, a, b, c, seg_comp, tri_comp) -> dict:
    """Crossing point and local penetration depth of one segment/triangle hit. The depth is the
    shorter of the two parts of the crossing *mesh edge* measured along the pierced triangle's
    normal: how far that edge of one part pokes through the other part's surface."""
    n = np.cross(b - a, c - a)
    n = n / max(np.linalg.norm(n), 1e-30)
    d0, d1 = float((s0 - a) @ n), float((s1 - a) @ n)
    t = d0 / (d0 - d1) if d0 != d1 else 0.5
    x = s0 + (s1 - s0) * t
    depth = min(abs(float((e0 - a) @ n)), abs(float((e1 - a) @ n)))
    return {"p": x, "depth": depth, "seg_comp": seg_comp, "tri_comp": tri_comp}


def find_intersections(comps, cell: float = 0.03, eps: float = 1e-4, chunk: int = 2_000_000,
                       categories: set | None = None, contracts: list | None = None, record: bool = True,
                       return_hits: bool = False) -> dict:
    """Returns {"pairs": [{a, b, hits, intended, reason, example_m, max_depth_m, ...}],
    "unintended_pairs": n, ...}.

    Classification (Phase 2B.2.2): a pair is *intended* only when an interface contract
    (:mod:`foundry.automotive.interfaces`) covers it and every one of its hits lies inside the
    contract's region with a penetration depth within the contract's limit. A covered pair with any
    hit outside the region or deeper than allowed is reported as a contract violation (unintended),
    with the counts. ``contracts=None`` uses :data:`interfaces.CONTRACTS`."""
    from . import interfaces as IF
    contracts = IF.CONTRACTS if contracts is None else contracts
    comps = [c for c in comps if categories is None or c.category in categories]
    names = [c.name for c in comps]
    V, T, TO, S0, S1, SO, E0, E1 = [], [], [], [], [], [], [], []
    off = 0
    for ci, c in enumerate(comps):
        v = np.asarray(c.verts, float)
        V.append(v)
        tr = _tris(c.faces)
        T.append(tr + off)
        TO.append(np.full(len(tr), ci))
        ed = _unique_edges(c.faces)
        p0, p1 = v[ed[:, 0]], v[ed[:, 1]]
        L = np.linalg.norm(p1 - p0, axis=1)
        k = np.maximum(1, np.ceil(L / cell)).astype(int)
        # split long edges into pieces no longer than a cell
        rep = np.repeat(np.arange(len(ed)), k)
        j = np.concatenate([np.arange(n) for n in k]) if len(k) else np.zeros(0, int)
        kk = k[rep]
        # Interior piece boundaries overlap by 2 % of a piece so a crossing exactly at a split
        # point is not lost to the strict-interior test; the original end points keep it.
        a0 = p0[rep] + (p1[rep] - p0[rep]) * np.maximum(0.0, (j - 0.02) / kk)[:, None]
        a1 = p0[rep] + (p1[rep] - p0[rep]) * np.minimum(1.0, (j + 1.02) / kk)[:, None]
        S0.append(a0)
        S1.append(a1)
        SO.append(np.full(len(a0), ci))
        E0.append(p0[rep])
        E1.append(p1[rep])
        off += len(v)
    V = np.vstack(V)
    T = np.vstack(T)
    TO = np.concatenate(TO)
    S0, S1, SO = np.vstack(S0), np.vstack(S1), np.concatenate(SO)
    E0, E1 = np.vstack(E0), np.vstack(E1)
    A, B, C = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    lo = np.floor((np.minimum(np.minimum(A, B), C) - cell / 2) / cell).astype(np.int64)
    hi = np.floor((np.maximum(np.maximum(A, B), C) + cell / 2) / cell).astype(np.int64)

    def key(g):
        return (g[:, 0] + 100000) * 10_000_000_000 + (g[:, 1] + 100000) * 100000 + (g[:, 2] + 50000)

    reg_k, reg_t = [], []
    span = hi - lo + 1
    for dx in range(int(span[:, 0].max())):
        for dy in range(int(span[:, 1].max())):
            for dz in range(int(span[:, 2].max())):
                m = (dx < span[:, 0]) & (dy < span[:, 1]) & (dz < span[:, 2])
                idx = np.nonzero(m)[0]
                g = lo[idx] + np.array([dx, dy, dz])
                reg_k.append(key(g))
                reg_t.append(idx)
    reg_k = np.concatenate(reg_k)
    reg_t = np.concatenate(reg_t)
    order = np.argsort(reg_k, kind="stable")
    reg_k, reg_t = reg_k[order], reg_t[order]
    mid = (S0 + S1) / 2
    sk = key(np.floor(mid / cell).astype(np.int64))
    l_i = np.searchsorted(reg_k, sk, "left")
    r_i = np.searchsorted(reg_k, sk, "right")
    cnt = r_i - l_i
    hits = {}
    examples = {}
    hit_log: dict = {}
    s_idx = np.nonzero(cnt)[0]
    # chunk over segments so that the expanded pair arrays stay bounded
    csum = np.cumsum(cnt[s_idx])
    start = 0
    while start < len(s_idx):
        base = csum[start - 1] if start else 0
        end = int(np.searchsorted(csum, base + chunk, "right"))
        end = max(end, start + 1)
        seg = s_idx[start:end]
        n = cnt[seg]
        sg = np.repeat(seg, n)
        first = np.repeat(l_i[seg], n)
        within = np.arange(len(sg)) - np.repeat(np.cumsum(n) - n, n)
        tri = reg_t[first + within]
        m = SO[sg] != TO[tri]
        sg, tri = sg[m], tri[m]
        if len(sg):
            o, d = S0[sg], S1[sg] - S0[sg]
            h = _seg_tri(o, d, A[tri], B[tri], C[tri], eps)
            for s_, t_ in zip(sg[h], tri[h]):
                pa, pb = sorted((int(SO[s_]), int(TO[t_])))
                hits[(pa, pb)] = hits.get((pa, pb), 0) + 1
                if (pa, pb) not in examples:
                    examples[(pa, pb)] = [round(float(x), 3) for x in (S0[s_] + S1[s_]) / 2]
                if record:
                    hit_log.setdefault((pa, pb), []).append(_hit_record(S0[s_], S1[s_], E0[s_], E1[s_], A[t_], B[t_], C[t_],
                                                                         int(SO[s_]), int(TO[t_])))
        start = end
    pairs = []
    for (a, b), n in sorted(hits.items(), key=lambda kv: -kv[1]):
        log = hit_log.get((a, b), [])
        pts = np.array([h["p"] for h in log]).reshape(-1, 3)
        dep = np.array([h["depth"] for h in log])
        rec = {"a": names[a], "b": names[b], "hits": int(n), "example_m": examples[(a, b)],
               "max_depth_m": round(float(dep.max()), 5) if len(dep) else None,
               "hit_aabb_m": [np.round(pts.min(0), 4).tolist(), np.round(pts.max(0), 4).tolist()] if len(pts) else None}
        if return_hits:
            rec["_points"], rec["_depths"] = pts, dep
        verdict = IF.classify(names[a], names[b], pts, dep, contracts) if record else None
        if verdict is None:
            rec.update(intended=False, reason=None, contract=None)
        else:
            rec.update(verdict)
        pairs.append(rec)
    return {"components": len(comps), "segments_tested": int(len(S0)), "triangles": int(len(T)), "cell_m": cell,
            "pairs": pairs, "unintended_pairs": sum(1 for p in pairs if not p["intended"]),
            "intended_pairs": sum(1 for p in pairs if p["intended"]),
            "contract_violations": sum(1 for p in pairs if p.get("contract") and not p["intended"]),
            "classification": "interface contracts (foundry/automotive/interfaces.py): region + max penetration depth",
            "label": "measured (mesh segment/triangle tests)"}
