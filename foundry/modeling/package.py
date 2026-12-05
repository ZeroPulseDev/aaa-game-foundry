"""Swept mechanical envelopes for packaging (Lane A / V): wheels first.

``package.wheel_envelope`` samples a tyre's outer surface (tread, shoulders, both sidewalls down
to the rim) and moves it through every motion state of a corner: steering over the full lock range
about the real kingpin axis (inclination, caster, scrub radius), vertical travel over bump and
rebound, and the combined extremes. ``package.envelope_clearance`` measures every state against
obstacle meshes (body panels, arch liners, trim) and reports the worst state, the closest
component and where. ``package.arch_requirement`` turns an envelope into the smallest arch or
liner radius about a given axis that keeps a stated clearance, per angle, inside a lateral band.

Limits (reported in every result): vertical travel is a straight translation (no camber gain or
wheel-centre arc from a linkage), and the tyre is rigid (no squat or growth at speed).
"""
from __future__ import annotations

import math

import numpy as np

from .registry import OpError, op

LIMITS = ["vertical travel is a straight translation of the corner (no linkage camber gain or wheel-centre arc)",
          "rigid tyre (no load deflection beyond the static value in the centre height, no growth)"]


def tyre_points(radius, width, rim_radius, shoulder=0.03, n_theta=144, n_w=9, n_side=4):
    """Outer surface samples in wheel coordinates (x forward, y outward, z up; origin at the wheel centre)."""
    th = np.linspace(0, 2 * np.pi, n_theta, endpoint=False)
    pts = []
    for y in np.linspace(-width / 2, width / 2, n_w):
        e = max(0.0, abs(y) - (width / 2 - shoulder))
        r = radius - (shoulder - math.sqrt(max(shoulder ** 2 - e ** 2, 0.0)))
        pts.append(np.stack([r * np.cos(th), np.full_like(th, y), r * np.sin(th)], 1))
    for y in (-width / 2, width / 2):  # sidewalls between the shoulder and the rim
        for r in np.linspace(rim_radius, radius - shoulder, n_side):
            pts.append(np.stack([r * np.cos(th), np.full_like(th, y), r * np.sin(th)], 1))
    return np.vstack(pts)


def kingpin_axis(centre, radius, side, inclination_deg, caster_deg, scrub_m):
    """Steering axis of a corner: (ground point, unit direction). The axis tilts inboard at the top by the
    inclination and rearward by the caster; it meets the ground `scrub_m` inboard of the contact centre and
    passes through the wheel-centre height at the wheel's x (trail = radius x tan caster ahead of the contact)."""
    c = np.asarray(centre, float)
    ti, tc = math.tan(math.radians(inclination_deg)), math.tan(math.radians(caster_deg))
    d = np.array([-tc, -side * ti, 1.0])
    d /= np.linalg.norm(d)
    h = c[2]
    G = np.array([c[0] + h * tc, c[1] - side * scrub_m, 0.0])
    return G, d


def _rot(axis, ang):
    a = np.asarray(axis, float)
    a /= np.linalg.norm(a)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * (K @ K)


def wheel_states(steer_lock_deg, bump_m, rebound_m, n_steer=9, n_travel=5, steered=True):
    steers = np.linspace(-steer_lock_deg, steer_lock_deg, n_steer) if steered and steer_lock_deg > 0 else np.array([0.0])
    travels = np.unique(np.r_[np.linspace(-rebound_m, bump_m, n_travel), 0.0])
    return [(float(s), float(t)) for s in steers for t in travels]


def envelope_states(centre, radius, width, rim_radius, side, steer_lock_deg, bump_m, rebound_m, kingpin=None, steered=True,
                    n_steer=9, n_travel=5, n_theta=144):
    """List of (state dict, points (n, 3) in vehicle coordinates)."""
    c = np.asarray(centre, float)
    base = tyre_points(radius, width, rim_radius, n_theta=n_theta)
    base[:, 1] *= side
    base = base + c
    if kingpin is not None:
        G, d = kingpin_axis(c, c[2], side, kingpin["inclination_deg"], kingpin["caster_deg"], kingpin["scrub_radius_m"])
        axis_kind = "kingpin"
    else:
        G, d = np.array([c[0], c[1], 0.0]), np.array([0.0, 0.0, 1.0])
        axis_kind = "vertical through the wheel centre"
    out = []
    for st, tr in wheel_states(steer_lock_deg, bump_m, rebound_m, n_steer, n_travel, steered):
        R = _rot(d, math.radians(st))
        P = (base - G) @ R.T + G + np.array([0.0, 0.0, tr])
        out.append(({"steer_deg": st, "travel_m": tr, "axis": axis_kind}, P))
    return out


