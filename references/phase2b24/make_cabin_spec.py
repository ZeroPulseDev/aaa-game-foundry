"""Author the Phase 2B.2.4 cabin-roof fixture specification (numpy + math only).

An original compact coupe greenhouse, specified analytically BEFORE any Lane C build and without
importing any Foundry lane: belt loop (the mating interface to the body), roof loop, pillar curves,
side tumblehome bulge, an analytic roof crown, glazing outlines authored in 3D on the analytic
cabin (one wrap-around backlight spans the rear and both side faces), held-out validation curves,
a head-clearance proxy and prospective interface contracts.

Frame: x rearward (m), y left positive, z up. Run: python references/phase2b24/make_cabin_spec.py
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

OUT = Path(__file__).with_name("cabin_roof_spec.json")

P = {
    "belt": {"x0": 0.0, "x1": 1.92, "half_w": 0.70, "n": 5.0},       # plan superellipse of the belt loop (mating interface)
    "roof": {"x0": 0.80, "x1": 1.58, "half_w": 0.52, "n": 4.2, "z": 0.40, "crown": 0.035},
    "bulge": {"front": 0.030, "side": 0.040, "rear": 0.026, "corner": 0.030},  # outward section bulge at mid-height
    # design angle psi: corners of every loop at psi = 45 (RL), 135 (FL), 225 (FR), 315 (RR); mapped per loop onto its own corner
    "segments_deg": {"front": [145, 215], "corner_FR": [215, 235], "right": [235, 305], "corner_RR": [305, 325],
                     "rear": [325, 395], "corner_RL": [395, 415], "left": [415, 485], "corner_FL": [485, 505]},
    "head": {"centre": [1.10, 0.36, 0.08], "radii": [0.11, 0.085, 0.125]},
}
RING = ["front", "corner_FR", "right", "corner_RR", "rear", "corner_RL", "left", "corner_FL"]


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def roof_z(x, y):
    """Analytic roof: crowned in x and y, falling to the roof loop height at the loop."""
    R = P["roof"]
    xc, Lx = 0.5 * (R["x0"] + R["x1"]), 0.5 * (R["x1"] - R["x0"])
    return R["z"] + R["crown"] * np.clip(1 - ((x - xc) / Lx) ** 2, 0, 1) * np.clip(1 - (y / R["half_w"]) ** 2, 0, 1)


def psi_to_theta(L, psi_deg):
    """Piecewise-linear map of the design angle psi (corners at 45 / 135 / 225 / 315 deg) onto the
    loop's polar angle with corners at its own corner directions atan(b / a), so the corner strips of
    belt and roof loops line up (no twist)."""
    a, b = 0.5 * (L["x1"] - L["x0"]), L["half_w"]
    pc = math.degrees(math.atan2(b, a))
    knots_psi = [0, 45, 135, 225, 315, 360]
    knots_th = [0, pc, 180 - pc, 180 + pc, 360 - pc, 360]
    psi = np.mod(np.asarray(psi_deg, float), 360)
    return np.radians(np.interp(psi, knots_psi, knots_th))


def superellipse(L, th):
    """Plan loop point at polar angle th (rad, 180 deg = front): smooth rounded-rectangle outline."""
    xc, a, b, n = 0.5 * (L["x0"] + L["x1"]), 0.5 * (L["x1"] - L["x0"]), L["half_w"], L["n"]
    c, s_ = np.cos(th), np.sin(th)
    r = (np.abs(c / a) ** n + np.abs(s_ / b) ** n) ** (-1.0 / n)  # true polar angle: even spacing along the loop
    return xc + r * c, r * s_


def _lerp(a, b, v):
    return a + (b - a) * v


def bulge_at(th_deg):
    """Outward bulge amplitude by angle: face values on faces, blended across the corners (smooth)."""
    t = np.mod(np.asarray(th_deg, float), 360)
    B = P["bulge"]
    # piecewise-smooth blend: front around 180, sides around 90 / 270, rear around 0
    w_front = np.clip(1 - np.abs(t - 180) / 60, 0, 1)
    w_rear = np.clip(1 - np.minimum(np.abs(t), np.abs(t - 360)) / 60, 0, 1)
    w_side = np.clip(1 - np.minimum(np.abs(t - 90), np.abs(t - 270)) / 60, 0, 1)
    w = w_front + w_rear + w_side
    return np.where(w > 1e-9, (w_front * B["front"] + w_rear * B["rear"] + w_side * B["side"]) / np.maximum(w, 1e-9), B["corner"])


def ring_point(th_deg, v):
    """Analytic cabin ring surface at angle th (deg) and height parameter v (belt 0 -> roof 1): the
    plan loop interpolates belt -> roof superellipses (windshield / backlight rake, tumblehome), z
    rises to the analytic roof, plus an outward section bulge sin(pi v) along the plan normal."""
    th_deg, v = np.broadcast_arrays(np.asarray(th_deg, float), np.asarray(v, float))
    thb, thr = psi_to_theta(P["belt"], th_deg), psi_to_theta(P["roof"], th_deg)
    xb, yb = superellipse(P["belt"], thb)
    xr, yr = superellipse(P["roof"], thr)
    x, y = _lerp(xb, xr, v), _lerp(yb, yr, v)
    zr = roof_z(xr, yr)
    z = zr * v
    # plan normal of the interpolated loop (finite difference in th)
    d = 1e-3
    pb2, pr2 = superellipse(P["belt"], psi_to_theta(P["belt"], th_deg + d)), superellipse(P["roof"], psi_to_theta(P["roof"], th_deg + d))
    x2, y2 = _lerp(pb2[0], pr2[0], v), _lerp(pb2[1], pr2[1], v)
    tx, ty = x2 - x, y2 - y
    L = np.maximum(np.hypot(tx, ty), 1e-12)
    nx, ny = ty / L, -tx / L  # outward for a CCW loop
    b = bulge_at(th_deg) * np.sin(np.pi * v)
    return np.stack([x + b * nx * 0.85, y + b * ny * 0.85, z + b * 0.35], -1)


def segment_point(seg, u, v):
    a, b = P["segments_deg"][seg]
    return ring_point(a + (b - a) * np.asarray(u, float), v)


def rounded_rect_uv(u0, u1, v0, v1, r_u, r_v, n_side=40, n_arc=14):
    pts = []
    cs = [(u1 - r_u, v0 + r_v, -90), (u1 - r_u, v1 - r_v, 0), (u0 + r_u, v1 - r_v, 90), (u0 + r_u, v0 + r_v, 180)]
    for k, (cu, cv, a0) in enumerate(cs):
        for i in range(n_arc):
            a = math.radians(a0 + 90 * i / n_arc)
            pts.append((cu + r_u * math.cos(a), cv + r_v * math.sin(a)))
        nu, nv = cs[(k + 1) % 4][0], cs[(k + 1) % 4][1]
        a1 = math.radians(a0 + 90)
        p0 = (cu + r_u * math.cos(a1), cv + r_v * math.sin(a1))
        a2 = math.radians(a0 + 90)
        p1 = (nu + r_u * math.cos(a2), nv + r_v * math.sin(a2))
        for i in range(n_side):
            t = i / n_side
            pts.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
    return np.array(pts)


def dense_uv(uv, n=900):
    """Resample a closed uv outline evenly by arc length (dense outlines stay on the surface; sparse
    ones become chords that cut into curved panels)."""
    q = np.vstack([uv, uv[:1]])
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
    t = np.linspace(0, d[-1], n + 1)[:-1]
    return np.stack([np.interp(t, d, q[:, 0]), np.interp(t, d, q[:, 1])], 1)


def glazing():
    out = []
    w = dense_uv(rounded_rect_uv(0.10, 0.90, 0.10, 0.88, 0.07, 0.10))
    out.append({"name": "windshield", "face": "front", "outline_3d": segment_point("front", w[:, 0], w[:, 1]),
                "flange_depth": 0.009, "draft_deg": 0.0, "entry_radius": 0.003})
    for side, flip in (("right", False), ("left", True)):
        uv = rounded_rect_uv(0.10, 0.80, 0.12, 0.84, 0.06, 0.10)
        uv[:, 0] = uv[:, 0] - 0.10 * (uv[:, 1] - 0.12) * smooth((uv[:, 0] - 0.30) / 0.40)  # sloped rear edge (smooth)
        if flip:  # the left face runs rear -> front
            uv[:, 0] = 1 - uv[:, 0]
            uv = uv[::-1]
        uv = dense_uv(uv)
        out.append({"name": f"side_{side}", "face": side, "outline_3d": segment_point(side, uv[:, 0], uv[:, 1]),
                    "flange_depth": 0.008, "draft_deg": 0.0, "entry_radius": 0.003})
    # wrap-around backlight in (angle, v): 318 -> 402 deg spans corner_RR / rear / corner_RL (two patch seams)
    U = dense_uv(rounded_rect_uv(3.13, 4.07, 0.14, 0.84, 0.08, 0.12), 1000)  # (psi / 100 deg, v): even units for the arc-length resampling
    out.append({"name": "backlight", "face": "corner_RR+rear+corner_RL", "outline_3d": ring_point(U[:, 0] * 100.0, U[:, 1]), "flange_depth": 0.008,
                "draft_deg": 0.0, "entry_radius": 0.003, "spans_seams": 2})
    return out


def r6(a):
    return np.round(np.asarray(a, float), 6).tolist()


def main():
    faces = {}
    for seg in RING:
        nu = 49 if not seg.startswith("corner") else 21
        U, V = np.meshgrid(np.linspace(0, 1, nu), np.linspace(0, 1, 25), indexing="ij")
        faces[seg] = {"angle_deg": P["segments_deg"][seg], "grid": r6(segment_point(seg, U, V))}
    xs = np.linspace(P["roof"]["x0"] + 0.04, P["roof"]["x1"] - 0.04, 40)
    ys = np.linspace(-0.40, 0.40, 30)
    vv = np.linspace(0.03, 0.97, 25)
    val = {"roof_centreline": r6(np.stack([xs, 0 * xs, roof_z(xs, 0 * xs)], 1)),
           "roof_cross_x1.19": r6(np.stack([np.full(30, 1.19), ys, roof_z(np.full(30, 1.19), ys)], 1)),
           "side_section_psi262": r6(ring_point(np.full(25, 262.0), vv)),
           "a_pillar_section_psi225": r6(ring_point(np.full(25, 225.0), vv)),
           "windshield_section_psi172": r6(ring_point(np.full(25, 172.0), vv)),
           "c_pillar_section_psi316": r6(ring_point(np.full(25, 316.0), vv))}
    th = np.linspace(145, 505, 721)[:-1]
    belt = ring_point(th, np.zeros_like(th))
    roof_top = ring_point(th, np.ones_like(th))
    xc = 0.5 * (P["roof"]["x0"] + P["roof"]["x1"])
    spec = {"schema": "aaa-foundry/phase2b24-cabin-roof-spec/2",
            "provenance": "Authored analytically by references/phase2b24/make_cabin_spec.py before any build; numpy + math only; no Foundry lane, "
                          "vehicle library or earlier benchmark output was imported or consulted. Original design.",
            "frame": "x rearward, y left positive, z up (m); belt plane at z = 0",
            "params": P,
            "construction": {"ring": {seg: faces[seg] for seg in RING}, "ring_order": RING,
                             "note": "ring patches sampled on (u, v) grids: u along the ring (CCW seen from above), v belt -> roof; pillars are rounded corner strips",
                             "roof_loop": r6(roof_top), "roof_crown_point": [xc, 0.0, float(roof_z(np.array([xc]), np.array([0.0]))[0])]},
            "belt_loop": r6(belt),
            "glazing": [{k: (r6(v) if k == "outline_3d" else v) for k, v in g.items()} for g in glazing()],
            "validation": val,
            "head_proxy": P["head"],
            "budget": {"max_edge_m": 0.03, "max_angle_deg": 4.0, "trim_max_edge_m": 0.01, "shell_thickness_m": 0.0025, "shell_min_thickness_m": 0.0015},
            "contracts": [
                {"id": "C7_belt_seat", "kind": "boundary_to_curve", "max_gap_m": 0.0005,
                 "reason": "the cabin's lower boundary seats on the body's belt loop within 0.5 mm (G0 mating interface)"},
                {"id": "C8_glazing_flange", "kind": "glazing", "outline_max_m": 0.001, "min_flange_depth_m": 0.006,
                 "reason": "each glazing opening follows its authored outline within 1 mm and keeps a >= 6 mm bonding flange"},
                {"id": "C9_head_clearance", "kind": "clearance_ellipsoid", "min_m": 0.03,
                 "reason": "the occupant head proxy keeps >= 30 mm from the inner shell"},
                {"id": "C10_shell", "kind": "shell", "thickness_m": 0.0025, "min_m": 0.0015,
                 "reason": "2.5 mm shell, locally never thinner than 1.5 mm, no self-intersection"},
                {"id": "C11_closed_variant", "kind": "closed", "euler_characteristic": 2,
                 "reason": "with a floor cap and no openings the network closes into a watertight shell (no boundary edges, Euler characteristic 2)"}]}
    OUT.write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT.name, round(OUT.stat().st_size / 1024, 1), "KiB")


if __name__ == "__main__":
    main()
