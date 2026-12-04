"""Boundary continuity diagnostics (G0/G1/G2) and crease classification.

Two complementary tools:

* :func:`boundary_continuity` measures, at samples along a boundary shared by two parametric
  surfaces A and B (or the same surface on either side of a parameter-space line), the positional
  gap (G0), the angle between the one-sided normals (G1) and the jump in normal curvature across
  the boundary (G2), all from one-sided finite differences, so a crease on the line is seen.
* :func:`classify_sharp_edges` takes a mesh with per-vertex surface parameters, finds every
  interior edge whose dihedral exceeds ``sharp_deg`` and labels it *intended* when both vertices
  lie within ``tol`` (parameter units) of a declared feature line, otherwise *defect candidate*.
  This is how a deliberate character line is told apart from an unintended discontinuity: a
  crease counts only if it was declared, and a declared line that is not actually sharp is
  reported too (``declared_but_smooth``) so a feature that failed to form is visible.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Callable

import numpy as np

from .contracts import require

Surface = Callable[[np.ndarray, np.ndarray], np.ndarray]


def _unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-30)


def boundary_continuity(Fa: Surface, uva: np.ndarray, da: np.ndarray, Fb: Surface, uvb: np.ndarray, db: np.ndarray,
                        h: float = 2e-3) -> dict:
    """``uva``/``uvb``: (n, 2) matching boundary samples on A and B; ``da``/``db``: (2,) or (n, 2)
    parameter directions pointing *into* A and *into* B respectively."""
    uva, uvb = np.asarray(uva, float), np.asarray(uvb, float)
    require(uva.shape == uvb.shape and uva.ndim == 2 and uva.shape[1] == 2 and len(uva) >= 3, "need matching (n >= 3, 2) samples")
    require(h > 0, "h must be positive")
    da = np.broadcast_to(np.asarray(da, float), uva.shape)
    db = np.broadcast_to(np.asarray(db, float), uvb.shape)
    pa = Fa(uva[:, 0], uva[:, 1])
    pb = Fb(uvb[:, 0], uvb[:, 1])
    g0 = np.linalg.norm(pa - pb, axis=1)
    t = np.gradient(pa, axis=0)
    a1 = Fa(uva[:, 0] + h * da[:, 0], uva[:, 1] + h * da[:, 1])
    a2 = Fa(uva[:, 0] + 2 * h * da[:, 0], uva[:, 1] + 2 * h * da[:, 1])
    b1 = Fb(uvb[:, 0] + h * db[:, 0], uvb[:, 1] + h * db[:, 1])
    b2 = Fb(uvb[:, 0] + 2 * h * db[:, 0], uvb[:, 1] + 2 * h * db[:, 1])
    # One-sided cross tangents (second-order): (-3 p0 + 4 p1 - p2) / 2.
    ca = (-3 * pa + 4 * a1 - a2) / 2
    cb = (-3 * pb + 4 * b1 - b2) / 2
    na = _unit(np.cross(t, ca))
    nb = _unit(np.cross(t, -cb))  # B's cross tangent points away from A: flip to compare
    g1 = np.degrees(np.arccos(np.clip((na * nb).sum(1), -1, 1)))
    # Normal curvature across the boundary from the one-sided second difference.
    ka = ((pa - 2 * a1 + a2) * na).sum(1) / np.maximum((ca * ca).sum(1), 1e-30)
    kb = ((pb - 2 * b1 + b2) * nb).sum(1) / np.maximum((cb * cb).sum(1), 1e-30)
    g2 = np.abs(ka - kb)
    return {"samples": int(len(uva)), "g0_max": float(g0.max()), "g1_max_deg": float(g1.max()),
            "g1_mean_deg": float(g1.mean()), "g2_max": float(g2.max()), "g2_mean": float(g2.mean()),
            "g1_profile_deg": g1}


def line_continuity(F: Surface, line_uv: np.ndarray, across: np.ndarray, h: float = 2e-3) -> dict:
    """Continuity of one surface across a parameter-space line (e.g. a declared crease)."""
    line_uv = np.asarray(line_uv, float)
    across = np.asarray(across, float)
    return boundary_continuity(F, line_uv, across, F, line_uv, -across, h)


def grade(report: dict, g0_tol: float = 1e-5, g1_tol_deg: float = 1.0, g2_tol: float = 2.0) -> str:
    """Highest continuity met: 'G2', 'G1', 'G0' or 'broken'."""
    if report["g0_max"] > g0_tol:
        return "broken"
    if report["g1_max_deg"] > g1_tol_deg:
        return "G0"
    if report["g2_max"] > g2_tol:
        return "G1"
    return "G2"


def _seg_dist(p: np.ndarray, poly: np.ndarray) -> np.ndarray:
    """Distance from points p (n, 2) to a polyline (m, 2)."""
    best = np.full(len(p), np.inf)
    for a, b in zip(poly[:-1], poly[1:]):
        e = b - a
        L2 = max(float(e @ e), 1e-30)
        t = np.clip(((p - a) @ e) / L2, 0, 1)
        q = a + t[:, None] * e
        best = np.minimum(best, np.linalg.norm(p - q, axis=1))
    return best


def classify_sharp_edges(verts: np.ndarray, faces, uv: np.ndarray, feature_lines: list[dict], tol: float = 0.012,
                         sharp_deg: float = 8.0) -> dict:
    """``feature_lines``: [{"name": str, "path": [(u, v), ...]}] in the same parameter space as
    ``uv``. Returns counts, worst defects and per-line coverage."""
    require(sharp_deg > 0, "sharp_deg must be positive")
    v = np.asarray(verts, float)
    uv = np.asarray(uv, float)
    faces = [tuple(int(i) for i in f) for f in faces]
    fn = np.zeros((len(faces), 3))
    for i, f in enumerate(faces):
        p = v[list(f)]
        n = np.zeros(3)
        for k in range(len(p)):
            n += np.cross(p[k], p[(k + 1) % len(p)])
        fn[i] = n / max(np.linalg.norm(n), 1e-30)
    ef = defaultdict(list)
    for fi, f in enumerate(faces):
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            ef[(min(a, b), max(a, b))].append(fi)
    lines = [(ln["name"], np.asarray(ln["path"], float)) for ln in feature_lines]
    near = {name: _seg_dist(uv, poly) < tol for name, poly in lines}
    out = {"interior_edges": 0, "sharp": 0, "intended": defaultdict(int), "defect_candidates": 0, "defects": [],
           "max_dihedral_deg": 0.0, "max_defect_deg": 0.0}
    line_edges = defaultdict(list)
    for (a, b), fs in ef.items():
        if len(fs) != 2:
            continue
        out["interior_edges"] += 1
        d = math.degrees(math.acos(float(np.clip(fn[fs[0]] @ fn[fs[1]], -1, 1))))
        out["max_dihedral_deg"] = max(out["max_dihedral_deg"], d)
        on = [name for name, _ in lines if near[name][a] and near[name][b]]
        for name in on:
            line_edges[name].append(d)
        if d <= sharp_deg:
            continue
        out["sharp"] += 1
        if on:
            out["intended"][on[0]] += 1
        else:
            out["defect_candidates"] += 1
            out["max_defect_deg"] = max(out["max_defect_deg"], d)
            out["defects"].append({"angle_deg": round(d, 2), "at": [round(float(x), 4) for x in (v[a] + v[b]) / 2]})
    out["defects"].sort(key=lambda w: -w["angle_deg"])
    out["defects"] = out["defects"][:10]
    out["intended"] = dict(out["intended"])
    out["lines"] = {}
    for name, _ in lines:
        ds = line_edges.get(name, [])
        out["lines"][name] = {"edges_on_line": len(ds), "max_deg": round(max(ds), 2) if ds else 0.0,
                              "declared_but_smooth": bool(ds) and max(ds) <= sharp_deg}
    out["max_dihedral_deg"] = round(out["max_dihedral_deg"], 2)
    out["max_defect_deg"] = round(out["max_defect_deg"], 2)
    return out