@op("package.wheel_envelope", "A", "Swept tyre envelope of one corner: tread, shoulders and sidewalls moved through the full steering range about the kingpin axis (inclination, caster, scrub) combined with bump and rebound travel.",
    params={"centre": {"type": "vec3"}, "radius": {"type": "number", "min": 0.05, "max": 2.0}, "width": {"type": "number", "min": 0.02, "max": 1.0},
            "rim_radius": {"type": "number", "min": 0.02, "max": 1.0}, "side": {"type": "enum", "enum": [1, -1], "doc": "+1 left (+y), -1 right"},
            "steer_lock_deg": {"type": "number", "min": 0.0, "max": 70.0, "default": 0.0},
            "bump_m": {"type": "number", "min": 0.0, "max": 0.5, "default": 0.0}, "rebound_m": {"type": "number", "min": 0.0, "max": 0.5, "default": 0.0},
            "kingpin": {"type": "any", "default": None, "doc": "{inclination_deg, caster_deg, scrub_radius_m}; None = vertical axis through the wheel centre"},
            "n_steer": {"type": "integer", "min": 1, "max": 61, "default": 9}, "n_travel": {"type": "integer", "min": 2, "max": 41, "default": 5}},
    returns={"type": "any", "doc": "{states: [{steer_deg, travel_m, axis}], points: (n_states x m, 3) list, limits}"},
    failure_modes=[{"code": "E_PARAM", "when": "rim radius >= tyre radius", "hint": "rim_radius must be smaller than the tyre radius"}])
def wheel_envelope(centre, radius, width, rim_radius, side, steer_lock_deg=0.0, bump_m=0.0, rebound_m=0.0, kingpin=None, n_steer=9, n_travel=5):
    if rim_radius >= radius:
        raise OpError("E_PARAM", "rim radius >= tyre radius", "rim_radius must be smaller than the tyre radius")
    st = envelope_states(centre, radius, width, rim_radius, side, steer_lock_deg, bump_m, rebound_m, kingpin, steer_lock_deg > 0, n_steer, n_travel, 72)
    return {"states": [s for s, _ in st], "points": np.vstack([p for _, p in st]).tolist(), "limits": LIMITS}


def envelope_clearance_report(states, obstacles, min_clearance, ground_z=0.02, radius=0.15):
    """states: from envelope_states; obstacles: list of (name, PolyMesh). Per state: min distance, closest component, where."""
    from .interface import TriGrid, _tris
    T, owner = [], []
    for name, m in obstacles:
        t = _tris(m)
        T.append(t)
        owner += [name] * len(t)
    T = np.vstack(T)
    owner = np.array(owner)
    grid = TriGrid(T, 0.03)
    rows = []
    worst = None
    for s, P in states:
        P = P[P[:, 2] > ground_z]
        # cheap prefilter: only points near any obstacle triangle bbox
        d = np.full(len(P), np.inf)
        who = np.array([""] * len(P), dtype=object)
        for i, p in enumerate(P):
            idx = grid._cand(p - radius, p + radius)
            if not len(idx):
                continue
            from .interface import point_tri_dist
            tt = grid.T[idx]
            dd, _ = point_tri_dist(np.repeat(p[None], len(idx), 0), tt[:, 0], tt[:, 1], tt[:, 2])
            k = int(np.argmin(dd))
            d[i], who[i] = dd[k], owner[idx[k]]
        k = int(np.argmin(d))
        rec = dict(s, min_clearance_m=float(d[k]), closest=str(who[k]), at_m=[round(float(x), 4) for x in P[k]], ok=bool(d[k] >= min_clearance))
        rows.append(rec)
        if worst is None or rec["min_clearance_m"] < worst["min_clearance_m"]:
            worst = rec
    return {"states": rows, "worst": worst, "min_clearance_m": worst["min_clearance_m"] if worst else None, "required_m": min_clearance,
            "all_ok": all(r["ok"] for r in rows), "limits": LIMITS}


