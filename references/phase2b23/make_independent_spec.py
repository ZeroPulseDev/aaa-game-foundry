"""Author the Phase 2B.2.3 independent benchmark specification.

Four ORIGINAL designs, each defined by an analytic design function written for this benchmark
(no lane, library or previous-benchmark geometry is imported or consulted; this script uses only
numpy). The function is the designer's intent; the specification publishes from it:

* construction curves  - the section curves and landmark curves a builder may use;
* validation curves    - held-out sections and feature lines at OTHER stations, used only to
                         measure reference deviation (never given to a builder);
* dimensions, features (opening outlines in the design domain and in 3D), creases, an edit,
  prospective interface contracts (authored before any construction), cameras and two variants
  per component (dimensional and feature-layout), each regenerated from changed parameters.

Run:  python references/phase2b23/make_independent_spec.py
"""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent / "independent_benchmark_spec.json"


def smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def r6(a):
    return np.round(np.asarray(a, float), 6).tolist()


def rounded_poly_2d(corners, radii, per=10, max_step=0.005, arc_step=0.001):
    """Closed polyline through the corners of a polygon (metric 2D) with per-corner fillet radii."""
    P = np.asarray(corners, float)
    n = len(P)
    out = []
    for i in range(n):
        a, b, c = P[i - 1], P[i], P[(i + 1) % n]
        r = radii[i] if not np.isscalar(radii) else radii
        if r <= 0:
            out.append(b)
            continue
        d1, d2 = (a - b) / np.linalg.norm(a - b), (c - b) / np.linalg.norm(c - b)
        ang = math.acos(np.clip(d1 @ d2, -1, 1))
        tl = r / math.tan(ang / 2)
        bis = (d1 + d2) / np.linalg.norm(d1 + d2)
        cen = b + bis * (r / math.sin(ang / 2))
        p1, p2 = b + d1 * tl, b + d2 * tl
        a1, a2 = math.atan2(*(p1 - cen)[::-1]), math.atan2(*(p2 - cen)[::-1])
        da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        nk = max(per, int(math.ceil(abs(da) * r / arc_step)))  # fillets sampled at <= arc_step: no facet corners
        for k in range(nk + 1):
            th = a1 + da * k / nk
            out.append(cen + r * np.array([math.cos(th), math.sin(th)]))
    # straight runs are sampled densely too: the 3D outline is the design function evaluated at
    # every 2D point, and a long straight 2D edge is curved on a curved panel (a chord would cut in)
    out = np.array(out)
    dense = []
    for i in range(len(out)):
        a, b = out[i], out[(i + 1) % len(out)]
        k = max(1, int(math.ceil(np.linalg.norm(b - a) / max_step)))
        dense += [a + (b - a) * j / k for j in range(k)]
    return np.array(dense)


