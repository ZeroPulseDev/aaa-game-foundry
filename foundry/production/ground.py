"""Ground / collision queries shared by IK foot placement, the character controller and the third-person camera.

Terrain spec (z up, metres):
  {"base": {"type": "plane", "z": 0.0, "slope": [dz/dx, dz/dy]}
         | {"type": "heightfield", "origin": [x0, y0], "cell_m": c, "heights": [[z at (x0 + i c, y0 + j c) for i] for j]},
   "boxes": [{"min": [x, y, z], "max": [x, y, z], "id"?}]}   (axis-aligned solids: steps, walls, crates)
"""
from __future__ import annotations

import math

from ..modeling.registry import OpError


def check_terrain(terrain):
    if not isinstance(terrain, dict):
        raise OpError("E_TERRAIN", "terrain must be an object", "pass {'base': {...}, 'boxes': [...]}")
    b = terrain.get("base", {"type": "plane", "z": 0.0})
    if b.get("type") not in ("plane", "heightfield"):
        raise OpError("E_TERRAIN", f"base type {b.get('type')!r}", "use 'plane' or 'heightfield'")
    if b["type"] == "heightfield":
        H = b.get("heights")
        if not H or len(H) < 2 or len(H[0]) < 2 or any(len(r) != len(H[0]) for r in H) or float(b.get("cell_m", 0)) <= 0:
            raise OpError("E_TERRAIN", "heightfield needs a rectangular heights grid of at least 2x2 and cell_m > 0", "pass heights[j][i] rows")
    for bx in terrain.get("boxes", []):
        if any(bx["max"][k] <= bx["min"][k] for k in range(3)):
            raise OpError("E_TERRAIN", f"box {bx.get('id', '?')} has non-positive extent", "max must exceed min on every axis")
    return terrain


def base_height(terrain, x, y):
    b = terrain.get("base", {"type": "plane", "z": 0.0})
    if b["type"] == "plane":
        s = b.get("slope", [0.0, 0.0])
        return float(b.get("z", 0.0)) + s[0] * x + s[1] * y
    H, c = b["heights"], float(b["cell_m"])
    x0, y0 = b.get("origin", [0.0, 0.0])
    fx = min(max((x - x0) / c, 0.0), len(H[0]) - 1.000001)
    fy = min(max((y - y0) / c, 0.0), len(H) - 1.000001)
    i, j = int(fx), int(fy)
    tx, ty = fx - i, fy - j
    z00, z10, z01, z11 = H[j][i], H[j][i + 1], H[j + 1][i], H[j + 1][i + 1]
    return (z00 * (1 - tx) + z10 * tx) * (1 - ty) + (z01 * (1 - tx) + z11 * tx) * ty


def base_normal(terrain, x, y):
    b = terrain.get("base", {"type": "plane", "z": 0.0})
    if b["type"] == "plane":
        gx, gy = b.get("slope", [0.0, 0.0])
    else:
        e = float(b["cell_m"]) * 0.5
        gx = (base_height(terrain, x + e, y) - base_height(terrain, x - e, y)) / (2 * e)
        gy = (base_height(terrain, x, y + e) - base_height(terrain, x, y - e)) / (2 * e)
    n = math.sqrt(gx * gx + gy * gy + 1.0)
    return [-gx / n, -gy / n, 1.0 / n]


def ground(terrain, x, y, z_ref=math.inf, max_rise=math.inf):
    """Highest walkable surface under (x, y) whose height is <= z_ref + max_rise; returns (z, normal, box_id)."""
    z, n, hit = base_height(terrain, x, y), None, None
    for bx in terrain.get("boxes", []):
        if bx["min"][0] <= x <= bx["max"][0] and bx["min"][1] <= y <= bx["max"][1]:
            top = bx["max"][2]
            if top > z and top <= z_ref + max_rise:
                z, hit = top, bx.get("id", "box")
    return z, ([0.0, 0.0, 1.0] if hit is not None else base_normal(terrain, x, y)), hit


def ray_boxes(terrain, o, d, max_t):
    """First hit of the ray o + t d (0 <= t <= max_t) against terrain boxes (slab test); returns (t, box_id) or (None, None)."""
    best, bid = None, None
    for bx in terrain.get("boxes", []):
        t0, t1 = 0.0, max_t
        ok = True
        for k in range(3):
            if abs(d[k]) < 1e-12:
                if o[k] < bx["min"][k] or o[k] > bx["max"][k]:
                    ok = False
                    break
            else:
                a = (bx["min"][k] - o[k]) / d[k]
                b = (bx["max"][k] - o[k]) / d[k]
                if a > b:
                    a, b = b, a
                t0, t1 = max(t0, a), min(t1, b)
                if t0 > t1:
                    ok = False
                    break
        if ok and (best is None or t0 < best):
            best, bid = t0, bx.get("id", "box")
    return best, bid