@op("package.envelope_clearance", "V", "Clearance of a swept wheel envelope against obstacle meshes per motion state: worst state, closest component and location.",
    params={"centre": {"type": "vec3"}, "radius": {"type": "number", "min": 0.05, "max": 2.0}, "width": {"type": "number", "min": 0.02, "max": 1.0},
            "rim_radius": {"type": "number", "min": 0.02, "max": 1.0}, "side": {"type": "enum", "enum": [1, -1]},
            "obstacles": {"type": "list", "min_items": 1, "doc": "list of meshes (results of earlier steps)"},
            "min_clearance": {"type": "number", "min": 0.0, "max": 0.2, "default": 0.01},
            "steer_lock_deg": {"type": "number", "min": 0.0, "max": 70.0, "default": 0.0},
            "bump_m": {"type": "number", "min": 0.0, "max": 0.5, "default": 0.0}, "rebound_m": {"type": "number", "min": 0.0, "max": 0.5, "default": 0.0},
            "kingpin": {"type": "any", "default": None}},
    returns={"type": "any", "doc": "{states: [...], worst, min_clearance_m, required_m, all_ok, limits}"},
    failure_modes=[{"code": "E_PARAM", "when": "an obstacle is not a mesh", "hint": "pass mesh results"}])
def envelope_clearance(centre, radius, width, rim_radius, side, obstacles, min_clearance=0.01, steer_lock_deg=0.0, bump_m=0.0, rebound_m=0.0, kingpin=None):
    from .mesh import PolyMesh
    for o in obstacles:
        if not isinstance(o, PolyMesh):
            raise OpError("E_PARAM", "an obstacle is not a mesh", "pass mesh results")
    st = envelope_states(centre, radius, width, rim_radius, side, steer_lock_deg, bump_m, rebound_m, kingpin, steer_lock_deg > 0, 5, 3, 48)
    return envelope_clearance_report(st, [(f"obstacle_{i}", o) for i, o in enumerate(obstacles)], min_clearance)


def arch_requirement_report(points, cx, cz, y_band, clearance, angles_deg=np.arange(-10, 191, 5), half_window_deg=2.5):
    """Smallest radius about the lateral axis through (cx, cz) that keeps `clearance` from every envelope point
    whose |y| lies in y_band, per angle window."""
    P = np.asarray(points, float)
    sel = (np.abs(P[:, 1]) >= y_band[0]) & (np.abs(P[:, 1]) <= y_band[1])
    Q = P[sel]
    rho = np.hypot(Q[:, 0] - cx, Q[:, 2] - cz)
    ang = np.degrees(np.arctan2(Q[:, 2] - cz, Q[:, 0] - cx))
    rows = []
    for a in angles_deg:
        m = np.abs(((ang - a + 180) % 360) - 180) <= half_window_deg
        rows.append({"angle_deg": float(a), "required_radius_m": float(rho[m].max() + clearance) if m.any() else None})
    req = [r["required_radius_m"] for r in rows if r["required_radius_m"] is not None]
    return {"axis": [cx, cz], "y_band": list(y_band), "clearance_m": clearance, "per_angle": rows, "required_radius_m": max(req) if req else None}


@op("package.arch_requirement", "A", "Smallest arch / liner radius about a lateral axis that keeps a stated clearance from a swept envelope inside a lateral band, per angle.",
    params={"points": {"type": "polyline3", "doc": "envelope points (package.wheel_envelope)"}, "cx": {"type": "number"}, "cz": {"type": "number"},
            "y_band": {"type": "vec2", "doc": "[|y| min, |y| max] of the band considered"}, "clearance": {"type": "number", "min": 0.0, "max": 0.2}},
    returns={"type": "any", "doc": "{per_angle: [{angle_deg, required_radius_m}], required_radius_m}"},
    failure_modes=[])
def arch_requirement(points, cx, cz, y_band, clearance):
    return arch_requirement_report(points, cx, cz, y_band, clearance)
