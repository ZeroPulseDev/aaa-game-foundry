"""Recessed openings with real depth: entry roll, drafted walls, floor and layered inserts.

``recessed_opening`` takes an aperture surface (the patch of design surface inside the opening,
as vertices/faces plus its boundary loop) and builds:

* ``walls``: from the rim (pulled inward by ``rim_inset``) an entry roll of radius ``entry_radius``
  turning the surface into the opening, then walls drafted inward by ``draft`` per metre of depth
  down to ``depth``;
* ``floor``: the aperture surface offset to the floor depth and shrunk toward its centroid to meet
  the drafted wall (same topology as the aperture, so it is quad-structured);
* ``layer(offset)``: the aperture surface at any intermediate depth (lens, mesh, bezel layers).

The result is geometry, not an overlay: every layer has real depth behind the outer surface.
"""

from __future__ import annotations

import numpy as np

from ..curves import unit
from .contracts import require


def boundary_loop(faces) -> list[int]:
    nxt = {}
    cnt: dict = {}
    for f in faces:
        for k in range(len(f)):
            a, b = int(f[k]), int(f[(k + 1) % len(f)])
            cnt[(min(a, b), max(a, b))] = cnt.get((min(a, b), max(a, b)), 0) + 1
    for f in faces:
        for k in range(len(f)):
            a, b = int(f[k]), int(f[(k + 1) % len(f)])
            if cnt[(min(a, b), max(a, b))] == 1:
                nxt[a] = b
    require(nxt, "aperture has no boundary")
    loops, seen = [], set()
    for s in nxt:
        if s in seen:
            continue
        lp, c = [], s
        while c not in seen:
            seen.add(c)
            lp.append(c)
            c = nxt[c]
        loops.append(lp)
    return max(loops, key=len)


def _normals(v, faces):
    n = np.zeros_like(v)
    for f in faces:
        p = v[list(f)]
        fn = np.zeros(3)
        for k in range(len(p)):
            fn += np.cross(p[k], p[(k + 1) % len(p)])
        for i in f:
            n[i] += fn
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)


def recessed_opening(verts, faces, depth: float, entry_radius: float = 0.003, rim_inset: float = 0.0, draft: float = 0.15,
                     roll_segments: int = 3, wall_segments: int = 3, round_corners: bool = False) -> dict:
    """``round_corners`` (optional): take each rim vertex's inward direction from the rim tangent
    over an arc-length window of +/- the largest offset used (rim inset + entry radius + draft
    over the depth), instead of from its two neighbours. At a sharp rim corner the plain
    construction offsets the vertices next to the corner square to their own edges; once the
    offset exceeds their distance from the corner they overshoot each other and the inset loop
    folds (two floor vertices of the plate recess landed on the same point). The windowed
    direction turns gradually through the corner, so every offset loop rounds it with a radius of
    at least the offset and cannot fold."""
    v = np.asarray(verts, float)
    faces = [tuple(int(i) for i in f) for f in faces]
    require(depth > 0, "depth must be positive")
    require(entry_radius >= 0 and entry_radius < depth, "entry_radius must be in [0, depth)")
    require(0 <= draft < 1.0, "draft must be in [0, 1)")
    n = _normals(v, faces)
    lp = boundary_loop(faces)
    m = len(lp)
    c = v[lp].mean(0)
    rim = v[lp]
    rn = n[lp]
    inward = np.zeros_like(rim)
    for k in range(m):
        t = rim[(k + 1) % m] - rim[k - 1]
        inward[k] = unit(np.cross(rn[k], t))
    # Make sure "inward" points to the aperture centre.
    if np.mean(((c - rim) * inward).sum(1)) < 0:
        inward = -inward
    if round_corners:
        h = rim_inset + entry_radius + draft * (depth - entry_radius)
        seg = np.linalg.norm(np.roll(rim, -1, 0) - rim, axis=1)
        sl = np.concatenate([[0.0], np.cumsum(seg)])
        L = sl[-1]
        for k in range(m):
            p_plus = np.interp((sl[k] + h) % L, sl, np.vstack([rim, rim[:1]])[:, 0]), np.interp((sl[k] + h) % L, sl, np.vstack([rim, rim[:1]])[:, 1]),                 np.interp((sl[k] + h) % L, sl, np.vstack([rim, rim[:1]])[:, 2])
            p_minus = np.interp((sl[k] - h) % L, sl, np.vstack([rim, rim[:1]])[:, 0]), np.interp((sl[k] - h) % L, sl, np.vstack([rim, rim[:1]])[:, 1]),                 np.interp((sl[k] - h) % L, sl, np.vstack([rim, rim[:1]])[:, 2])
            t = np.array(p_plus) - np.array(p_minus)
            w = unit(np.cross(rn[k], t))
            inward[k] = w if np.dot(w, inward[k]) > 0 else -w
    base = rim + inward * rim_inset
    r = entry_radius

    def ring(d: float) -> np.ndarray:
        """Exact wall position at depth d: quarter-round entry for d < r, then the drafted wall."""
        if r > 0 and d <= r:
            a = np.arccos(np.clip(1 - d / r, -1, 1))
            return base + inward * (r * np.sin(a)) - rn * (r * (1 - np.cos(a)))
        return base + inward * (r + draft * (d - r)) - rn * d

    # Quarter-round entry: leaves the rim tangent to the surface (inward), ends pointing down -n.
    rings = [base + inward * (r * np.sin(a)) - rn * (r * (1 - np.cos(a))) for a in np.linspace(0, np.pi / 2, roll_segments + 1)]
    for k in range(1, wall_segments + 1):
        rings.append(ring(r + (depth - r) * k / wall_segments))
    W = np.vstack(rings)
    wf = []
    for i in range(len(rings) - 1):
        for k in range(m):
            a, b = i * m + k, i * m + (k + 1) % m
            wf.append((a, b, b + m, a + m))
    # Walls face the opening's centre (what a viewer looking into the opening sees).
    p0 = W[[wf[0][0], wf[0][1], wf[0][2]]]
    if np.dot(np.cross(p0[1] - p0[0], p0[2] - p0[0]), inward[0]) < 0:
        wf = [f[::-1] for f in wf]
    bnd = np.zeros(len(v), bool)
    bnd[lp] = True
    ed = set()
    for f in faces:
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            ed.add((min(a, b), max(a, b)))
    ed = np.array(sorted(ed), int)
    ei = np.concatenate([ed[:, 0], ed[:, 1]])
    ej = np.concatenate([ed[:, 1], ed[:, 0]])
    deg = np.bincount(ei, minlength=len(v)).astype(float)[:, None]

    def layer(offset: float, clearance: float = 0.0005, iters: int = 400):
        """Aperture surface at depth ``offset`` whose boundary lies exactly on the wall (pulled
        ``clearance`` inside it); interior vertices follow a harmonic (Laplace) blend of the
        boundary displacement, so long, thin or curved apertures keep their shape."""
        target = ring(offset) + inward * clearance
        D = np.zeros_like(v)
        D[lp] = target - (rim - rn * offset)
        for _ in range(iters):
            acc = np.zeros_like(D)
            np.add.at(acc, ei, D[ej])
            Dn = acc / np.maximum(deg, 1)
            Dn[bnd] = D[bnd]
            D = Dn
        return v - n * offset + D, faces

    floor_v, floor_f = layer(depth, 0.0)
    # Floor faces look out of the opening (toward the viewer): same winding as the aperture.
    return {"walls": (W, wf), "floor": (floor_v, floor_f), "layer": layer, "rim_loop": lp, "inward": inward,
            "depth": depth, "draft": draft}