def spline_closed_2d(pts, n=120):
    """Periodic centripetal Catmull-Rom through 2D points."""
    P = np.asarray(pts, float)
    m = len(P)
    out = []
    for i in range(m):
        p0, p1, p2, p3 = P[i - 1], P[i], P[(i + 1) % m], P[(i + 2) % m]
        t0 = 0.0
        t1 = t0 + np.linalg.norm(p1 - p0) ** 0.5
        t2 = t1 + np.linalg.norm(p2 - p1) ** 0.5
        t3 = t2 + np.linalg.norm(p3 - p2) ** 0.5
        for t in np.linspace(t1, t2, n // m, endpoint=False):
            a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
            a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
            a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
            b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
            b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
            out.append((t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2)
    return np.array(out)


# ============================================================================ A: fender + aero vent
FENDER = {"length": 1.0, "arch_x": 0.42, "arch_z": 0.33, "arch_r": 0.37, "z_top": 0.86, "y0": 0.86, "crown": 0.35, "crown_z": 0.60,
          "haunch": 0.028, "haunch_x": 0.45, "haunch_z": 0.66, "front_wrap": 0.06,
          "vents": [{"name": "vent", "center": [0.855, 0.60], "size": [0.15, 0.05], "slant_deg": 18.0, "radii": [0.012, 0.02, 0.02, 0.012],
                     "depth": 0.018, "depth_end": 0.030, "draft_deg": 6.0, "entry_radius": 0.004}]}


def y_side(x, z, p):
    """Shared body-side surface (fender and door): vertical crown only."""
    return p["y0"] - p["crown"] * (z - p["crown_z"]) ** 2


def fender_y(x, z, p):
    L = p["length"]
    w = 1.0 - smooth((x - 0.85 * L) / (0.15 * L))  # local features vanish at the rear shut line (flush with the door)
    y = y_side(x, z, p) - p["front_wrap"] * (1 - np.clip(x / L, 0, 1)) ** 3
    y = y + w * p["haunch"] * np.exp(-((x - p["haunch_x"]) / 0.30) ** 2 - ((z - p["haunch_z"]) / 0.12) ** 2)
    return y


def fender_zb(x, p):
    dx = x - p["arch_x"]
    return np.where(np.abs(dx) < p["arch_r"], p["arch_z"] + np.sqrt(np.maximum(p["arch_r"] ** 2 - dx ** 2, 0)), p["arch_z"])


def fender_point(x, t, p):
    zb = fender_zb(x, p)
    z = zb + t * (p["z_top"] - zb)
    return np.stack(np.broadcast_arrays(x, fender_y(x, z, p), z), -1)


def vent_outline_xz(v):
    c = np.array(v["center"])
    L, H = v["size"]
    s = math.tan(math.radians(v["slant_deg"])) * H
    corners = [c + [-L / 2 - s / 2, -H / 2], c + [L / 2 - s / 2, -H / 2], c + [L / 2 + s / 2, H / 2], c + [-L / 2 + s / 2, H / 2]]
    return rounded_poly_2d(corners, v["radii"])


def fender(p, spacing=0.12, n_pts=25):
    L = p["length"]
    xc, zc, R, zt = p["arch_x"], p["arch_z"], p["arch_r"], p["z_top"]
    # arch-normal construction sections: rays from the arch centre, from the arch edge out to the
    # panel border. The border turns corners where the rays switch from the rear edge to the top
    # edge to the front edge; the ray stack is split there (neighbouring patches share that ray).
    th_r, th_f = math.atan2(zt - zc, L - xc), math.atan2(zt - zc, -xc)

    def ray(th):
        d = np.array([math.cos(th), math.sin(th)])
        ts = []
        if d[0] > 1e-9:
            ts.append((L - xc) / d[0])
        if d[0] < -1e-9:
            ts.append(-xc / d[0])
        if d[1] > 1e-9:
            ts.append((zt - zc) / d[1])
        t1 = min(ts)
        r = np.linspace(R, t1, n_pts)
        x, z = xc + r * d[0], zc + r * d[1]
        return np.stack([x, fender_y(x, z, p), z], 1)
    patches = []
    for k, (a, b) in enumerate(((0.0, th_r), (th_r, th_f), (th_f, math.pi))):
        arc = (b - a) * (R + 0.5 * (zt - zc))
        ths = np.linspace(a, b, max(2, int(round(arc / spacing)) + 1))
        patches.append({"name": f"p{k}", "sections": [r6(ray(th)) for th in ths]})
    xs = np.linspace(0.0, L, 9)
    xv = (xs[:-1] + xs[1:]) / 2
    val = {f"section_x{x:.3f}": fender_point(np.full(41, x), np.linspace(0.02, 0.98, 41), p) for x in xv[1:-1:2]}
    xa = np.linspace(0.02 * L, 0.98 * L, 60)
    val["horizontal_t0.55"] = fender_point(xa, np.full(60, 0.55), p)
    land = {"arch_edge": fender_point(np.linspace(0, L, 120), np.zeros(120), p), "shoulder_top": fender_point(np.linspace(0, L, 60), np.ones(60), p),
            "haunch_crown": fender_point(np.linspace(0.15, 0.75, 40), np.full(40, 0.5), p)}
    openings = []
    for v in p["vents"]:
        o2 = vent_outline_xz(v)
        clear = o2[:, 1] - fender_zb(o2[:, 0], p)
        if clear.min() < 0.03 or o2[:, 0].max() > L - 0.03 or o2[:, 1].max() > p["z_top"] - 0.03:
            raise ValueError(f"spec error: opening {v['name']} is not inside the fender panel (arch clearance {clear.min():.3f} m)")
        o3 = np.stack([o2[:, 0], fender_y(o2[:, 0], o2[:, 1], p), o2[:, 1]], 1)
        openings.append({"name": v["name"], "outline_xz": r6(o2), "outline_3d": r6(o3), "depth": v["depth"], "depth_end": v["depth_end"],
                         "depth_direction": [1, 0, 0], "draft_deg": v["draft_deg"], "entry_radius": v["entry_radius"], "corner_mode": "round"})
        land[f"{v['name']}_outline"] = o3
    probe = fender_point(np.array([p["haunch_x"]]), np.array([0.62]), p)[0]
    return {"summary": "front fender: arch-bounded panel with crowned haunch, front wrap and an integrated slanted aero vent (recess, depth 18 -> 30 mm front to rear)",
            "frame": "x rearward, z up, y outward (left side); construction sections are rays from the arch centre (arch edge -> border), validation sections are vertical",
            "dimensions": {"length_m": L, "height_top_m": p["z_top"], "arch_radius_m": p["arch_r"], "arch_center_xz": [p["arch_x"], p["arch_z"]]},
            "construction": {"patches": patches,
                             "patch_join": "across_sections",
                             "patch_join_note": "arch-normal sections (rays from the arch centre to the border); the stack is split where the border turns a corner and neighbouring patches share that ray",
                             "landmarks": {k: r6(v) for k, v in land.items()}, "stations_t": {"arch": 0.0, "low": 0.25, "mid": 0.5, "high": 0.75, "top": 1.0}},
            "validation": {k: r6(v) for k, v in val.items()},
            "features": {"openings": openings, "creases": []},
            "edit": {"name": "haunch crown +8 mm outward", "probe": r6(probe), "delta": [0, 0.008, 0], "radius": 0.25},
            "design_params": p}


# ================================================================================ B: door
DOOR = {"x0": 1.004, "x1": 2.10, "z0": 0.30, "z1": 0.98, "y0": 0.86, "crown": 0.35, "crown_z": 0.60, "bow": 0.012,
        "shoulder_z0": 0.80, "shoulder_rise": 0.03, "fold_deg": 12.0, "fold_start": 1.10, "fold_ramp": 0.25, "concave": 0.6, "concave_z": 0.50,
        "handles": [{"name": "handle", "center_dx_from_rear": 0.25, "below_shoulder": 0.075, "size": [0.15, 0.045], "radii": 0.016, "depth": 0.032,
                     "draft_deg": 4.0, "entry_radius": 0.004, "floor_radius": 0.006, "corner_mode": "round"}]}


def door_zs(x, p):
    return p["shoulder_z0"] + p["shoulder_rise"] * (x - p["x0"]) / (p["x1"] - p["x0"])


def door_y(x, z, p):
    L = p["x1"] - p["x0"]
    y = y_side(x, z, p) + p["bow"] * np.sin(math.pi * np.clip((x - p["x0"]) / L, 0, 1))
    a = math.tan(math.radians(p["fold_deg"])) * smooth((x - p["fold_start"]) / p["fold_ramp"])
    y = y - a * np.maximum(z - door_zs(x, p), 0.0)  # shoulder: G0 fold, the upper surface turns inward
    c = p["concave"] * smooth((x - p["x0"] - 0.05) / 0.2)
    y = y + c * np.maximum(p["concave_z"] - z, 0.0) ** 2  # concave lower surface (flares out towards the sill)
    return y


def door_point(x, z, p):
    return np.stack(np.broadcast_arrays(x, door_y(x, z, p), z), -1)


def handle_outline_xz(h, p):
    cx = p["x1"] - h["center_dx_from_rear"]
    cz = float(door_zs(cx, p)) - h["below_shoulder"]
    L, H = h["size"]
    c = [[cx - L / 2, cz - H / 2], [cx + L / 2, cz - H / 2], [cx + L / 2, cz + H / 2], [cx - L / 2, cz + H / 2]]
    r = h["radii"] if not np.isscalar(h["radii"]) else [h["radii"]] * 4
    return rounded_poly_2d(c, r)


def door(p, n_sec=9, n_pts=17):
    xs = np.linspace(p["x0"], p["x1"], n_sec)
    xv = (xs[:-1] + xs[1:]) / 2
    lower, upper = [], []
    for x in xs:
        zs = float(door_zs(x, p))
        lower.append(door_point(np.full(n_pts, x), np.linspace(p["z0"], zs, n_pts), p))
        upper.append(door_point(np.full(9, x), np.linspace(zs, p["z1"], 9), p))
    val = {f"section_x{x:.3f}": door_point(np.full(61, x), np.linspace(p["z0"] + 0.01, p["z1"] - 0.01, 61), p) for x in xv[1:-1:2]}
    xa = np.linspace(p["x0"] + 0.02, p["x1"] - 0.02, 60)
    val["horizontal_z0.45"] = door_point(xa, np.full(60, 0.45), p)
    land = {"shoulder_line": door_point(np.linspace(p["x0"], p["x1"], 80), door_zs(np.linspace(p["x0"], p["x1"], 80), p), p),
            "front_edge": door_point(np.full(40, p["x0"]), np.linspace(p["z0"], p["z1"], 40), p),
            "sill_edge": door_point(np.linspace(p["x0"], p["x1"], 60), np.full(60, p["z0"]), p)}
    openings = []
    for h in p["handles"]:
        o2 = handle_outline_xz(h, p)
        o3 = door_point(o2[:, 0], o2[:, 1], p)
        openings.append({"name": h["name"], "outline_xz": r6(o2), "outline_3d": r6(o3), "depth": h["depth"], "draft_deg": h["draft_deg"],
                         "entry_radius": h["entry_radius"], "floor_radius": h["floor_radius"], "corner_mode": h["corner_mode"]})
        land[f"{h['name']}_outline"] = o3
    xp = 1.55
    probe = door_point(np.array([xp]), door_zs(np.array([xp]), p), p)[0]
    return {"summary": "door: double-curvature outer panel with a G0 shoulder fold (12 deg, fading in behind the front shut line), a concave lower flare and a recessed handle with floor fillet",
            "frame": "x rearward, z up, y outward; flush with the fender rear edge across a 4 mm shut line",
            "dimensions": {"length_m": round(p["x1"] - p["x0"], 4), "height_m": round(p["z1"] - p["z0"], 4), "shoulder_fold_deg": p["fold_deg"]},
            "construction": {"patches": [{"name": "lower", "sections": [r6(s) for s in lower]}, {"name": "upper", "sections": [r6(s) for s in upper]}],
                             "landmarks": {k: r6(v) for k, v in land.items()},
                             "stations_t": {"sill": 0.0, "low": 0.3, "mid": 0.55, "below_shoulder": 0.78, "shoulder": 0.86, "belt": 1.0}},
            "validation": {k: r6(v) for k, v in val.items()},
            "features": {"openings": openings, "creases": [{"name": "shoulder", "landmark": "shoulder_line", "fold_deg_max": p["fold_deg"], "kind": "G0 fold"}]},
            "edit": {"name": "shoulder line +8 mm up at x=1.55", "probe": r6(probe), "delta": [0, 0, 0.008], "radius": 0.3},
            "design_params": p}


# ============================================================================== C: fascia
FASCIA = {"half_width": 0.80, "z0": 0.16, "z1": 0.64, "y0": 0.30, "plan": 0.12, "wrap_x": 0.55, "wrap": 0.22, "crease_z": 0.46, "crease_rise": 0.015,
          "upper_slope_deg": 28.0, "upper_roll": 0.4, "lower_slope_deg": 8.0, "chin": 0.5,
          "openings": [
              {"name": "grille", "kind": "poly", "corners": [[-0.30, 0.26], [0.30, 0.26], [0.36, 0.42], [-0.36, 0.42]], "radii": 0.03, "depth": 0.06,
               "draft_deg": 3.0, "entry_radius": 0.005, "floor_radius": 0.008},
              {"name": "intake_l", "kind": "spline", "points": [[-0.70, 0.27], [-0.56, 0.24], [-0.50, 0.31], [-0.55, 0.39], [-0.68, 0.37]], "depth": 0.04,
               "depth_end": 0.025, "depth_direction": [1, 0, 0], "draft_deg": 5.0, "entry_radius": 0.004},
              {"name": "intake_r", "kind": "spline", "points": [[0.70, 0.27], [0.68, 0.37], [0.55, 0.39], [0.50, 0.31], [0.56, 0.24]], "depth": 0.025,
               "depth_end": 0.04, "depth_direction": [1, 0, 0], "draft_deg": 5.0, "entry_radius": 0.004},
              {"name": "splitter_slot", "kind": "poly", "corners": [[-0.35, 0.185], [0.35, 0.185], [0.35, 0.207], [-0.35, 0.207]], "radii": 0.0105,
               "depth": 0.02, "draft_deg": 2.0, "entry_radius": 0.003, "through": True}]}


def fascia_zc(x, p):
    return p["crease_z"] + p["crease_rise"] * (x / p["half_width"]) ** 2


def fascia_y(x, z, p):
    ax = np.abs(x)
    y = p["y0"] - p["plan"] * (x / p["half_width"]) ** 2 - p["wrap"] * np.maximum(ax - p["wrap_x"], 0) ** 2 / (p["half_width"] - p["wrap_x"]) ** 2
    zc = fascia_zc(x, p)
    du = np.maximum(z - zc, 0)
    dl = np.maximum(zc - z, 0)
    y = y - math.tan(math.radians(p["upper_slope_deg"])) * du - p["upper_roll"] * du ** 2
    y = y - math.tan(math.radians(p["lower_slope_deg"])) * dl - p["chin"] * np.maximum(0.24 - z, 0) ** 2
    return y


def fascia_point(x, z, p):
    return np.stack(np.broadcast_arrays(x, fascia_y(x, z, p), z), -1)


def fascia_outline_xz(o):
    if o["kind"] == "poly":
        return rounded_poly_2d(o["corners"], o["radii"])
    return spline_closed_2d(o["points"], 150)


def fascia(p, n_sec=25, n_lo=17, n_up=9):  # 25 sections: 67 mm apart, so the wrap (plan curvature jump at wrap_x) is defined
    W = p["half_width"]
    xs = np.linspace(-W, W, n_sec)
    xv = (xs[:-1] + xs[1:]) / 2
    lower, upper = [], []
    for x in xs:
        zc = float(fascia_zc(x, p))
        lower.append(fascia_point(np.full(n_lo, x), np.linspace(p["z0"], zc, n_lo), p))
        upper.append(fascia_point(np.full(n_up, x), np.linspace(zc, p["z1"], n_up), p))
    val = {f"section_x{x:+.3f}": fascia_point(np.full(61, x), np.linspace(p["z0"] + 0.01, p["z1"] - 0.01, 61), p) for x in xv[1:-1:2]}
    xa = np.linspace(-W + 0.02, W - 0.02, 80)
    val["horizontal_z0.55"] = fascia_point(xa, np.full(80, 0.55), p)
    land = {"crease_line": fascia_point(np.linspace(-W, W, 120), fascia_zc(np.linspace(-W, W, 120), p), p),
            "top_edge": fascia_point(np.linspace(-W, W, 80), np.full(80, p["z1"]), p), "bottom_edge": fascia_point(np.linspace(-W, W, 80), np.full(80, p["z0"]), p)}
    openings = []
    for o in p["openings"]:
        o2 = fascia_outline_xz(o)
        o3 = fascia_point(o2[:, 0], o2[:, 1], p)
        d = {"name": o["name"], "outline_xz": r6(o2), "outline_3d": r6(o3), "depth": o["depth"], "draft_deg": o["draft_deg"],
             "entry_radius": o["entry_radius"], "corner_mode": "round"}
        for k in ("depth_end", "depth_direction", "floor_radius", "through"):
            if k in o:
                d[k] = o[k]
        openings.append(d)
        land[f"{o['name']}_outline"] = o3
    probe = fascia_point(np.array([0.0]), fascia_zc(np.array([0.0]), p), p)[0]
    return {"summary": "front fascia: wide wrapped panel with a G0 crease between a rolled upper face and an undercut lower face, a recessed grille with floor fillet, two free-form variable-depth intakes on the wrapped corners and a narrow through splitter slot",
            "frame": "x across the car, z up, y forward; sections vertical, crease between the lower and upper patch",
            "dimensions": {"width_m": 2 * W, "height_m": round(p["z1"] - p["z0"], 4), "wrap_depth_m": round(p["plan"] + p["wrap"], 4)},
            "construction": {"patches": [{"name": "lower", "sections": [r6(s) for s in lower]}, {"name": "upper", "sections": [r6(s) for s in upper]}],
                             "landmarks": {k: r6(v) for k, v in land.items()},
                             "stations_t": {"bottom": 0.0, "slot": 0.08, "low": 0.3, "mid": 0.55, "below_crease": 0.8, "crease": 0.62, "top": 1.0}},
            "validation": {k: r6(v) for k, v in val.items()},
            "features": {"openings": openings, "creases": [{"name": "crease", "landmark": "crease_line", "kind": "G0 fold",
                                                            "fold_deg_max": round(p["upper_slope_deg"] + p["lower_slope_deg"], 2),
                                                            "note": "upper face leans back by upper_slope_deg, lower face by lower_slope_deg the other way: fold = sum"}]},
            "edit": {"name": "crease line +10 mm forward at the centre", "probe": r6(probe), "delta": [0, 0.010, 0], "radius": 0.3},
            "design_params": p}


# ============================================================================== D: helmet
HELMET = {"a": 0.135, "b": 0.110, "c": 0.135, "neck_z": -0.110, "top_theta_deg": 32.0, "crest": 0.006, "crest_w": 0.022, "brow_z": 0.035,
          "brow_fold": 0.25, "brow_half_deg": 75.0, "thickness": 0.004,
          "visor": {"phi_half_deg": 52.0, "z": [-0.045, 0.020], "radius": 0.02, "depth": 0.008, "draft_deg": 10.0},
          "vents": [{"name": "vent_l", "phi_deg": 100.0, "z": [0.000, 0.040], "width_deg": 22.0, "radius": 0.008, "depth": 0.006},
                    {"name": "vent_r", "phi_deg": -100.0, "z": [0.000, 0.040], "width_deg": 22.0, "radius": 0.008, "depth": 0.006}]}


def helmet_point(phi, z, p):
    """Point on the helmet at azimuth phi (0 = front, +y left) and height z."""
    zz = np.clip(z / p["c"], -0.999999, 0.999999)
    s = np.sqrt(1 - zz ** 2)
    x, y = p["a"] * s * np.cos(phi), p["b"] * s * np.sin(phi)
    pt = np.stack(np.broadcast_arrays(x, y, z), -1).astype(float)
    nrm = np.stack(np.broadcast_arrays(x / p["a"] ** 2, y / p["b"] ** 2, z / p["c"] ** 2), -1)
    nrm = nrm / np.linalg.norm(nrm, axis=-1, keepdims=True)
    crest = p["crest"] * np.exp(-(y / p["crest_w"]) ** 2) * smooth((z + 0.02) / 0.06)
    wb = np.clip(np.cos(phi) - math.cos(math.radians(p["brow_half_deg"])), 0, None) / (1 - math.cos(math.radians(p["brow_half_deg"])))
    brow = -p["brow_fold"] * np.maximum(p["brow_z"] - z, 0) * np.minimum(1.0, np.maximum(z - p["neck_z"], 0) / 0.04) * smooth(wb * 3)
    return pt + nrm * (crest + brow)[..., None]


def phi_z_rounded(phi_c, phi_half, z0, z1, radius, p):
    """Rounded rectangle in (arc length along the equator-ish azimuth, z) mapped to (phi, z)."""
    R = 0.5 * (p["a"] + p["b"])
    w = phi_half * R
    pts = rounded_poly_2d([[-w, z0], [w, z0], [w, z1], [-w, z1]], radius)
    return np.stack([phi_c + pts[:, 0] / R, pts[:, 1]], 1)


def helmet(p, n_phi=24, rings_z=None):
    zt = p["c"] * math.cos(math.radians(p["top_theta_deg"]))
    # the crown is defined up to 8 deg from the pole (the last ring is small enough to cap)
    rings_z = rings_z or [p["neck_z"], -0.080, -0.050, -0.020, 0.005, p["brow_z"], 0.060, 0.085, zt,
                          p["c"] * math.cos(math.radians(18.0)), p["c"] * math.cos(math.radians(8.0))]
    names = ["neck", "jaw", "chin", "visor_mid", "visor_top", "brow", "temple", "crown", "top", "crown_cap", "apex"]
    phis = math.pi + np.arange(n_phi) * 2 * math.pi / n_phi  # column 0 at the back: the uv seam stays away from the front features
    rings = [helmet_point(phis, np.full(n_phi, z), p) for z in rings_z]
    val = {}
    for ph in (math.radians(30), math.radians(-60), math.radians(135)):
        zz = np.linspace(p["neck_z"] + 0.005, zt + 0.02, 50)
        val[f"meridian_phi{math.degrees(ph):+.0f}"] = helmet_point(np.full(50, ph), zz, p)
    for z in (-0.065, 0.045, 0.100):
        ph = np.linspace(0, 2 * math.pi, 97)
        val[f"ring_z{z:+.3f}"] = helmet_point(ph, np.full(97, z), p)
    land = {"sagittal_front": helmet_point(np.zeros(40), np.linspace(p["neck_z"], zt, 40), p),
            "brow_line": helmet_point(np.linspace(-math.radians(70), math.radians(70), 50), np.full(50, p["brow_z"]), p),
            "neck_ring": helmet_point(np.linspace(0, 2 * math.pi, 97), np.full(97, p["neck_z"]), p)}
    openings = []
    v = p["visor"]
    o2 = phi_z_rounded(0.0, math.radians(v["phi_half_deg"]), v["z"][0], v["z"][1], v["radius"], p)
    openings.append({"name": "visor", "outline_phi_z": r6(o2), "outline_3d": r6(helmet_point(o2[:, 0], o2[:, 1], p)), "depth": v["depth"],
                     "draft_deg": v["draft_deg"], "entry_radius": 0.002, "corner_mode": "round"})
    for vt in p["vents"]:
        o2 = phi_z_rounded(math.radians(vt["phi_deg"]), math.radians(vt["width_deg"]) / 2, vt["z"][0], vt["z"][1], vt["radius"], p)
        openings.append({"name": vt["name"], "outline_phi_z": r6(o2), "outline_3d": r6(helmet_point(o2[:, 0], o2[:, 1], p)), "depth": vt["depth"],
                         "draft_deg": 6.0, "entry_radius": 0.0015, "corner_mode": "round"})
    for o in openings:
        land[f"{o['name']}_outline"] = np.asarray(o["outline_3d"])
    probe = helmet_point(np.array([0.0]), np.array([0.110]), p)[0]
    return {"summary": "original robotic helmet: crowned ellipsoidal shell with a sagittal crest, a G0 brow fold over a recessed visor band, two side vents and a 4 mm wall; open at the neck",
            "frame": "x forward, y left, z up, origin at the head centre; rings are closed latitude curves from the neck to the crown, column 0 at the back",
            "dimensions": {"length_m": 2 * p["a"], "width_m": 2 * p["b"], "height_above_neck_m": round(p["c"] - p["neck_z"], 4), "thickness_m": p["thickness"]},
            "construction": {"rings": [r6(r) for r in rings], "ring_names": names, "ring_z": r6(rings_z), "phi_columns": r6(phis),
                             "landmarks": {k: r6(vv) for k, vv in land.items()}},
            "validation": {k: r6(vv) for k, vv in val.items()},
            "features": {"openings": openings, "creases": [{"name": "brow", "landmark": "brow_line", "kind": "G0 fold"}],
                         "thickness_m": p["thickness"]},
            "edit": {"name": "crest +6 mm up at the crown front", "probe": r6(probe), "delta": [0, 0, 0.006], "radius": 0.05},
            "design_params": p}


# ============================================================================== variants and contracts
def variants():
    out = {}
    f = copy.deepcopy(FENDER)
    f.update(length=1.10, arch_x=0.46, arch_r=0.39, z_top=0.88)
    f["vents"][0]["center"] = [0.95, 0.63]
    out["fender"] = {"dimensional": (f, "length 1.00 -> 1.10 m, arch radius 0.37 -> 0.39 m, top 0.86 -> 0.88 m (vent follows the panel)")}
    f = copy.deepcopy(FENDER)
    f["vents"] = [dict(FENDER["vents"][0], center=[0.84, 0.68], size=[0.13, 0.045], slant_deg=24.0, name="vent_upper"),
                  dict(FENDER["vents"][0], center=[0.90, 0.56], size=[0.10, 0.04], slant_deg=24.0, radii=[0.01, 0.015, 0.015, 0.01], name="vent_lower",
                       depth=0.015, depth_end=0.022)]
    out["fender"]["layout"] = (f, "one vent -> two stacked vents with a steeper slant")
    d = copy.deepcopy(DOOR)
    d.update(x1=2.20, z1=1.01, shoulder_z0=0.82)
    out["door"] = {"dimensional": (d, "length 1.096 -> 1.196 m, belt 0.98 -> 1.01 m, shoulder +20 mm")}
    d = copy.deepcopy(DOOR)
    d["handles"] = [dict(DOOR["handles"][0], center_dx_from_rear=0.42, size=[0.19, 0.05], radii=[0.0, 0.016, 0.016, 0.0], corner_mode="mitre",
                         depth=0.036, below_shoulder=0.085)]
    d["fold_deg"] = 15.0
    out["door"]["layout"] = (d, "handle moved 170 mm forward, longer, sharp mitred front corners, deeper; shoulder fold 12 -> 15 deg")
    c = copy.deepcopy(FASCIA)
    c.update(half_width=0.85, z1=0.67, wrap_x=0.60)
    for o in c["openings"]:
        if o["kind"] == "spline":
            o["points"] = [[x * 0.85 / 0.80, z] for x, z in o["points"]]
    out["fascia"] = {"dimensional": (c, "width 1.60 -> 1.70 m, top 0.64 -> 0.67 m, wrap starts 50 mm further out (openings follow)")}
    c = copy.deepcopy(FASCIA)
    g = FASCIA["openings"][0]
    c["openings"] = [dict(g, name="grille_l", corners=[[-0.36, 0.26], [-0.04, 0.26], [-0.04, 0.42], [-0.40, 0.42]], radii=0.025),
                     dict(g, name="grille_r", corners=[[0.04, 0.26], [0.36, 0.26], [0.40, 0.42], [0.04, 0.42]], radii=0.025),
                     dict(FASCIA["openings"][1], points=[[-0.72, 0.29], [-0.58, 0.27], [-0.53, 0.33], [-0.58, 0.40], [-0.70, 0.38]]),
                     dict(FASCIA["openings"][2], points=[[0.72, 0.29], [0.70, 0.38], [0.58, 0.40], [0.53, 0.33], [0.58, 0.27]])]
    out["fascia"]["layout"] = (c, "one grille -> split pair, intakes moved up, splitter slot removed")
    h = copy.deepcopy(HELMET)
    h.update(a=0.145, c=0.128)
    out["helmet"] = {"dimensional": (h, "length 0.270 -> 0.290 m, crown height 0.135 -> 0.128 m")}
    h = copy.deepcopy(HELMET)
    h["visor"] = dict(HELMET["visor"], z=[-0.055, 0.022], phi_half_deg=58.0)
    h["vents"] = [dict(HELMET["vents"][0], name="vent_l1", phi_deg=92.0, width_deg=16.0), dict(HELMET["vents"][0], name="vent_l2", phi_deg=118.0, width_deg=16.0),
                  dict(HELMET["vents"][1], name="vent_r1", phi_deg=-92.0, width_deg=16.0), dict(HELMET["vents"][1], name="vent_r2", phi_deg=-118.0, width_deg=16.0)]
    out["helmet"]["layout"] = (h, "taller, wider visor; one vent per side -> two")
    return out


def contracts(base):
    """Prospective interface contracts, authored with the design and before any construction."""
    hz = base["helmet"]["design_params"]
    return [
        {"id": "C1_fender_door_shut_line", "kind": "gap_flush", "a": "fender", "b": "door", "a_edge": "max_x", "b_edge": "min_x",
         "z_range": [0.36, 0.84], "gap_m": [0.003, 0.005], "flush_max_m": 0.001, "normal_max_deg": 3.0,
         "reason": "fender rear edge and door front edge meet across a 4 mm shut line, flush within 1 mm, surface normals within 3 deg"},
        {"id": "C2_door_handle_hand_clearance", "kind": "recess_clearance", "part": "door", "opening": "handle", "min_depth_m": 0.028,
         "min_floor_width_m": 0.025, "reason": "a gloved hand needs >= 28 mm depth and a >= 25 mm wide floor behind the handle outline"},
        {"id": "C3_fascia_grille_insert_seat", "kind": "recess_depth", "part": "fascia", "opening": "grille", "depth_m": [0.058, 0.062], "min_draft_deg": 2.0,
         "reason": "the grille insert seats on the recess floor at 60 +- 2 mm with >= 2 deg draft for demoulding"},
        {"id": "C4_fascia_beam_clearance", "kind": "clearance_box", "part": "fascia", "box_min": [-0.45, 0.02, 0.27], "box_max": [0.45, 0.12, 0.40],
         "min_m": 0.04, "reason": "the bumper beam (proxy box) keeps >= 40 mm from the fascia surface and recess floors"},
        {"id": "C5_helmet_head_clearance", "kind": "clearance_ellipsoid", "part": "helmet", "center": [0.0, 0.0, 0.0], "radii": [0.105, 0.080, 0.105],
         "min_m": 0.008, "region_z_min": hz["neck_z"] + 0.03, "reason": "head proxy keeps >= 8 mm from the inner shell above the neck"},
        {"id": "C6_helmet_visor_seat", "kind": "recess_depth", "part": "helmet", "opening": "visor", "depth_m": [0.007, 0.009], "min_draft_deg": 0.0,
         "reason": "the visor lens seats 8 +- 1 mm below the shell surface"},
    ]


def main():
    base = {"fender": fender(FENDER), "door": door(DOOR), "fascia": fascia(FASCIA), "helmet": helmet(HELMET)}
    builders = {"fender": fender, "door": door, "fascia": fascia, "helmet": helmet}
    var = {}
    for comp, vs in variants().items():
        var[comp] = {}
        for kind, (params, why) in vs.items():
            var[comp][kind] = {"description": why, "spec": builders[comp](params)}
    spec = {"schema": "aaa-foundry/independent-benchmark-spec/1", "design_id": "zp_independent_study_v1", "units": "m",
            "provenance": "Original designs authored for Phase 2B.2.3 by analytic design functions in references/phase2b23/make_independent_spec.py. "
                          "No Lane A, B or C geometry, surfacing-library panel or earlier benchmark spec was imported or consulted. "
                          "No manufacturer design is reproduced.",
            "use": {"construction": "builders may use construction curves, dimensions and features only",
                    "validation": "held-out curves at other stations; used only to measure reference deviation",
                    "visual_reference": "orthographic line drawings rendered from construction + validation curves (references/phase2b23/drawings)"},
            "budgets": {"max_edge_m": 0.015, "trim_max_edge_m": 0.006, "subd_levels": 3, "note": "equivalent budgets: both lanes target the same edge length"},
            "components": base, "variants": var, "contracts": contracts(base),
            "cameras": {"fender": [[[0.5, 3.0, 0.62], [0.5, 0.86, 0.6], 50], [[1.6, 2.2, 1.0], [0.6, 0.86, 0.6], 50]],
                        "door": [[[1.55, 3.2, 0.66], [1.55, 0.86, 0.64], 50], [[2.7, 2.4, 1.1], [1.55, 0.86, 0.64], 50]],
                        "fascia": [[[0.0, 3.2, 0.42], [0.0, 0.2, 0.40], 50], [[1.6, 2.4, 0.95], [0.0, 0.2, 0.40], 50]],
                        "helmet": [[[0.75, 0.35, 0.10], [0.0, 0.0, 0.01], 50], [[-0.25, 0.75, 0.25], [0.0, 0.0, 0.01], 50]]}}
    OUT.write_text(json.dumps(spec, indent=None, separators=(",", ":")) + "\n", encoding="utf-8")
    print("wrote", OUT.name, OUT.stat().st_size // 1024, "KiB")


if __name__ == "__main__":
    main()
