"""Local mesh refinement and feature-aligned topology on patch layouts.

* ``curvature_weights`` / ``Edge.adapt``: edge sampling in arc length weighted by
  (1 + strength * curvature * L), so samples gather where an edge bends (arch lips, creases)
  without changing the segment count elsewhere.
* ``refine_patches``: lower the target edge length of named patches only (local refinement);
  edge-count balancing then propagates the change only along the patch strips that must conform.
* ``feature_aligned_strips``: cover a parameter rectangle with strips bounded by feature curves
  v = f_i(u). Each feature curve becomes a layout edge, so the mesh has a vertex row exactly on
  it: creases are represented by mesh lines, not smeared across faces.
"""

from __future__ import annotations

from typing import Callable

import numpy as np

from ..layout import Layout
from .contracts import require


def curvature_weights(p: np.ndarray, strength: float, length_scale: float | None = None) -> np.ndarray:
    """Per-segment weights for a dense 3-D polyline: 1 + strength * |turning angle| / ds * L."""
    d = np.diff(p, axis=0)
    ds = np.linalg.norm(d, axis=1)
    L = length_scale or max(ds.sum(), 1e-9)
    t = d / np.maximum(ds[:, None], 1e-30)
    turn = np.zeros(len(ds))
    if len(ds) > 1:
        ang = np.arccos(np.clip((t[1:] * t[:-1]).sum(1), -1, 1))
        turn[1:] += ang / 2
        turn[:-1] += ang / 2
    kappa = turn / np.maximum(ds, 1e-30)
    # Smooth the weights a little so single-sample spikes do not starve neighbours.
    k = np.convolve(kappa, np.ones(5) / 5, mode="same")
    return 1.0 + strength * k * min(L, 0.5)


def set_adaptive(layout: Layout, edge_keys: list[tuple[str, str]], strength: float) -> None:
    """Turn on curvature-adaptive sampling for the given edges (same segment counts)."""
    require(strength >= 0, "strength must be >= 0")
    for a, b in edge_keys:
        layout._get(a, b)[0].adapt = strength


def refine_patches(layout: Layout, names: list[str], factor: float) -> None:
    require(0 < factor <= 1, "refinement factor must be in (0, 1]")
    found = 0
    for p in layout.patches:
        if p.name in names:
            p.target *= factor
            found += 1
    require(found == len(set(names)), f"unknown patches in {names}")


def feature_aligned_strips(layout: Layout, prefix: str, u0: float, u1: float, curves: list[Callable[[np.ndarray], np.ndarray]],
                           label: str | list[str], target: float | list[float] = 0.012, n_curve: int = 80,
                           tags: dict | None = None) -> list[str]:
    """``curves`` are v = f(u) functions ordered bottom to top (first and last are the domain
    boundaries). Returns the patch names. ``label``/``target`` may be per strip."""
    require(u1 > u0, "u1 must exceed u0")
    require(len(curves) >= 2, "need at least the bottom and top boundary curves")
    uu = np.linspace(u0, u1, n_curve)
    vals = [np.asarray(f(uu), float) for f in curves]
    for a, b in zip(vals[:-1], vals[1:]):
        require(np.all(b > a), "feature curves must be strictly ordered (no crossings) over [u0, u1]")
    names = []
    for k, f in enumerate(vals):
        layout.point(f"{prefix}L{k}", u0, float(f[0]))
        layout.point(f"{prefix}R{k}", u1, float(f[-1]))
        layout.edge(f"{prefix}L{k}", f"{prefix}R{k}", np.stack([uu, f], 1))
    for k in range(len(vals) - 1):
        lab = label[k] if isinstance(label, list) else label
        tg = target[k] if isinstance(target, list) else target
        nm = f"{prefix}strip{k}"
        layout.patch(nm, [f"{prefix}L{k}", f"{prefix}R{k}"], [f"{prefix}R{k}", f"{prefix}R{k + 1}"],
                     [f"{prefix}L{k + 1}", f"{prefix}R{k + 1}"], [f"{prefix}L{k}", f"{prefix}L{k + 1}"], lab, tg)
        names.append(nm)
    if tags:
        for (a, b), tag in tags.items():
            layout._get(f"{prefix}{a}", f"{prefix}{b}")[0].tag = tag
    return names


def feature_grid(layout: Layout, prefix: str, us: list[float], rows: list, label: str, voids: dict | None = None,
                 target: float = 0.012, tags: dict | None = None, n_curve: int = 120) -> dict:
    """Tensor grid of patches whose columns are straight lines u = us[i] and whose rows are curves
    v = rows[j](u) (a float is a constant row). Feature lines placed as rows (or as columns) are
    therefore mesh lines. ``voids[(i, j)] = "void:<id>"`` turns cell (column i, row j) into an
    opening. ``tags`` gives what lies beyond each outer side ("bottom", "top", "left", "right").
    Returns {"cells": {(i, j): patch name}, "rows": sampled rows}."""
    voids = voids or {}
    us = [float(u) for u in us]
    require(len(us) >= 2 and all(b > a for a, b in zip(us[:-1], us[1:])), "us must be increasing")
    require(len(rows) >= 2, "need at least two rows")
    fns = [(lambda c: (lambda u: np.full_like(np.asarray(u, float), c)))(float(r)) if np.isscalar(r) else r for r in rows]
    for k in voids:
        require(0 <= k[0] < len(us) - 1 and 0 <= k[1] < len(rows) - 1, f"void cell {k} outside the grid")
    name = lambda i, j: f"{prefix}{i}_{j}"  # noqa: E731
    sampled = []
    for j, f in enumerate(fns):
        uu = np.linspace(us[0], us[-1], n_curve)
        sampled.append((uu, np.asarray(f(uu), float)))
    for j in range(len(fns) - 1):
        require(np.all(sampled[j + 1][1] > sampled[j][1]), f"rows {j} and {j + 1} cross or touch")
    for i, u in enumerate(us):
        for j, f in enumerate(fns):
            layout.point(name(i, j), u, float(f(np.array([u]))[0]))
    for j, f in enumerate(fns):
        for i in range(len(us) - 1):
            seg = np.linspace(us[i], us[i + 1], max(8, n_curve // (len(us) - 1)))
            layout.edge(name(i, j), name(i + 1, j), np.stack([seg, np.asarray(f(seg), float)], 1))
    cells = {}
    for i in range(len(us) - 1):
        for j in range(len(fns) - 1):
            nm = f"{prefix}c{i}_{j}"
            layout.patch(nm, [name(i, j), name(i + 1, j)], [name(i + 1, j), name(i + 1, j + 1)],
                         [name(i, j + 1), name(i + 1, j + 1)], [name(i, j), name(i, j + 1)], voids.get((i, j), label), target)
            cells[(i, j)] = nm
    tags = tags or {}
    nI, nJ = len(us) - 1, len(fns) - 1
    for i in range(nI):
        layout._get(name(i, 0), name(i + 1, 0))[0].tag = tags.get("bottom", "")
        layout._get(name(i, nJ), name(i + 1, nJ))[0].tag = tags.get("top", "")
    for j in range(nJ):
        layout._get(name(0, j), name(0, j + 1))[0].tag = tags.get("left", "")
        layout._get(name(nI, j), name(nI, j + 1))[0].tag = tags.get("right", "")
    return {"cells": cells, "rows": sampled}
