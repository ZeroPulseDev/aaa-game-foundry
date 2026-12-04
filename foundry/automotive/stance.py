"""Stance and wheel-fitment validation (Phase 2B.2.1), computed from the generated meshes.

* Tyre envelope: points on the tread and shoulders of each tyre (outer radius, width, a
  shoulder radius), placed at the wheel centre.
* Cases: front wheels steered to +-lock (rotation about a vertical axis through the wheel centre:
  a simplification of the real kingpin geometry, stated in the report) at rest and in bump; rear
  wheels in bump. Bump travel comes from ``spec.suspension``.
* Clearance: exact point-to-triangle distance from every envelope point to nearby triangles of
  the body panels, bumpers and wheel-arch liners (a spatial hash finds the candidates).
* Fender coverage: at the arch crown and +-30 degrees, the arch-lip y minus the tyre's outer
  face y (positive = the lip covers the tyre in plan view).
* Ground clearance, approach and departure angles from the lowest body/aero points.

Every number is measured; pass/fail thresholds are listed with the result.
"""

from __future__ import annotations

import math
from collections import defaultdict

import numpy as np


def _tri_dist(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Distance from points p (n, 3) to triangles (a, b, c) (n, 3) each (Ericson's closest point)."""
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = (ab * ap).sum(1), (ac * ap).sum(1)
    bp = p - b
    d3, d4 = (ab * bp).sum(1), (ac * bp).sum(1)
    cp = p - c
    d5, d6 = (ab * cp).sum(1), (ac * cp).sum(1)
    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2
    den = np.maximum(va + vb + vc, 1e-30)
    v = vb / den
    w = vc / den
    q = a + ab * v[:, None] + ac * w[:, None]  # interior
    # Regions (vertex / edge) override the interior solution.
    m = (d1 <= 0) & (d2 <= 0)
    q[m] = a[m]
    m2 = (d3 >= 0) & (d4 <= d3)
    q[m2] = b[m2]
    m3 = (d6 >= 0) & (d5 <= d6)
    q[m3] = c[m3]
    m4 = (vc <= 0) & (d1 >= 0) & (d3 <= 0) & ~(m | m2 | m3)
    t = d1 / np.maximum(d1 - d3, 1e-30)
    q[m4] = (a + ab * t[:, None])[m4]
    m5 = (vb <= 0) & (d2 >= 0) & (d6 <= 0) & ~(m | m2 | m3 | m4)
    t = d2 / np.maximum(d2 - d6, 1e-30)
    q[m5] = (a + ac * t[:, None])[m5]
    m6 = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0) & ~(m | m2 | m3 | m4 | m5)
    t = (d4 - d3) / np.maximum((d4 - d3) + (d5 - d6), 1e-30)
    q[m6] = (b + (c - b) * t[:, None])[m6]
    return np.linalg.norm(p - q, axis=1)


class TriIndex:
    def __init__(self, comps, cell: float = 0.06):
        tris = []
        names = []
        for c in comps:
            v = np.asarray(c.verts, float)
            for f in c.faces:
                for k in range(1, len(f) - 1):
                    tris.append((v[f[0]], v[f[k]], v[f[k + 1]]))
                    names.append(c.name)
        self.T = np.array(tris)  # (m, 3, 3)
        self.names = np.array(names)
        self.cell = cell
        self.grid = defaultdict(list)
        lo = self.T.min(1)
        hi = self.T.max(1)
        for i, (l, h) in enumerate(zip(lo, hi)):
            for gx in range(int(math.floor(l[0] / cell)), int(math.floor(h[0] / cell)) + 1):
                for gy in range(int(math.floor(l[1] / cell)), int(math.floor(h[1] / cell)) + 1):
                    for gz in range(int(math.floor(l[2] / cell)), int(math.floor(h[2] / cell)) + 1):
                        self.grid[(gx, gy, gz)].append(i)

    def nearest(self, pts: np.ndarray, radius: float = 0.12):
        """Per point: (distance, triangle owner) within ``radius`` (inf if none)."""
        out_d = np.full(len(pts), np.inf)
        out_n = np.array([""] * len(pts), dtype=object)
        r = int(math.ceil(radius / self.cell))
        for i, p in enumerate(pts):
            g = np.floor(p / self.cell).astype(int)
            cand = set()
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    for dz in range(-r, r + 1):
                        cand.update(self.grid.get((g[0] + dx, g[1] + dy, g[2] + dz), ()))
            if not cand:
                continue
            idx = np.fromiter(cand, int)
            T = self.T[idx]
            d = _tri_dist(np.repeat(p[None], len(idx), 0), T[:, 0], T[:, 1], T[:, 2])
            k = int(np.argmin(d))
            out_d[i], out_n[i] = d[k], self.names[idx[k]]
        return out_d, out_n


def tyre_envelope(radius: float, width: float, shoulder: float = 0.03, n_theta: int = 96, n_w: int = 7) -> np.ndarray:
    """Tread and shoulder points in wheel coordinates (x forward, y outward, z up)."""
    th = np.linspace(0, 2 * np.pi, n_theta, endpoint=False)
    ys = np.linspace(-width / 2, width / 2, n_w)
    pts = []
    for y in ys:
        e = max(0.0, abs(y) - (width / 2 - shoulder))
        r = radius - (shoulder - math.sqrt(max(shoulder ** 2 - e ** 2, 0.0)))
        pts.append(np.stack([r * np.cos(th), np.full_like(th, y), r * np.sin(th)], 1))
    return np.vstack(pts)


def evaluate(spec, comps) -> dict:
    sus = spec.data.get("suspension", {"front_bump": 0.06, "rear_bump": 0.07, "steer_lock_deg": 33, "min_clearance": 0.010})
    obstacle_cats = {"body_panel", "trim", "liner"}
    obst = [c for c in comps if c.category in obstacle_cats]
    idx = TriIndex(obst)
    res = {"assumptions": {"steer_axis": "vertical through the wheel centre (kingpin offset and caster ignored)",
                           "bump_m": {"front": sus["front_bump"], "rear": sus["rear_bump"]}, "steer_lock_deg": sus["steer_lock_deg"],
                           "min_clearance_m": sus["min_clearance"], "obstacles": sorted(obstacle_cats)}, "cases": [], "label": "measured"}
    worst = np.inf
    for name, c in spec.wheel_centres().items():
        if name[1] != "L":
            continue  # mirror symmetric: the left side represents both
        front = name[0] == "F"
        tire = spec.tire_f if front else spec.tire_r
        env = tyre_envelope(tire.radius, tire.width)
        steers = [-sus["steer_lock_deg"], 0.0, sus["steer_lock_deg"]] if front else [0.0]
        bumps = [0.0, sus["front_bump" if front else "rear_bump"]]
        for st in steers:
            a = math.radians(st)
            R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
            for bz in bumps:
                if st != 0 and bz != 0 and abs(st) > 0:
                    pass
                p = env @ R.T + c + np.array([0, 0, bz])
                p = p[p[:, 2] > 0.02]  # ignore the contact patch region against the ground
                d, who = idx.nearest(p)
                k = int(np.argmin(d))
                case = {"wheel": name, "steer_deg": st, "bump_m": bz, "min_clearance_m": round(float(d[k]), 4),
                        "closest_component": str(who[k]), "at_m": [round(float(x), 3) for x in p[k]],
                        "pass": bool(d[k] >= sus["min_clearance"])}
                res["cases"].append(case)
                worst = min(worst, float(d[k]))
    res["min_clearance_m"] = round(worst, 4)
    res["all_pass"] = all(cs["pass"] for cs in res["cases"])
    # Fender coverage at the arch crown and +-30 degrees (plan view).
    cov = []
    for front in (True, False):
        cx, cz, R_ = spec.arch(front)
        tire = spec.tire_f if front else spec.tire_r
        y_out = spec.pk["track_front" if front else "track_rear"] / 2 + tire.width / 2
        panels = [c for c in comps if c.category == "body_panel" and c.name.endswith("_L")]
        allv = np.vstack([c.verts for c in panels])
        for deg in (60, 90, 120):
            x = cx + R_ * math.cos(math.radians(deg))
            z = cz + R_ * math.sin(math.radians(deg))
            near = allv[(np.abs(allv[:, 0] - x) < 0.02) & (np.abs(allv[:, 2] - z) < 0.04)]
            lip_y = float(near[:, 1].max()) if len(near) else float("nan")
            cov.append({"arch": "front" if front else "rear", "angle_deg": deg, "lip_y_m": round(lip_y, 4), "tyre_outer_y_m": round(y_out, 4),
                        "coverage_m": round(lip_y - y_out, 4)})
    res["fender_coverage"] = cov
    # Ground clearance and angles.
    low = [c for c in comps if c.category in ("body_panel", "trim", "aero", "underbody", "exhaust")]
    allv = np.vstack([c.verts for c in low])
    gc = float(allv[:, 2].min())
    fa, ra = spec.pk["front_axle_x"], spec.pk["rear_axle_x"]
    fr = allv[allv[:, 0] > fa]
    rr = allv[allv[:, 0] < ra]
    tf, tr = spec.tire_f.radius - spec.data["tires"]["static_deflection"], spec.tire_r.radius - spec.data["tires"]["static_deflection"]
    approach = min(math.degrees(math.atan2(p[2], p[0] - fa + 1e-9)) for p in fr[::7]) if len(fr) else None
    departure = min(math.degrees(math.atan2(p[2], ra - p[0] + 1e-9)) for p in rr[::7]) if len(rr) else None
    res["ground"] = {"min_body_z_m": round(gc, 4), "spec_ground_clearance_m": spec.pk["ground_clearance"],
                     "approach_deg_from_axle": round(approach, 1) if approach else None,
                     "departure_deg_from_axle": round(departure, 1) if departure else None,
                     "note": "angles measured from the axle line at ground level (contact-patch approximation)",
                     "static_loaded_radius_m": {"front": round(tf, 4), "rear": round(tr, 4)}}
    return res
