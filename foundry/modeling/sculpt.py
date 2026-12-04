"""Lane D: local sculpt brushes and the optional AI-candidate interface.

Brushes act on any :class:`PolyMesh` (a cage or an evaluated mesh) inside a spherical region with a
C2 falloff (1 - r^2)^3 and respect a tag mask, so sculpting stays local and auditable. Every brush
records its maximum displacement in ``meta['sculpt']``.

Sculpting a *cage* keeps the result editable and clean (the subdivision smooths the stroke);
sculpting an evaluated mesh is allowed for detail but the benchmark reports it separately.
"""

from __future__ import annotations

import numpy as np

from .mesh import PolyMesh
from .registry import OpError, op


def _weights(m: PolyMesh, center, radius, tags):
    d = np.linalg.norm(m.verts - np.asarray(center, float), axis=1)
    x = np.clip(d / radius, 0, 1)
    w = (1 - x * x) ** 3
    if tags:
        ok = np.zeros(len(m.verts), bool)
        for f, t in zip(m.faces, m.face_tags):
            if t in tags:
                ok[list(f)] = True
        w = w * ok
    bset = set(i for e in m.boundary_edges() for i in e)
    w[list(bset)] = 0.0
    return w


def _neighbours(m: PolyMesh):
    nb = [[] for _ in range(len(m.verts))]
    for a, b in m.edges():
        nb[a].append(b)
        nb[b].append(a)
    return nb


@op("sculpt.brush", "D", "Local sculpt stroke: draw (along normal), flatten (to the local plane), smooth (Laplacian) or pinch (towards the centre line), C2 falloff, tag-masked, boundary locked.",
    params={"mesh": {"type": "mesh"}, "kind": {"type": "enum", "enum": ["draw", "flatten", "smooth", "pinch"]},
            "center": {"type": "vec3"}, "radius": {"type": "number", "min": 1e-4, "max": 5.0},
            "strength": {"type": "number", "min": -0.2, "max": 0.2, "default": 0.005, "doc": "metres for draw; fraction 0..1 (abs) for flatten/smooth/pinch"},
            "tags": {"type": "list", "default": [], "doc": "only faces with these tags (empty = all)"},
            "iterations": {"type": "integer", "min": 1, "max": 50, "default": 1}},
    returns={"type": "mesh", "doc": "copy; meta.sculpt reports max displacement and affected vertices"},
    failure_modes=[{"code": "E_EMPTY", "when": "no vertex inside the brush", "hint": "move the centre onto the surface or increase the radius"}],
    examples=[{"op": "sculpt.brush", "args": {"mesh": "$cage", "kind": "draw", "center": [0.5, 0.9, 0.6], "radius": 0.15, "strength": 0.004}}])
def brush(mesh, kind, center, radius, strength=0.005, tags=(), iterations=1):
    m = mesh.copy()
    w = _weights(m, center, radius, set(tags))
    if not np.any(w > 0):
        raise OpError("E_EMPTY", "no vertex inside the brush")
    v0 = m.verts.copy()
    nb = _neighbours(m) if kind in ("smooth", "flatten") else None
    for _ in range(iterations):
        vn = m.vertex_normals()
        if kind == "draw":
            m.verts = m.verts + vn * (w * strength / iterations)[:, None]
        elif kind == "smooth":
            lap = np.array([m.verts[n].mean(0) if n else m.verts[i] for i, n in enumerate(nb)]) - m.verts
            m.verts = m.verts + lap * (w * abs(strength))[:, None]
        elif kind == "flatten":
            sel = w > 0
            c = (m.verts[sel] * w[sel, None]).sum(0) / w[sel].sum()
            n = (vn[sel] * w[sel, None]).sum(0)
            n /= np.linalg.norm(n)
            dist = (m.verts - c) @ n
            m.verts = m.verts - np.outer(dist * w * abs(strength), n)
        elif kind == "pinch":
            c = np.asarray(center, float)
            m.verts = m.verts + (c - m.verts) * (w * abs(strength) * 0.5)[:, None]
    disp = np.linalg.norm(m.verts - v0, axis=1)
    m.meta.setdefault("sculpt", []).append({"kind": kind, "max_disp_m": round(float(disp.max()), 6), "affected": int(np.sum(disp > 1e-7))})
    return m
