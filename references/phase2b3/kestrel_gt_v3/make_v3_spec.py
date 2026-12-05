"""Kestrel GT V3 exterior design specification (Phase 2B.3), authored before any construction.

An original front-engine two-seat coupe. Everything here is analytic design intent written with
numpy + math only: no Foundry lane, vehicle generator (coupe.py / surfacing), V1 / V2 geometry or
earlier benchmark output is imported or consulted. The V1 / V2 package numbers are NOT reused; the
body is a new design: sculpted front fenders whose crests stand above a valley hood, a pinched
concave door waist, strong rear haunches, a fastback greenhouse that tapers in plan, rounded A / C
pillars, a ducktail deck, deep intake boundaries, lamp volumes and real panel seams.

Frame: +X forward, +Y left, +Z up (m); origin on the ground midway between the axles.

The builder receives, per panel, a sampled 4-sided grid of the design surface (u along the panel,
v bottom -> top), plus design curves (belt loop, shut lines, outlines). Held-out validation
sections (stations not used for any grid) measure reference deviation.

    python references/phase2b3/kestrel_gt_v3/make_v3_spec.py
"""
from __future__ import annotations

import functools
import json
import math
from pathlib import Path

import numpy as np

OUT = Path(__file__).with_name("design_spec.json")

# ------------------------------------------------------------------------------------- package
PK = {"length": 4.50, "wheelbase": 2.68, "front_axle_x": 1.34, "rear_axle_x": -1.34, "front_overhang": 0.93, "rear_overhang": 0.89,
      "track_front": 1.630, "track_rear": 1.650, "width_body": 2.00, "height": 1.215, "ground_clearance": 0.120}
TYRES = {"front": {"width": 0.265, "aspect": 0.35, "rim_in": 20}, "rear": {"width": 0.305, "aspect": 0.30, "rim_in": 21}, "static_deflection": 0.008}
X_NOSE, X_TAIL = 1.34 + 0.93, -1.34 - 0.89


def tyre_r(t):
    return t["rim_in"] * 0.0254 / 2 + t["width"] * t["aspect"]


RF, RR = tyre_r(TYRES["front"]), tyre_r(TYRES["rear"])
CZF, CZR = RF - TYRES["static_deflection"], RR - TYRES["static_deflection"]
SUSPENSION = {"front_bump": 0.060, "rear_bump": 0.065, "front_rebound": 0.075, "rear_rebound": 0.080, "steer_lock_deg": 32.0, "min_clearance": 0.010,
              "kingpin": {"inclination_deg": 12.0, "caster_deg": 6.5, "scrub_radius_m": 0.012}}


# ---------------------------------------------------------------- packaging (revision 8): swept wheel envelope
def wheel_envelope(front, n_theta=180, n_steer=13, n_travel=7):
    """Tyre outer surface (tread, shoulders, sidewalls) of the left corner moved through the full steering range
    about the kingpin axis (inclination, caster, scrub) and over rebound..bump. Package arithmetic on the design
    inputs only (no modelling lane)."""
    t = TYRES["front" if front else "rear"]
    r, w, rr = tyre_r(t), t["width"], t["rim_in"] * 0.0254 / 2
    c = np.array([PK["front_axle_x"] if front else PK["rear_axle_x"], PK["track_front" if front else "track_rear"] / 2,
                  r - TYRES["static_deflection"]])
    th = np.linspace(0, 2 * np.pi, n_theta, endpoint=False)
    rings = []
    for y in np.linspace(-w / 2, w / 2, 9):
        e = max(0.0, abs(y) - (w / 2 - 0.03))
        rad = r - (0.03 - math.sqrt(max(0.03 ** 2 - e * e, 0.0)))
        rings.append(np.stack([rad * np.cos(th), np.full_like(th, y), rad * np.sin(th)], 1))
    for y in (-w / 2, w / 2):
        for rad in np.linspace(rr, r - 0.03, 4):
            rings.append(np.stack([rad * np.cos(th), np.full_like(th, y), rad * np.sin(th)], 1))
    base = np.vstack(rings) + c
    kp = SUSPENSION["kingpin"]
    ti, tc = math.tan(math.radians(kp["inclination_deg"])), math.tan(math.radians(kp["caster_deg"]))
    d = np.array([-tc, -ti, 1.0]) / math.sqrt(tc * tc + ti * ti + 1.0)
    G = np.array([c[0] + c[2] * tc, c[1] - kp["scrub_radius_m"], 0.0])
    K = np.array([[0, -d[2], d[1]], [d[2], 0, -d[0]], [-d[1], d[0], 0]])
    steers = np.linspace(-SUSPENSION["steer_lock_deg"], SUSPENSION["steer_lock_deg"], n_steer) if front else [0.0]
    trav = np.linspace(-SUSPENSION["front_rebound" if front else "rear_rebound"], SUSPENSION["front_bump" if front else "rear_bump"], n_travel)
    out = []
    for st in steers:
        a = math.radians(st)
        R = np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * (K @ K)
        for tz in trav:
            out.append((base - G) @ R.T + G + np.array([0.0, 0.0, tz]))
    return np.vstack(out), c


def radial_requirement(P, cx, cz, ylo, yhi, clearance, angles):
    sel = (P[:, 1] >= ylo) & (P[:, 1] <= yhi)
    Q = P[sel]
    rho = np.hypot(Q[:, 0] - cx, Q[:, 2] - cz)
    ang = np.degrees(np.arctan2(Q[:, 2] - cz, Q[:, 0] - cx))
    req = []
    for a in angles:
        m = np.abs(((ang - a + 180) % 360) - 180) <= 2.5
        req.append(float(rho[m].max() + clearance) if m.any() else 0.0)
    return np.array(req)


PACKAGE_MARGIN = 0.003  # design margin on top of the 10 mm clearance
LINER_ANGLES = np.arange(-8.0, 189.0, 4.0)


def _package():
    out = {}
    for front, key in ((True, "front"), (False, "rear")):
        P, c = wheel_envelope(front)
        cz = c[2] + 0.022  # arch centre 22 mm above the static wheel centre (unchanged design input)
        skin = radial_requirement(P, c[0], cz, 0.90, 9.0, SUSPENSION["min_clearance"], LINER_ANGLES)
        out[key] = {"P": P, "c": c, "cz": cz, "skin_req": skin}
    return out


_PKG = _package()
_ARCH_R_REQ = {k: float(v["skin_req"].max()) for k, v in _PKG.items()}
# arch radius: the swept envelope's requirement in the skin band (|y| >= 0.90) plus the design margin, in whole mm
ARCH = {"front": {"cx": 1.34, "cz": round(_PKG["front"]["cz"], 5), "r": math.ceil((_ARCH_R_REQ["front"] + PACKAGE_MARGIN) * 1000) / 1000, "lip": 0.010},
        "rear": {"cx": -1.34, "cz": round(_PKG["rear"]["cz"], 5), "r": math.ceil((_ARCH_R_REQ["rear"] + PACKAGE_MARGIN) * 1000) / 1000, "lip": 0.012}}
PANEL_EDGES = {"gap_m": 0.0035, "edge_radius_m": 0.0018, "flange_depth_m": 0.009, "glazing_flange_m": 0.008}


def _liners():
    """Arch liner per axle (revision 8): a band about the arch axis whose radius per angle clears the swept envelope
    by 10 mm + margin, and never lies inside the skin's rolled arch edge (trim radius + panel-edge inset + roll
    + 2 mm), from 45 mm inboard of the static tyre to 2 mm inboard of the return flange's end."""
    out = {}
    pe = PANEL_EDGES
    for key in ("front", "rear"):
        a, pk = ARCH[key], _PKG[key]
        t = TYRES[key]
        y_in = pk["c"][1] - t["width"] / 2 - 0.045
        req = radial_requirement(pk["P"], a["cx"], a["cz"], y_in, 9.0, SUSPENSION["min_clearance"] + PACKAGE_MARGIN, LINER_ANGLES)
        floor_r = a["r"] + pe["gap_m"] / 2 + pe["edge_radius_m"] + pe["edge_radius_m"] + 0.002
        R = np.maximum(req, floor_r)
        R = np.array([R[max(0, i - 2):i + 3].max() for i in range(len(R))])  # +-8 deg running max, then light smoothing
        R = np.convolve(np.r_[R[:1], R[:1], R, R[-1:], R[-1:]], np.ones(5) / 5, mode="valid")
        R = np.maximum(R, np.maximum(req, floor_r))
        out[key] = {"angles_deg": r6(LINER_ANGLES), "radius_m": r6(R), "y_in_m": round(float(y_in), 4),
                    "outer_edge": "flange end - 2 mm (lip y - flange depth - 0.002)", "envelope_requirement_m": r6(req), "skin_edge_floor_m": round(floor_r, 5)}
    return out


# front fender crest raised over the front wheel (revision 8): hood edges lift into the crest, the side shoulder rides higher
FENDER_CREST = {"x": 1.34, "lift_m": 0.030, "half_length_m": 0.60, "shoulder_lift_m": 0.050, "shoulder_half_length_m": 0.55}

# panel seams (x of the shut lines on the body side) and the centreline stations of the top panels
SEAM = {"fascia_f": 1.81, "door_f": 0.30, "door_r": -0.80, "fascia_r": -1.84}
COWL_X, BACKLIGHT_X = 0.66, -1.06
X_HOOD_NOSE = 2.13   # hood front edge (= fascia top) at the centreline
X_DECK_TAIL = -2.17  # decklid rear edge (= rear fascia top) at the centreline


def smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def bump(t):
    """C1 bump on [-1, 1], 1 at 0."""
    t = np.clip(np.abs(t), 0.0, 1.0)
    return (1 - t * t) ** 2


# ---------------------------------------------------------------------------- side design curves
def shoulder_y(x):
    """Side max (shoulder) half-width: pinched waist between strong fender and haunch volumes."""
    x = np.asarray(x, float)
    return (0.905 + 0.080 * bump((x - 1.30) / 0.80) + 0.098 * bump((x + 1.30) / 0.82) - 0.022 * bump(x / 0.9)
            - 0.030 * smooth((x - 1.85) / 0.4) - 0.035 * smooth((-x - 1.90) / 0.3))


def shoulder_z(x):
    x = np.asarray(x, float)
    return (0.600 + 0.020 * bump((x - 1.30) / 0.62) + 0.035 * bump((x + 1.32) / 0.66) + 0.010 * x / 2.2
            + FENDER_CREST["shoulder_lift_m"] * bump((x - FENDER_CREST["x"]) / FENDER_CREST["shoulder_half_length_m"]))


def concave_depth(x):
    """Inward sculpt of the lower side (concave door / sill), fading out over the arches."""
    x = np.asarray(x, float)
    return 0.026 * bump((x + 0.25) / 1.05) + 0.005


def sill_y(x):
    x = np.asarray(x, float)
    return 0.882 + 0.010 * bump((x + 0.25) / 1.4)


SILL_Z = 0.200


def hood_edge_y(x):
    """Hood side shut line (= fender top edge), converging toward the nose."""
    x = np.asarray(x, float)
    return 0.645 - 0.080 * smooth((x - 1.15) / 1.0)


# hood contour ridges end before the cowl (revision 9): the cabin base loop crosses the hood at the cowl and must be fair
RIDGE_END_X, RIDGE_RUNOUT_M = 0.70, 0.20


def hood_z(x, y):
    """Valley hood with a raised power bulge and two contour ridges; edges rise into the fender crests."""
    x = np.asarray(x, float)
    y = np.abs(np.asarray(y, float))
    zc = 0.628 + 0.195 * smooth((2.22 - x) / 1.50)
    w = hood_edge_y(np.minimum(x, 2.3))
    valley = 0.048 * (y / w) ** 2 * smooth((2.30 - x) / 0.6)
    bulge = 0.014 * bump(y / 0.30) * bump((x - 1.25) / 0.80)
    ridge = (0.0035 * smooth((y - 0.36) / 0.035) - 0.0035 * smooth((y - 0.44) / 0.035)) * smooth((x - RIDGE_END_X) / RIDGE_RUNOUT_M)
    crest = FENDER_CREST["lift_m"] * bump((x - FENDER_CREST["x"]) / FENDER_CREST["half_length_m"]) * np.clip(y / w, 0, 1.2) ** 4
    return zc + valley + bulge + ridge + crest


def deck_width(x):
    """Half-width scale of the rear deck surface (crown / haunch normalisation)."""
    x = np.asarray(x, float)
    return 0.705 - 0.055 * smooth((-x - 1.55) / 0.6)


def deck_edge_y(x):
    """Deck side shut line: follows the deck width, turning inward over its last 0.22 m so it meets the belt
    loop at about 60 deg at the C-pillar base (it ran nearly tangent to the belt there: a 20 deg panel tip)."""
    x = np.asarray(x, float)
    return deck_width(x) - 0.070 * smooth((x + 0.95) / 0.22 + 0.5)


def deck_z(x, y):
    """Rear deck: falls from the backlight base to a ducktail kick-up; haunch crests at the sides."""
    x = np.asarray(x, float)
    y = np.abs(np.asarray(y, float))
    t = np.clip((BACKLIGHT_X - x) / (BACKLIGHT_X - X_DECK_TAIL), 0, 1.2)
    zc = 0.955 - 0.090 * t + 0.032 * smooth((t - 0.76) / 0.24)
    w = deck_width(x)
    crown = -0.026 * (y / w) ** 2
    haunch = 0.026 * (y / w) ** 3 * bump((x + 1.35) / 0.80)
    return zc + crown + haunch


def belt_z(x):
    x = np.asarray(x, float)
    return 0.862 + 0.040 * smooth((-x + 0.2) / 1.3)


BELT_B, BELT_N = 0.780, 6.0


def plan_taper(x):
    """Greenhouse plan taper toward the rear (belt loop and roof)."""
    return 1.0 - 0.065 * smooth((-np.asarray(x, float) - 0.10) / 1.0)


def arch_bottom(x):
    """Bottom edge of the side skin at station x: the wheel-arch lip over the wheels, the sill elsewhere."""
    x = np.asarray(x, float)
    z = np.full(x.shape, SILL_Z)
    for a in ARCH.values():
        d = x - a["cx"]
        za = a["cz"] + np.sqrt(np.maximum(a["r"] ** 2 - d * d, 0))
        z = np.where(np.abs(d) < a["r"], np.maximum(z, za), z)
    return z


def _hermite(p0, p1, t0, t1, s):
    s = np.asarray(s, float)[..., None]
    h00, h10, h01, h11 = 2 * s ** 3 - 3 * s ** 2 + 1, s ** 3 - 2 * s ** 2 + s, -2 * s ** 3 + 3 * s ** 2, s ** 3 - s ** 2
    return h00 * p0 + h10 * t0 + h01 * p1 + h11 * t1


# ------------------------------------------------------------------------------ belt loop first
def _superellipse(theta_deg, a, b, n):
    th = np.radians(theta_deg)
    c, s = np.cos(th), np.sin(th)
    r = (np.abs(c / a) ** n + np.abs(s / b) ** n) ** (-1.0 / n)
    return r * c, r * s


def _psi_to_theta(psi, a, b):
    """Design angle psi (corners at 45 / 135 / 225 / 315) -> polar angle of a loop with half extents a (x), b (y)."""
    psi = np.mod(np.asarray(psi, float), 360.0)
    tc = math.degrees(math.atan2(b, a))
    return np.interp(psi, [0, 45, 135, 225, 315, 360], [0, tc, 180 - tc, 180 + tc, 360 - tc, 360])


def belt_loop_point(psi):
    """Cabin base loop - the mating interface between greenhouse and body, authored first. Its front portion
    (between the A-pillar base points, where it meets the hood shut lines) lies on the hood surface, its sides
    on the belt line, its rear portion (between the C-pillar base points) on the deck surface."""
    xc = 0.5 * (COWL_X + BACKLIGHT_X)
    a = 0.5 * (COWL_X - BACKLIGHT_X)
    th = _psi_to_theta(psi, a, BELT_B)
    dx, dy = _superellipse(th, a, BELT_B, BELT_N)
    x, y = xc + dx, dy * plan_taper(xc + dx)
    ay = np.abs(y)
    front = x > xc
    ye = np.where(front, hood_edge_y(x), deck_edge_y(x))
    zs = np.where(front, hood_z(x, np.minimum(ay, ye)), deck_z(x, np.minimum(ay, ye)))
    w = smooth((ay - ye) / np.maximum(0.985 * BELT_B - ye, 1e-6))
    z = zs * (1 - w) + belt_z(x) * w
    return np.stack([x, y, z], -1), w


def _dense_belt(n=7200):
    psi = np.linspace(0, 360, n + 1)[:-1]
    P, w = belt_loop_point(psi)
    return psi, P, w


@functools.lru_cache(maxsize=None)
def pillar_base_points():
    """psi of the A (front) and C (rear) pillar base points on the left: where the belt loop meets the hood /
    deck shut lines (|y| = edge half-width)."""
    psi, P, w = _dense_belt()
    left = P[:, 1] > 0
    fr = left & (P[:, 0] > 0.5 * (COWL_X + BACKLIGHT_X))
    re = left & ~fr
    dA = np.where(fr, np.abs(P[:, 1] - hood_edge_y(P[:, 0])), np.inf)
    dC = np.where(re, np.abs(P[:, 1] - deck_edge_y(P[:, 0])), np.inf)
    return float(psi[int(np.argmin(dA))]), float(psi[int(np.argmin(dC))])


@functools.lru_cache(maxsize=None)
def top_edge_left(n=1200):
    """Top edge of the left side skin, front seam -> rear seam: hood shut line to the A point, belt loop (A ->
    side -> C), deck shut line to the rear seam. Returns points, top tangent angles and a source label."""
    pA, pC = pillar_base_points()
    xs = np.linspace(SEAM["fascia_f"], 0, 400)
    xs = xs[xs > belt_loop_point(pA)[0][0] + 1e-9]
    yh = hood_edge_y(xs)
    P1 = np.stack([xs, yh, hood_z(xs, yh)], 1)
    psi = np.linspace(pA, pC, 900)
    P2, w2 = belt_loop_point(psi)
    xd = np.linspace(belt_loop_point(pC)[0][0], SEAM["fascia_r"], 400)[1:]
    yd = deck_edge_y(xd)
    P3 = np.stack([xd, yd, deck_z(xd, yd)], 1)
    P = np.vstack([P1, P2, P3])

    def slope(fz, x, y):
        return np.arctan(-(fz(x, y + 1e-4) - fz(x, y - 1e-4)) / 2e-4)
    a1 = slope(hood_z, P1[:, 0], P1[:, 1])
    a_belt = math.radians(62.0)
    front = P2[:, 0] > 0.5 * (COWL_X + BACKLIGHT_X)
    a_surf = np.where(front, slope(hood_z, P2[:, 0], np.minimum(P2[:, 1], hood_edge_y(P2[:, 0]))),
                      slope(deck_z, P2[:, 0], np.minimum(P2[:, 1], deck_edge_y(P2[:, 0]))))
    a2 = a_surf * (1 - w2) + a_belt * w2
    a3 = slope(deck_z, P3[:, 0], P3[:, 1])
    A = np.concatenate([a1, a2, a3])
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    return P, A, s


BETA_MIN_END_EXP = 3.0


def _beta(v, vp, k):
    """Smooth bump on [0, 1] peaking (value 1) at vp; zero with zero slope at both ends for k*min(vp, 1-vp) > 1."""
    k = max(k, BETA_MIN_END_EXP / min(vp, 1 - vp))  # revision 10: end exponents >= 3 (finite curvature at the shut line)
    a, b = k * vp, k * (1 - vp)
    v = np.clip(np.asarray(v, float), 1e-9, 1 - 1e-9)
    return (v / vp) ** a * ((1 - v) / (1 - vp)) ** b


def side_column(B, T, at, v, over_arch):
    """Section of the side skin from bottom point B to top point T (3D): one smooth Hermite base (undercut at the
    bottom, the top tangent continuing into the hood / deck / glass) plus a beta-shaped shoulder that reaches the
    designed side-max half-width, minus a beta-shaped concavity low on the panel. C-infinity in v, and smooth along
    the panel because every input varies smoothly with the station."""
    v = np.asarray(v, float)
    xb = B[0]
    ys, zs = float(shoulder_y(xb)), float(shoulder_z(xb))
    zb, zt = B[2], T[2]
    fr = (zs - zb) / max(zt - zb, 1e-6)
    vs = 0.525 + 0.175 * math.tanh((fr - 0.525) / 0.175)  # smooth clamp into [0.35, 0.70]
    under = math.radians(4.0 + 14.0 * (1 - over_arch))
    L = float(np.linalg.norm(T - B))
    base = _hermite(B, T, np.array([0.0, math.sin(under), math.cos(under)]) * L, np.array([0.0, -math.cos(at), math.sin(at)]) * L * 0.9, v)
    y_at_vs = float(_hermite(B, T, np.array([0.0, math.sin(under), math.cos(under)]) * L, np.array([0.0, -math.cos(at), math.sin(at)]) * L * 0.9, np.array(vs))[1])
    out = base.copy()
    out[..., 1] += (ys - y_at_vs) * _beta(v, vs, 5.0)
    conc = float(concave_depth(xb)) * (1 - 0.65 * over_arch)
    out[..., 1] -= conc * _beta(v, 0.42 * vs + 0.05, 4.0)
    return out


ARCH_FILLET = 0.055


def _bottom_xz(x0, x1, n=2400):
    """Bottom edge of a side panel between seams x0 > x1 in (x, z): sill, filleted corner, vertical arch leg up
    to the arch centre height, the arch, the other leg, fillet, sill - with an 'arch-ness' weight per point
    (1 at the crown, 0 on the sill) used for the lip half-width."""
    pts, wts = [], []
    xs = np.linspace(x0, x1, n)
    arches = [a for a in ARCH.values() if x1 - a["r"] - ARCH_FILLET < a["cx"] < x0 + a["r"] + ARCH_FILLET]
    if not arches:
        return np.stack([xs, np.full(n, SILL_Z)], 1), np.zeros(n)
    a = arches[0]
    cx, cz, r, rf = a["cx"], a["cz"], a["r"], ARCH_FILLET
    # piecewise: sill (x > cx + r + rf), fillet, leg, arch (top half), leg, fillet, sill (x < cx - r - rf)
    seg = []
    xa, xb = cx + r + rf, cx - r - rf
    if x0 > xa:
        t = np.linspace(x0, xa, 200)
        seg.append((np.stack([t, np.full_like(t, SILL_Z)], 1), np.zeros_like(t)))
    th = np.linspace(1.5 * np.pi, np.pi, 40)  # rounded panel corner between sill and front leg, centre (xa, SILL_Z + rf)
    seg.append((np.stack([xa + rf * np.cos(th), SILL_Z + rf + rf * np.sin(th)], 1), np.zeros_like(th)))
    zl = np.linspace(SILL_Z + rf, cz, 30)
    seg.append((np.stack([np.full_like(zl, cx + r), zl], 1), np.zeros_like(zl)))
    ang = np.linspace(0, np.pi, 160)
    seg.append((np.stack([cx + r * np.cos(ang), cz + r * np.sin(ang)], 1), np.sin(ang)))
    zl = np.linspace(cz, SILL_Z + rf, 30)
    seg.append((np.stack([np.full_like(zl, cx - r), zl], 1), np.zeros_like(zl)))
    th = np.linspace(0, -0.5 * np.pi, 40)  # rear leg -> sill, centre (xb, SILL_Z + rf)
    seg.append((np.stack([xb + rf * np.cos(th), SILL_Z + rf + rf * np.sin(th)], 1), np.zeros_like(th)))
    if x1 < xb:
        t = np.linspace(xb, x1, 200)
        seg.append((np.stack([t, np.full_like(t, SILL_Z)], 1), np.zeros_like(t)))
    Q = np.vstack([q for q, _ in seg])
    W = np.concatenate([w for _, w in seg])
    keep = np.concatenate([[True], np.linalg.norm(np.diff(Q, axis=0), axis=1) > 1e-9])
    return Q[keep], W[keep]


def _resample(Q, W, n):
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])
    t = np.linspace(0, d[-1], n)
    return np.stack([np.interp(t, d, Q[:, k]) for k in range(Q.shape[1])], 1), np.interp(t, d, W)


def bottom_point(x):
    """(kept for the seam columns, which lie on the sill)."""
    return np.array([x, float(sill_y(x)), SILL_Z]), 0.0


def side_panel_grid(x0, x1, nu, nv):
    """Grid of a left side panel between seams x0 > x1: bottom and top edges both by arc length."""
    P, A, s = top_edge_left()

    def s_at(x):
        if x >= P[0, 0] - 1e-9:
            return 0.0
        if x <= P[-1, 0] + 1e-9:
            return float(s[-1])
        return float(s[int(np.argmax(P[:, 0] <= x))])
    s0, s1 = s_at(x0), s_at(x1)
    Qb, Wb = _bottom_xz(x0, x1)
    Bxz, wb = _resample(Qb, Wb, nu)
    G = np.zeros((nu, nv, 3))
    vs = np.linspace(0, 1, nv)
    for i, u in enumerate(np.linspace(0, 1, nu)):
        x, zb = Bxz[i]
        yb = float(sill_y(x)) * (1 - wb[i]) + (float(shoulder_y(x)) - 0.004) * wb[i]
        B = np.array([x, yb, zb])
        st = s0 + (s1 - s0) * u
        T = np.array([np.interp(st, s, P[:, k]) for k in range(3)])
        at = float(np.interp(st, s, A))
        G[i] = side_column(B, T, at, vs, float(wb[i] > 0.05) * float(wb[i]))
    return G


def arch_weight(x):
    """Smooth 'over the arch' weight along the body: 1 over an arch centre, 0 clear of the arch and its fillets."""
    x = np.asarray(x, float)
    w = np.zeros(x.shape)
    for a in ARCH.values():
        w = np.maximum(w, 1 - smooth((np.abs(x - a["cx"]) - 0.55 * a["r"]) / (0.45 * a["r"] + ARCH_FILLET)))  # 0 beyond the arch fillets (seams)
    return w


def _top_by_x(x):
    P, A, _ = top_edge_left()
    xr, Pr, Ar = P[::-1, 0], P[::-1], A[::-1]
    return np.array([np.interp(x, xr, Pr[:, k]) for k in range(3)]), float(np.interp(x, xr, Ar))


def side_surface_column(x, v):
    """Section of the continuous side skin at station x, from the sill (bottom) to the top edge; the wheel arch is
    trimmed out of this surface, not built into its boundary."""
    T, at = _top_by_x(x)
    B = np.array([x, float(sill_y(x)), SILL_Z])
    return side_column(B, T, at, v, float(arch_weight(x)))


def side_surface_grid(x0, x1, nu, nv):
    """Untrimmed side skin between seams x0 > x1: vertical sections at uniform stations, bottom on the sill."""
    vs = np.linspace(0, 1, nv)
    return np.array([side_surface_column(x, vs) for x in np.linspace(x0, x1, nu)])


def side_outline(x0, x1, spacing=0.008):
    """Closed trim loop of a side panel on its surface: front seam (top -> sill), sill / filleted arch / sill
    (bottom edge in x-z, lifted onto the surface), rear seam (sill -> top), top edge (rear -> front)."""
    vf = np.linspace(0, 1, 801)
    Qb, _ = _bottom_xz(x0, x1)
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(Qb, axis=0), axis=1))])
    t = np.linspace(0, d[-1], max(int(d[-1] / spacing), 8) + 1)
    bx, bz = np.interp(t, d, Qb[:, 0]), np.interp(t, d, Qb[:, 1])
    bottom = []
    for x, z in zip(bx, bz):
        C = side_surface_column(x, vf)
        k = int(np.argmax(np.diff(C[:, 2]) <= 0)) if np.any(np.diff(C[:, 2]) <= 0) else len(C) - 1  # rising part (the top may roll over)
        assert k > 0 and z <= C[k, 2], "arch point above the rising part of the section"
        C = C[:k + 1]
        bottom.append([x, float(np.interp(z, C[:, 2], C[:, 1])), z])
    bottom = np.array(bottom)

    def seam(x, up):
        C = side_surface_column(x, vf)
        dd = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(C, axis=0), axis=1))])
        tt = np.linspace(0, dd[-1], max(int(dd[-1] / spacing), 4) + 1)
        S = np.stack([np.interp(tt, dd, C[:, k]) for k in range(3)], 1)
        return S if up else S[::-1]
    # top edge: the surface's own top row, arc-length spaced
    xs = np.linspace(x1, x0, 4001)
    Tq = np.array([side_surface_column(x, np.array([1.0]))[0] for x in xs])
    dt = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(Tq, axis=0), axis=1))])
    tt = np.linspace(0, dt[-1], max(int(dt[-1] / spacing), 8) + 1)
    top = np.stack([np.interp(tt, dt, Tq[:, k]) for k in range(3)], 1)
    loop = np.vstack([seam(x0, False)[:-1], bottom[:-1], seam(x1, True)[:-1], top[:-1]])
    keep = np.concatenate([[True], np.linalg.norm(np.diff(loop, axis=0), axis=1) > 1e-7])
    return loop[keep]


# ------------------------------------------------------------------------------------ fascias
def nose_profile(v):
    """(x, z) of the front fascia centreline from the splitter lip (v=0) to the hood front edge (v=1)."""
    v = np.asarray(v, float)
    zt = float(hood_z(X_HOOD_NOSE, 0.0))
    z = 0.150 + (zt - 0.150) * v
    x = 2.262 - 0.020 * v - 0.20 * smooth((v - 0.35) / 0.65) + 0.010 * np.sin(np.pi * np.clip(v / 0.35, 0, 1))
    return x, z


def tail_profile(v):
    v = np.asarray(v, float)
    zt = float(deck_z(X_DECK_TAIL, 0.0))
    z = 0.255 + (zt - 0.255) * v
    x = -2.232 + 0.045 * smooth((0.30 - v) / 0.30) + 0.110 * smooth((v - 0.45) / 0.55)
    return x, z


def _seam_column(front, v):
    P, A, s = top_edge_left()
    x = SEAM["fascia_f"] if front else SEAM["fascia_r"]
    T, at = (P[0], A[0]) if front else (P[-1], A[-1])
    B, oa = bottom_point(x)
    return side_column(B, T, at, np.atleast_1d(v), oa)


FASCIA_N = {"front": 2.25, "rear": 2.4}
# revision 10: shared boundaries. The fascia leaves each side seam along the side skin's own station tangent, and its
# top band turns into the hood / deck tangent plane at the shut line (G1 on both interfaces, gap and edge unchanged).
FASCIA_SEAM_FADE_RAD = 0.45   # phi over which the side-seam tangent continuation fades out
FASCIA_TOP_BAND = 0.30        # v band (from the top) over which the fascia turns into the hood / deck tangent plane
FASCIA_TOP_SPEED = 0.5        # shut-line tangent length relative to the base fascia's (sets how far the hood plane runs on)
FASCIA_TOP_FADE_RAD = 0.30    # phi from each seam over which the top-band turn fades in (the side skin is already tangent there)


@functools.lru_cache(maxsize=None)
def _seam_dx(front, nv=401):
    """d(side skin)/dx at the fascia seam station, sampled in v: one-sided from inside the side skin (its top edge
    starts at the seam station, so a central difference would straddle the end of the authored edge)."""
    x, h = SEAM["fascia_f" if front else "fascia_r"], (1e-3 if front else -1e-3)
    v = np.linspace(0, 1, nv)
    return v, (side_surface_column(x, v) - side_surface_column(x - h, v)) / h


def _fascia_base(front, phi, v):
    """Superellipse wrap from the right seam (phi = pi) round the end to the left seam (phi = 0), continuing the
    side skin's station tangent across each seam; top edge corrected onto the hood / deck surface."""
    phi = np.asarray(phi, float)
    v = np.asarray(v, float)
    n = FASCIA_N["front" if front else "rear"]
    c, s = np.cos(phi), np.sin(phi)
    ex = np.abs(s) ** (2 / n)
    ey = np.sign(c) * np.abs(c) ** (2 / n)
    g = 1 - smooth(np.minimum(phi, np.pi - phi) / FASCIA_SEAM_FADE_RAD)
    vt, D = _seam_dx(front)

    def wrap(vv):
        S = _seam_column(front, vv.ravel()).reshape(vv.shape + (3,))
        xe, ze = nose_profile(vv) if front else tail_profile(vv)
        x = S[..., 0] + (xe - S[..., 0]) * ex
        dx = x - S[..., 0]
        dy = np.interp(vv, vt, D[:, 1]) * dx * g
        dz = np.interp(vv, vt, D[:, 2]) * dx * g
        y = S[..., 1] * ey + np.sign(c) * dy
        z = S[..., 2] + (ze - S[..., 2]) * np.abs(s) ** 1.6 + dz
        return x, y, z
    x, y, z = wrap(v)
    x1, y1, z1 = wrap(np.ones_like(v))
    fz = hood_z if front else deck_z
    z = z + (fz(x1, y1) - z1) * v ** 3
    return np.stack([x, y, z], -1)


def fascia_point(front, phi, v):
    """Fascia surface. The top edge is the hood / decklid shut line and lies on the hood / deck surface; across it
    the fascia is tangent to the hood / deck: over the top band its v-derivative at the edge is turned from the base
    value Fb to T = -FASCIA_TOP_SPEED |Fb| u (u: the hood / deck's in-plane direction normal to the edge, pointing
    off the panel), blended by q(v) = -(1 - v) t^2, t = (v - v0) / (1 - v0) (q(1) = 0, q'(1) = 1, q(v0) = q'(v0) = 0)."""
    phi = np.asarray(phi, float)
    v = np.asarray(v, float)
    F = _fascia_base(front, phi, v)
    e = 1e-5
    one = np.ones_like(v)
    E = _fascia_base(front, phi, one)
    Fb = (E - _fascia_base(front, phi, one - e)) / e
    tE = _fascia_base(front, np.clip(phi + e, 0, np.pi), one) - _fascia_base(front, np.clip(phi - e, 0, np.pi), one)
    fz = hood_z if front else deck_z
    gx = (fz(E[..., 0] + e, E[..., 1]) - fz(E[..., 0] - e, E[..., 1])) / (2 * e)
    gy = (fz(E[..., 0], E[..., 1] + e) - fz(E[..., 0], E[..., 1] - e)) / (2 * e)
    nrm = np.stack([-gx, -gy, np.ones_like(gx)], -1)
    u = np.cross(tE, nrm)
    u /= np.linalg.norm(u, axis=-1, keepdims=True)
    off = E[..., :2] - np.array([COWL_X if front else BACKLIGHT_X, 0.0])
    u *= np.sign((u[..., :2] * off).sum(-1))[..., None]
    T = -FASCIA_TOP_SPEED * np.linalg.norm(Fb, axis=-1, keepdims=True) * u
    v0 = 1 - FASCIA_TOP_BAND
    t = np.clip((v - v0) / (1 - v0), 0, 1)
    q = -(1 - v) * t * t
    w = smooth(np.minimum(phi, np.pi - phi) / FASCIA_TOP_FADE_RAD)
    return F + (w * q)[..., None] * (T - Fb)


def fascia_mean_normal(front, outline, nphi=241, nv=81):
    """Mean outward unit normal of the analytic fascia over an outline's points (each point's nearest
    (phi, v) on a dense parameter grid, normal from central differences). Used as the die-draw
    direction of a pocket or duct (revision 6)."""
    ph, vv = np.meshgrid(np.linspace(0.0, np.pi, nphi), np.linspace(0.0, 1.0, nv), indexing="ij")
    G = fascia_point(front, ph, vv)
    O = np.asarray(outline, float)
    k = np.argmin(((G.reshape(-1, 3)[None] - O[:, None]) ** 2).sum(2), axis=1)
    pi_, vi_ = np.unravel_index(k, ph.shape)
    e = 1e-4
    p0, v0 = ph[pi_, vi_], vv[pi_, vi_]
    Su = fascia_point(front, np.clip(p0 + e, 0, np.pi), v0) - fascia_point(front, np.clip(p0 - e, 0, np.pi), v0)
    Sv = fascia_point(front, p0, np.clip(v0 + e, 0, 1)) - fascia_point(front, p0, np.clip(v0 - e, 0, 1))
    n = np.cross(Su, Sv)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    P = fascia_point(front, p0, v0)
    n *= np.sign(((P - np.array([0.0, 0.0, 0.55])) * n).sum(1))[:, None]
    m = n.mean(0)
    return m / np.linalg.norm(m)


def fascia_top_edge(front, t):
    """Shut line between a fascia and the hood / decklid, t = -1 (right seam) .. +1 (left seam)."""
    t = np.asarray(t, float)
    phi = np.arccos(np.clip(np.sign(t) * np.abs(t) ** (FASCIA_N["front" if front else "rear"] / 2), -1, 1))
    return fascia_point(front, phi, np.ones_like(t))


# ------------------------------------------------------------------------------ hood / decklid
def _coons_top(front, ns=33, nt=33):
    """Hood / decklid in plan as a Coons patch of its four shut lines (fascia edge, two side shut lines, belt-loop
    portion between the pillar base points); z from the hood / deck surface (every edge lies on it)."""
    pA, pC = pillar_base_points()
    def by_arc(Q, n):
        d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])
        tt = np.linspace(0, d[-1], n)
        return np.stack([np.interp(tt, d, Q[:, k]) for k in range(Q.shape[1])], 1)
    F = by_arc(fascia_top_edge(front, np.linspace(-1, 1, 1601))[:, :2], nt)
    p0 = pA if front else pC
    psi = np.linspace(-p0, p0, 1601) if front else np.linspace(360 - p0, p0, 1601)
    R = by_arc(belt_loop_point(psi)[0][:, :2], nt)  # right -> left
    if not front:
        pass
    sR = np.linspace(0, 1, ns)
    xa, xb = F[0, 0], R[0, 0]
    xs = xa + (xb - xa) * sR
    fe = hood_edge_y if front else deck_edge_y
    Lft = np.stack([xs, fe(xs)], 1)
    Rgt = np.stack([xs, -fe(xs)], 1)
    G = np.zeros((ns, nt, 2))
    for i, s_ in enumerate(sR):
        for j, tj in enumerate(np.linspace(0, 1, nt)):
            G[i, j] = ((1 - s_) * F[j] + s_ * R[j] + (1 - tj) * Rgt[i] + tj * Lft[i]
                       - ((1 - s_) * (1 - tj) * F[0] + (1 - s_) * tj * F[-1] + s_ * (1 - tj) * R[0] + s_ * tj * R[-1]))
    fz = hood_z if front else deck_z
    return np.concatenate([G, fz(G[..., 0], G[..., 1])[..., None]], -1)


def top_outline(front, spacing=0.008):
    """Closed hood / decklid shut-line loop (fascia edge, left side, belt portion, right side), arc-length
    resampled; z on the hood / deck surface. Only the two pillar-base corners are real corners, so the panel
    is a trimmed region of its design surface rather than a four-sided patch (a Coons map would put two of
    its corners on the smooth fascia-to-side transition and collapse there)."""
    G = _coons_top(front, 129, 129)
    Q = np.vstack([G[0, :-1], G[:-1, -1], G[-1, ::-1][:-1], G[::-1, 0][:-1]])
    q = np.vstack([Q, Q[:1]])
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q[:, :2], axis=0), axis=1))])
    n = int(round(d[-1] / spacing))
    t = np.linspace(0, d[-1], n + 1)[:-1]
    # keep the two real corners as samples
    pA = [float(d[k]) for k in (len(G[0]) - 1 + len(G) - 1, len(G[0]) - 1 + 2 * (len(G) - 1))]
    t = np.unique(np.concatenate([t, pA]))
    t = t[np.concatenate([[True], np.diff(t) > 0.35 * spacing])]
    xy = np.stack([np.interp(t, d, q[:, 0]), np.interp(t, d, q[:, 1])], 1)
    fz = hood_z if front else deck_z
    return np.concatenate([xy, fz(xy[:, 0], xy[:, 1])[:, None]], 1)


def top_surface_grid(front, nx=49, ny=41, margin=0.035):
    """Design surface (hood_z / deck_z) sampled on a plan rectangle covering the outline plus a margin."""
    L = top_outline(front)
    x = np.linspace(L[:, 0].min() - margin, L[:, 0].max() + margin, nx)
    ym = float(np.abs(L[:, 1]).max()) + margin
    y = np.linspace(-ym, ym, ny)
    X, Y = np.meshgrid(x, y, indexing="ij")
    fz = hood_z if front else deck_z
    return np.stack([X, Y, fz(X, Y)], -1)


# ------------------------------------------------------------------------------------- cabin
CAB = {"cowl_x": COWL_X, "backlight_x": BACKLIGHT_X, "roof": {"x0": 0.02, "x1": -0.66, "half_w": 0.560, "n": 4.4, "z": 1.215, "crown": 0.030},
       "belt_n": 5.5, "bulge": {"front": 0.020, "side": 0.030, "rear": 0.050, "corner": 0.026},
       "segments_deg": {"front": [-35, 35], "corner_FL": [35, 55], "left": [55, 125], "corner_RL": [125, 145], "rear": [145, 215],
                        "corner_RR": [215, 235], "right": [235, 305], "corner_FR": [305, 325]},
       "ring_order": ["front", "corner_FL", "left", "corner_RL", "rear", "corner_RR", "right", "corner_FR"]}


def roof_point(psi):
    r = CAB["roof"]
    xc, a, b = 0.5 * (r["x0"] + r["x1"]), 0.5 * (r["x0"] - r["x1"]), r["half_w"]
    th = _psi_to_theta(psi, a, b)
    dx, dy = _superellipse(th, a, b, r["n"])
    z = r["z"] - r["crown"] * ((dy / b) ** 2 * 0.7 + (dx / a) ** 2 * 0.3)
    return np.stack([xc + dx, dy * plan_taper(xc + dx), z], -1)


def _bulge(psi):
    """Outward tumblehome bulge (m) around the ring: the authored value at each segment centre (segments are
    45 deg apart), blended with smoothstep between neighbouring centres, so it is C1 in psi (revision 5)."""
    seg = CAB["segments_deg"]
    order = CAB["ring_order"]
    cen = np.array([np.mod(0.5 * (seg[n][0] + seg[n][1]), 360.0) for n in order])
    val = np.array([CAB["bulge"]["corner" if n.startswith("corner") else n if n in ("front", "rear") else "side"] for n in order])
    k = np.argsort(cen)
    cen, val = cen[k], val[k]
    psi = np.mod(np.asarray(psi, float), 360.0)
    cc = np.concatenate([cen, [cen[0] + 360.0]])
    vv = np.concatenate([val, [val[0]]])
    p = np.where(psi < cen[0], psi + 360.0, psi)
    i = np.clip(np.searchsorted(cc, p, side="right") - 1, 0, len(cen) - 1)
    t = (p - cc[i]) / (cc[i + 1] - cc[i])
    return vv[i] + (vv[i + 1] - vv[i]) * smooth(t)


def cabin_point(psi, v):
    psi = np.asarray(psi, float)
    v = np.asarray(v, float)
    B = belt_loop_point(psi)[0]
    R = roof_point(psi)
    # tumblehome / windshield rake: straight blend plus an outward bulge that is zero at both ends
    P = B + (R - B) * v[..., None] if np.ndim(v) else B + (R - B) * v
    plan = np.stack([B[..., 0] - 0.5 * (COWL_X + BACKLIGHT_X), B[..., 1], np.zeros_like(B[..., 1])], -1)
    plan /= np.maximum(np.linalg.norm(plan, axis=-1, keepdims=True), 1e-9)
    bl = _bulge(psi) * np.sin(np.pi * v) * (1 - 0.25 * v)
    return P + plan * (bl[..., None] if np.ndim(bl) else bl)


def cabin_segment(seg, u, v):
    p0, p1 = CAB["segments_deg"][seg]
    return cabin_point(p0 + (p1 - p0) * np.asarray(u, float), v)


# --------------------------------------------------------------------------------- outlines
def rounded_rect(u0, u1, v0, v1, ru, rv, n=900, skew=0.0, taper=0.0):
    pts = []
    cs = [(u1 - ru, v0 + rv, -90), (u1 - ru, v1 - rv, 0), (u0 + ru, v1 - rv, 90), (u0 + ru, v0 + rv, 180)]
    for k, (cu, cv, a0) in enumerate(cs):
        for i in range(24):
            a = math.radians(a0 + 90 * i / 24)
            pts.append((cu + ru * math.cos(a), cv + rv * math.sin(a)))
        nu, nv = cs[(k + 1) % 4][:2]
        a1 = math.radians(a0 + 90)
        p0 = (cu + ru * math.cos(a1), cv + rv * math.sin(a1))
        p1 = (nu + ru * math.cos(a1), nv + rv * math.sin(a1))
        for i in range(30):
            t = i / 30
            pts.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
    P = np.array(pts)
    vm = 0.5 * (v0 + v1)
    P[:, 0] += skew * (P[:, 1] - vm) + taper * (P[:, 1] - vm) * (P[:, 0] - 0.5 * (u0 + u1)) / max(u1 - u0, 1e-9)
    q = np.vstack([P, P[:1]])
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
    t = np.linspace(0, d[-1], n + 1)[:-1]
    return np.stack([np.interp(t, d, q[:, 0]), np.interp(t, d, q[:, 1])], 1)


def projected_outline(front, centre_uv, width, height, radius, skew_deg=0.0, n=900):
    """Feature outline authored as a rounded rectangle (metres, true corner radius) in the plane facing the
    feature (normal of the fascia at its centre, horizontal first axis), projected onto the fascia surface
    along that normal. Authoring in (phi, v) instead would shear the corners where the fascia's parameter
    lines meet at an acute angle (about 38 deg near its top edge)."""
    pc, vc = centre_uv
    def F(ph, v):
        return np.asarray(fascia_point(front, np.asarray(ph, float), np.asarray(v, float)), float).reshape(np.shape(ph) + (3,))
    e = 1e-5
    C = F(np.array(pc), np.array(vc))
    Su = (F(np.array(pc + e), np.array(vc)) - C) / e
    Sv = (F(np.array(pc), np.array(vc + e)) - C) / e
    nrm = np.cross(Su, Sv)
    nrm /= np.linalg.norm(nrm)
    if np.dot(nrm, np.array([C[0], C[1], 0.0])) < 0:
        nrm = -nrm
    e1 = np.cross([0.0, 0.0, 1.0], nrm)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(nrm, e1)
    q = rounded_rect(-width / 2, width / 2, -height / 2, height / 2, radius, radius, n=n)
    q[:, 0] += math.tan(math.radians(skew_deg)) * q[:, 1]
    ph, vv = np.full(len(q), float(pc)), np.full(len(q), float(vc))
    for _ in range(40):
        P = F(ph, vv)
        r = q - np.stack([(P - C) @ e1, (P - C) @ e2], 1)
        Pu, Pv = (F(ph + e, vv) - P) / e, (F(ph, vv + e) - P) / e
        J = np.stack([np.stack([Pu @ e1, Pv @ e1], 1), np.stack([Pu @ e2, Pv @ e2], 1)], 1)  # (n,2,2)
        step = np.linalg.solve(J, r[..., None])[..., 0]
        ph, vv = ph + step[:, 0], vv + step[:, 1]
        if np.abs(r).max() < 1e-9:
            break
    P = F(ph, vv)
    assert np.abs(np.stack([(P - C) @ e1, (P - C) @ e2], 1) - q).max() < 1e-7, "outline projection did not converge"
    return P, {"centre_uv": [round(float(pc), 6), round(float(vc), 6)], "frame_normal": r6(nrm), "width_m": width, "height_m": height,
               "corner_radius_m": radius, "skew_deg": skew_deg, "uv_range": [r6([ph.min(), ph.max()]), r6([vv.min(), vv.max()])]}


def r6(a):
    return np.round(np.asarray(a, float), 6).tolist()


# ------------------------------------------------------------------------------------- build
def main():
    panels = {}
    nv = 25
    for nm, (xa, xb) in (("fender_L", (SEAM["fascia_f"], SEAM["door_f"])), ("quarter_L", (SEAM["door_r"], SEAM["fascia_r"]))):
        panels[nm] = {"grid": side_surface_grid(xa, xb, 81, nv), "outline_3d": side_outline(xa, xb), "lane": "C", "kind": "side_trimmed",
                      "construction": "trimmed region of the continuous side skin (sill to top edge); the wheel arch and its fillets are the trim"}
    panels["door_L"] = {"grid": side_panel_grid(SEAM["door_f"], SEAM["door_r"], 37, nv), "lane": "C", "kind": "side"}
    vv = np.linspace(0, 1, nv)
    # one symmetric patch per fascia, right seam -> left seam (phi = pi -> 0): spans the centreline without a seam
    def arc_phis(front, a, b, n):
        ph = np.linspace(a, b, 2001)
        M = fascia_point(front, ph, np.full(ph.shape, 0.5))
        d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(M, axis=0), axis=1))])
        return np.interp(np.linspace(0, d[-1], n), d, ph)
    panels["fascia_front"] = {"grid": np.array([[fascia_point(True, p, v) for v in vv] for p in arc_phis(True, np.pi, 0, 61)]), "lane": "C", "kind": "fascia"}
    panels["fascia_rear"] = {"grid": np.array([[fascia_point(False, p, v) for v in vv] for p in arc_phis(False, 0, np.pi, 61)]), "lane": "C", "kind": "fascia"}
    for nm, fr in (("hood", True), ("decklid", False)):
        panels[nm] = {"grid": top_surface_grid(fr), "outline_3d": top_outline(fr), "lane": "C", "kind": "top_trimmed",
                      "construction": "trimmed region of the design surface bounded by the shut-line loop (two real corners at the pillar bases)"}
    cab = {}
    for seg in CAB["ring_order"]:
        nu = 21 if seg.startswith("corner") else 49
        U, V = np.meshgrid(np.linspace(0, 1, nu), np.linspace(0, 1, 25), indexing="ij")
        cab[seg] = {"grid": r6(cabin_segment(seg, U, V))}
    psi = np.linspace(0, 360, 721)[:-1]
    belt = belt_loop_point(psi)[0]
    pA, pC = pillar_base_points()
    roof = roof_point(psi)
    # glazing outlines in each cabin face's (u, v) -> 3D
    gl = []
    w = rounded_rect(0.08, 0.92, 0.07, 0.90, 0.08, 0.10)
    gl.append({"name": "windshield", "face": "front", "outline_3d": r6(cabin_segment("front", w[:, 0], w[:, 1])), "flange_depth": 0.009,
               "draft_deg": 0.0, "entry_radius": 0.003})
    for side in ("left", "right"):
        uv = rounded_rect(0.07, 0.86, 0.10, 0.86, 0.06, 0.10, skew=0.0)
        uv[:, 0] = uv[:, 0] + (0.16 * (uv[:, 1] - 0.10)) * smooth((uv[:, 0] - 0.30) / 0.40) * (1 if side == "left" else -1) * (1 if side == "left" else 1)
        if side == "right":
            uv[:, 0] = 1 - uv[:, 0]
            uv = uv[::-1]
        gl.append({"name": f"side_{side}", "face": side, "outline_3d": r6(cabin_segment(side, uv[:, 0], uv[:, 1])), "flange_depth": 0.008,
                   "draft_deg": 0.0, "entry_radius": 0.003})
    U = rounded_rect(1.48, 2.32, 0.10, 0.86, 0.08, 0.12, n=1000)  # backlight wraps corner_RL / rear / corner_RR (psi / 100)
    gl.append({"name": "backlight", "face": "corner_RL+rear+corner_RR", "outline_3d": r6(cabin_point(U[:, 0] * 100.0, U[:, 1])), "flange_depth": 0.008,
               "draft_deg": 0.0, "entry_radius": 0.003, "spans_seams": 2})
    # fascia features (left half authored; the builder mirrors): (phi, v) outlines on the fascia surface
    def fo(front, uv):
        return r6(np.array([fascia_point(front, p, v) for p, v in uv]))
    HL = projected_outline(True, (0.62, 0.79), 0.42, 0.115, 0.028, 12.0)
    TL = projected_outline(False, (0.54, 0.80), 0.34, 0.100, 0.024, 0.0)
    feats = {
        "grille": {"panel": "fascia_front", "kind": "through", "depth": 0.070, "entry_radius": 0.006, "draft_deg": 3.0, "centred": True,
                   "outline_3d": fo(True, np.stack([np.pi / 2 + (rounded_rect(-0.33, 0.33, 0.10, 0.44, 0.06, 0.05)[:, 0]), rounded_rect(-0.33, 0.33, 0.10, 0.44, 0.06, 0.05)[:, 1]], 1)),
                   "insert": "lane A hex mesh grille"},
        "side_intake_L": {"panel": "fascia_front", "kind": "through", "depth": 0.060, "entry_radius": 0.005, "draft_deg": 3.0,
                          "outline_3d": fo(True, rounded_rect(0.28, 0.72, 0.10, 0.40, 0.05, 0.05, taper=-0.15)), "insert": "lane A slats"},
        "headlamp_L": {"panel": "fascia_front", "kind": "recess", "depth": 0.075, "entry_radius": 0.004, "draft_deg": 6.0, "floor_radius": 0.010,
                       "outline_3d": r6(HL[0]), "outline_authoring": HL[1], "lens": True,
                       "contents": ["projector x2 (lane A)", "light guide DRL tube (lane A swept)"]},
        "taillamp_L": {"panel": "fascia_rear", "kind": "recess", "depth": 0.060, "entry_radius": 0.004, "draft_deg": 6.0, "floor_radius": 0.008,
                       "outline_3d": r6(TL[0]), "outline_authoring": TL[1], "lens": True,
                       "contents": ["light guide bar (lane A swept)"]},
        "diffuser": {"panel": "fascia_rear", "kind": "through", "depth": 0.090, "entry_radius": 0.006, "draft_deg": 2.0, "centred": True,
                     "outline_3d": fo(False, np.stack([np.pi / 2 + rounded_rect(-0.45, 0.45, 0.06, 0.30, 0.05, 0.04)[:, 0], rounded_rect(-0.45, 0.45, 0.06, 0.30, 0.05, 0.04)[:, 1]], 1)),
                     "insert": "lane A diffuser strakes + exhaust tips"},
        "door_handle_L": {"panel": "door_L", "kind": "recess", "depth": 0.032, "entry_radius": 0.004, "draft_deg": 4.0, "floor_radius": 0.006,
                          "outline_x_z_centre": [-0.30, 0.745], "size": [0.150, 0.052], "corner_radius": 0.016,
                          "note": "2B.2.4 revised handle section (>= 25 mm flat floor)"},
    }
    for nm_, f_ in feats.items():  # revision 6: fascia pockets and ducts are drawn along one die direction
        if f_["panel"].startswith("fascia"):
            f_["draw_direction"] = r6(fascia_mean_normal(f_["panel"] == "fascia_front", f_["outline_3d"]))
    # prospective interface contracts: where two parts are designed to meet and how deep (from part geometry,
    # authored before any intersection measurement of V3)
    def bbox(pts, grow, back=0.0):
        P = np.asarray(pts, float)
        lo, hi = P.min(0) - grow, P.max(0) + grow
        if back:
            lo[0] -= back if P[:, 0].mean() > 0 else 0.0
            hi[0] += back if P[:, 0].mean() < 0 else 0.0
        return {"type": "aabb", "lo": r6(lo), "hi": r6(hi), "mirror_y": True}
    bl = belt[belt[:, 1] > 0]
    mb = bl[int(np.argmin(np.abs(bl[:, 0] - (SEAM["door_f"] - 0.12))))] + np.array([0.0, 0.0, 0.03])
    rim_r = {k: v["rim_in"] * 0.0127 for k, v in TYRES.items() if k in ("front", "rear")}
    # revision 7: prospective assembly parameters and clearance contracts (authored before rebuilding)
    assembly = {
        "lamps": {"lens_seat_depth_m": 0.005, "lens_clearance_m": 0.0006, "guide_radius_m": 0.0045, "guide_depth_frac": 0.40,
                  "guide_wall_clearance_m": 0.002, "projector_depth_frac": 0.55, "projector_lens_gap_m": 0.005,
                  "note": "lens rim 5 mm down the pocket's draw direction (below the 4 mm entry radius), 0.6 mm shadow gap to the pocket wall "
                          "(gasket not modelled); light guide 40 % down the pocket with 2 mm surface clearance to its walls"},
        "glazing": {"seat_depth_m": 0.004, "clearance_m": 0.0006,
                    "note": "pane edge 4 mm into the 8-9 mm bonding flange (below the 3 mm entry radius), 0.6 mm from the flange wall"},
        "slats": {"back_m": 0.040, "embed_m": 0.002, "note": "slats 40 mm behind the duct rim, wall to wall, ends embedded 2 mm (bonded)"},
        "mirror": {"stalk_z_offset_m": -0.016, "note": "stalk box centre 16 mm below the housing base point (belt + 30 mm): stalk spans belt "
                                                       "+7 .. +21 mm, below the side glass (lower edge belt + 33 mm), root still in the sail"},
    }
    clearances = [
        {"name": "lens~pocket", "a": "*lamp_?_lens", "b": "fascia_*", "min_m": 0.0004, "max_m": 0.0015,
         "reason": "lens sits in the pocket with a shadow gap: no contact, rim within 1.5 mm of the surrounding surface (V3_C8)",
         "derivation": "prospective: 0.6 mm nominal gap (assembly.lamps), tolerance 0.2 mm"},
        {"name": "light_guide~pocket", "a": "*lamp_?_light_guide", "b": "fascia_*", "min_m": 0.0015,
         "reason": "the light-guide tube clears the pocket walls and floor", "derivation": "prospective: 2.0 mm nominal surface clearance, tolerance 0.5 mm"},
        {"name": "projector~pocket", "a": "headlamp_?_projector_?", "b": "fascia_front", "min_m": 0.003,
         "reason": "projector lenses clear the pocket", "derivation": "prospective: projector diameter 44 mm inside a 115 mm pocket"},
        {"name": "projector~lens", "a": "headlamp_?_projector_?", "b": "headlamp_?_lens", "min_m": 0.003,
         "reason": "projectors sit behind the lens", "derivation": "prospective: projector set back along the draw axis to a 5 mm nominal gap behind the real lens (assembly.lamps), tolerance 2 mm"},
        {"name": "projector~light_guide", "a": "headlamp_?_projector_?", "b": "headlamp_?_light_guide", "min_m": 0.0015,
         "reason": "projectors clear the light guide", "derivation": "prospective"},
        {"name": "side_glass~mirror_stalk", "a": "glass_side_*", "b": "mirror_stalk_?", "min_m": 0.003,
         "reason": "the mirror stalk passes below the side glass", "derivation": "prospective: stalk top belt + 21 mm, glass lower edge belt + 33 mm (minus seat); 3 mm minimum"},
        {"name": "glazing~aperture", "a": "glass_*", "b": "greenhouse", "min_m": 0.0004,
         "reason": "panes sit in their bonding flanges without touching the flange wall", "derivation": "prospective: 0.6 mm nominal (assembly.glazing)"},
    ]
    interfaces = [
        {"name": "brake_disc~caliper", "a": "brake_disc_??", "b": "caliper_??", "kind": "seated",
         "region": {"type": "wheel_band", "r": [round(min(rim_r.values()) - 0.045 - 0.100, 4), round(max(rim_r.values()) - 0.045 + 0.010, 4)], "half_width": 0.05},
         "max_depth_m": 0.0629, "reason": "caliper modelled straddling the disc (wheel package simplification)",
         "derivation": "prospective: same library disc / caliper parts and 20 / 21 in rims as V2; band = disc outer radius - 100 mm ... + 10 mm; depth limit carried from the V2 contract for these parts"},
        {"name": "mirror_stalk~mirror_housing", "a": "mirror_stalk_?", "b": "mirror_housing_?", "kind": "bonded",
         "region": {"type": "aabb", "lo": r6(mb + [-0.070, 0.000, -0.027]), "hi": r6(mb + [-0.010, 0.115, 0.006]), "mirror_y": True},
         "max_depth_m": 0.05, "reason": "stalk end bonded inside the housing", "derivation": "prospective: stalk box 50 x 130 x 14 mm ending inside the housing; depth bounded by the box length in the housing"},
        {"name": "mirror_stalk~greenhouse", "a": "mirror_stalk_?", "b": "greenhouse", "kind": "bonded",
         "region": {"type": "aabb", "lo": r6(mb + [-0.070, -0.030, -0.027]), "hi": r6(mb + [-0.010, 0.025, 0.006]), "mirror_y": True},
         "max_depth_m": 0.025, "reason": "stalk root bonded into the greenhouse base (sail)", "derivation": "prospective: root 20 mm inboard of the belt point"},
        {"name": "grille_slats~fascia_front", "a": "grille_slat_*", "b": "fascia_front", "kind": "bonded",
         "region": bbox(feats["grille"]["outline_3d"], 0.015, back=0.09), "max_depth_m": 0.012,
         "reason": "slat ends bonded into the grille duct walls", "derivation": "prospective: slats span the opening 40 mm behind its rim, ends embedded 2 mm (assembly.slats); depth <= 3 x slat thickness"},
        {"name": "intake_slats~fascia_front", "a": "side_intake_?_slat_*", "b": "fascia_front", "kind": "bonded",
         "region": bbox(feats["side_intake_L"]["outline_3d"], 0.015, back=0.09), "max_depth_m": 0.012,
         "reason": "slat ends bonded into the intake duct walls", "derivation": "prospective: as the grille slats"},
        {"name": "splitter~fascia_front", "a": "splitter", "b": "fascia_front", "kind": "bonded",
         "region": {"type": "aabb", "lo": [1.55, 0.0, 0.11], "hi": [2.35, 1.0, 0.23], "mirror_y": True}, "max_depth_m": 0.05,
         "reason": "splitter root bonded under the fascia bottom edge", "derivation": "prospective: splitter section starts 50 mm behind the fascia bottom edge"},
    ]
    # held-out validation sections (stations used by no grid column)
    val = {}
    for x in (1.55, 0.31, -0.93, -1.62):  # side-skin sections at stations used by no grid column
        val[f"side_x{x:+.2f}"] = r6(side_surface_column(x, np.linspace(0.03, 0.97, 30)))
    xh = np.linspace(X_HOOD_NOSE - 0.03, COWL_X + 0.03, 30)
    val["hood_centreline"] = r6(np.stack([xh, 0 * xh, hood_z(xh, 0 * xh)], 1))
    xd = np.linspace(BACKLIGHT_X - 0.03, X_DECK_TAIL + 0.03, 30)
    val["deck_centreline"] = r6(np.stack([xd, 0 * xd, deck_z(xd, 0 * xd)], 1))
    val["hood_cross_x1.05"] = r6(np.stack([np.full(25, 1.05), np.linspace(-0.55, 0.55, 25), hood_z(np.full(25, 1.05), np.linspace(-0.55, 0.55, 25))], 1))
    val["nose_centreline"] = r6(np.array([fascia_point(True, np.pi / 2, v) for v in np.linspace(0.05, 0.95, 20)]))
    spec = {
        "schema": "aaa-foundry/automotive-design-spec/3", "design_id": "zp_kestrel_gt_v3", "name": "ZeroPulse Kestrel GT V3",
        "description": "Original front-engine two-seat coupe: sculpted fender crests over a valley hood, pinched concave door waist, strong rear "
                       "haunches, tapering fastback greenhouse with rounded pillars, ducktail deck, deep intakes, lamp volumes, real panel seams.",
        "provenance": "Authored analytically by references/phase2b3/kestrel_gt_v3/make_v3_spec.py before any construction (numpy + math only). "
                      "Private owner references were used only as artistic targets (proportion and surface character); none is reproduced, "
                      "traced or committed. No manufacturer design is reproduced.",
        "revisions": [{"rev": 1, "what": "headlamp_L / taillamp_L outlines re-authored as rounded rectangles in the plane facing each lamp "
                                         "(true corner radius 28 / 24 mm), projected onto the fascia; were rounded rectangles in fascia (phi, v)",
                       "why": "prospective manufacturability: near the fascia top the (phi, v) parameter lines meet at about 38 deg, so the "
                              "parameter-space corners became 3D corners of 3.7 / 6.0 mm, below 0.4 x the drafted recess wall offset. Lamp "
                              "placement unchanged; size 478 x 157 mm -> 417 x 104 mm (head) and 343 x 123 mm -> 311 x 89 mm (tail), because "
                              "a single projection plane cannot carry the larger outline around the fascia corner without folding it."},
                      {"rev": 2, "what": "hood / decklid topology: four-sided Coons patch -> trimmed design surface + exact shut-line loop",
                       "why": "the shut-line loop has only two real corners; the Coons map placed two corners on the smooth fascia-to-side transition "
                              "(about 180 deg), collapsing the patch Jacobian there (needle faces, flipped normals). Design functions unchanged."},
                      {"rev": 3, "what": "deck side shut line turns inward 70 mm over its last 0.22 m (deck_edge_y); deck surface width unchanged (deck_width)",
                       "why": "the shut line met the belt loop at 19.8 deg, leaving a decklid tip that cannot be flanged; now 60.5 deg, matching the "
                              "hood's 61 deg corner at the A-pillar base."},
                      {"rev": 4, "what": "fender / quarter topology: four-sided patch whose bottom edge ran over the wheel arch -> continuous side "
                                         "skin (sill to top edge, vertical sections) with the arch and its fillets as the trim loop; the over-arch "
                                         "section weight is now continuous along the body (arch_weight) instead of switching at the arch ends",
                       "why": "the four-sided grid folded where its bottom edge turned up the vertical arch legs (adjacent section normals "
                              "reversed: dot -0.99 in the authored grid). Section functions unchanged; the arch lip now takes the side "
                              "surface's own half-width at the arch instead of a separately authored lip width."},
                      {"rev": 5, "what": "cabin tumblehome bulge: a constant value per ring segment (a step at each segment seam) -> the same "
                                         "authored values at the segment centres, blended with smoothstep between centres (_bulge, C1 in psi)",
                       "why": "the step left a cliff across every ring seam (up to 26 mm at the rear corners; normal jumps up to 42 deg "
                              "and a 69 deg tangent turn in the authored grid), which no surface fit should reproduce or hide; the "
                              "first V3 cabin build then put the backlight outline 6.34 mm off the fitted surface. Bulge values, belt "
                              "and roof loops unchanged."},
                      {"rev": 6, "what": "fascia pockets and ducts (headlamp / taillamp recesses, grille, side intakes, diffuser): walls and floor offset "
                                         "along each rim point's local normal -> sunk along one die-draw direction per feature (draw_direction = the "
                                         "analytic fascia's mean outward normal over the outline); depth, draft, radii and outlines unchanged",
                       "why": "the headlamp's outboard end sits on the fascia wrap, whose convex radius is 82 mm on the outline: a 75 mm "
                              "normal offset leaves a 7 mm offset radius, so the 10 mm floor fillet folded (first evaluation: 50 self-intersection "
                              "hits in the headlamp fillets / floors and 10 in the grille duct walls, 67 in fascia_front including the panel "
                              "edge count). A drawn pocket is a rigid translation of its footprint, which cannot fold."},
                      {"rev": 7, "what": "lamp and glazing assembly: lens / glass panes were their outline pushed 1.2 / 4 mm along the outline's "
                                         "mean normal and allowed to sink up to 6 mm into the fascia (contract 'seated'); light guides / projectors "
                                         "were offset along the same mean normal -> panes seated inside their apertures with a stated depth and "
                                         "clearance (assembly.*), internals placed from the real pocket, and clearance contracts (no contact) "
                                         "replace the two 'seated' lens contracts",
                       "why": "on wrapped outlines a mean normal is up to 50 deg off the local normal: the first evaluation measured glass "
                              "panes 3.4-6.0 mm into the window frames, light guides 11-14 mm through the fascias and lens rims up to "
                              "1.54 mm from the surface (V3_C8 limit 1.5 mm). Seating against the measured aperture wall removes the guess."},
                      {"rev": 8, "what": "packaging from a swept wheel envelope (kingpin 12 deg / 6.5 deg / 12 mm, +-32 deg lock, rebound 75 / 80 mm "
                                         "(new design inputs) and bump 60 / 65 mm): arch radius front 0.39275 -> 0.405 m, rear 0.4062 -> 0.415 m "
                                         "(envelope requirement + 3 mm); arch liners sized per angle from the same envelope (liners.*); front fender "
                                         "crest raised over the wheel (FENDER_CREST: hood edges +30 mm, side shoulder +50 mm at x = 1.34 m); "
                                         "ride height, track, tyres and steering lock unchanged",
                       "why": "first evaluation: front-left tyre 20.5 mm outside the arch lip at 70-90 deg (V3_C3), 0.3 mm from the liner "
                              "at full lock + bump and 3.9 mm at the rear (V3_C4, 10 mm required, vertical steer axis). The envelope "
                              "needs R >= 0.4013 / 0.4112 m with 10 mm clearance; the fender above the old front arch was only 37 mm "
                              "tall and already rolled 20-60 mm inboard of the tyre at lip height."},
                      {"rev": 9, "what": "hood contour ridges (deliberate styling creases, 3.5 mm over 35 mm) now run out before the cowl: "
                                         "full height from x = 0.90 m, zero at x <= 0.70 m (RIDGE_END_X / RIDGE_RUNOUT_M); previously full "
                                         "height up to the belt loop; ridge height, width and lateral position unchanged",
                       "why": "the cabin base loop (greenhouse / body mating interface) crosses the hood at the cowl, so it inherited "
                              "both ridge steps as a 0.6 mm wave over 30 mm (belt turning 4 deg / -4 deg / 4 deg on 9 mm segments). "
                              "A glazing base seal cannot seat across a 35 mm-wide step, and the cabin's belt row fitted 0.60 mm "
                              "off the loop there (V3_C2 limit 0.5 mm). The ridges remain creases on the hood; the interface is "
                              "made fair instead of densifying the cabin surface to chase them."},
                      {"rev": 10, "what": "shared panel boundaries: (a) fascias continue the side skin's station tangent across both side seams "
                                          "(fading out over 0.45 rad of phi) and their top band (top 30 % of v) turns into the hood / deck "
                                          "tangent plane at the shut line (tangent length 0.5 x the base fascia's; fades in over 0.30 rad from "
                                          "each side seam, where the side skin is already tangent); (b) side-section shoulder and concavity "
                                          "bumps keep end exponents >= 3 (_beta). Positions of every shut line, seam station, gap and outline "
                                          "unchanged; the nose and tail tops now roll into the hood / deck instead of meeting them at a crease",
                       "why": "first evaluation: hood~fascia_front 59.6 deg median / 79.9 deg p95 and decklid~fascia_rear 81.7 / 89.7 deg "
                              "across the shut line (V3_C1 requires tangency within 3 deg), fascia~side seams up to 7.2 / 8.2 deg and "
                              "hood~fender 5.8 deg. The analytic design surfaces already differed by up to 83 / 90 / 16 / 3.4 deg; a beta "
                              "exponent of 1.5 at the shut line gave a sqrt-type slope (normal turning 3 deg in the last millimetre). "
                              "Analytic seam angles after: <= 1.6 deg on every seam."},
                      {"rev": 11, "what": "mirror stalk lowered 11 mm (assembly.mirror.stalk_z_offset_m -0.005 -> -0.016) with its two bonded "
                                          "regions extended down to match; new clearance contract side_glass~mirror_stalk >= 3 mm",
                       "why": "first evaluation: the stalk box (belt + 18 .. 32 mm) ran 1.5 mm into each side glass, whose lower edge is "
                              "belt + 33 mm at the mirror station. Housing position unchanged."}],
        "units": "m", "axes": "+X forward, +Y left, +Z up; origin on the ground midway between the axles",
        "package": PK, "tires": TYRES, "wheel_arches": ARCH, "suspension": SUSPENSION,
        "wheels": {"spokes": 7, "spoke_style": "twisted_y", "dish": 0.030, "rim_lip": 0.012},
        "seams": SEAM, "hood_nose_x": X_HOOD_NOSE, "cowl_x": COWL_X, "deck_tail_x": X_DECK_TAIL, "backlight_x": BACKLIGHT_X,
        "pillar_base_psi_deg": {"A_left": round(pA, 3), "C_left": round(pC, 3)},
        "interfaces": interfaces,
        "assembly": assembly,
        "clearances": clearances,
        "panel_edges": PANEL_EDGES,
        "liners": _liners(),
        "package_envelope": {"arch_radius_required_m": {k: round(v, 5) for k, v in _ARCH_R_REQ.items()}, "margin_m": PACKAGE_MARGIN,
                             "model": "tyre tread + shoulders + sidewalls; steer -lock..+lock about the kingpin axis (front); rebound..bump vertical travel; "
                                      "clearance 10 mm; arch band |y| >= 0.90 m",
                             "limits": ["vertical travel is a straight translation (no linkage camber gain / wheel-centre arc)", "rigid tyre"]},
        "panels": {k: dict({"grid": r6(v["grid"]), "lane": v["lane"], "kind": v["kind"], "mirror": k.endswith("_L")},
                            **({"outline_3d": r6(v["outline_3d"]), "construction": v["construction"]} if "outline_3d" in v else {})) for k, v in panels.items()},
        "panel_note": "u along the panel, v bottom -> top (side / fascia), s front -> rear and t right -> left (hood, decklid); *_L panels are mirrored to *_R",
        "cabin": {"params": CAB, "ring": cab, "belt_loop": r6(belt), "roof_loop": r6(roof), "roof_crown_point": r6([-0.32, 0.0, CAB["roof"]["z"] + 0.004]),
                  "glazing": gl},
        "features": feats,
        "aero": {"splitter": {"lip_z": 0.150, "protrusion_m": 0.040, "thickness_m": 0.012, "endplates": True},
                 "diffuser": {"strakes": 5, "angle_deg": 11.0},
                 "ducktail": "integrated in deck_z (kick-up over the last 22 % of the deck)"},
        "hinges": {"door": {"axis": "front edge, 2 deg inward rake", "x": SEAM["door_f"] - 0.04},
                   "hood": {"axis": "rear edge at the cowl", "x": COWL_X + 0.02}, "decklid": {"axis": "front edge at the backlight base", "x": BACKLIGHT_X - 0.02}},
        "validation": val,
        "contracts": [
            {"id": "V3_C1_shut_lines", "kind": "panel_gap", "gap_m": [0.0028, 0.0045], "flush_max_m": 0.0008, "normal_max_deg": 3.0,
             "reason": "consistent 3.5 mm shut lines, flush within 0.8 mm, surfaces tangent across the gap within 3 deg"},
            {"id": "V3_C2_cabin_seat", "kind": "boundary_to_curve", "max_gap_m": 0.0005, "reason": "the greenhouse base follows the authored belt loop within 0.5 mm"},
            {"id": "V3_C3_wheel_coverage", "kind": "fender_coverage", "min_m": 0.0, "angles_deg": [70, 90, 110],
             "reason": "the arch lips cover the tyre tread in plan at the crown +-20 deg"},
            {"id": "V3_C4_steer_bump", "kind": "stance", "min_clearance_m": 0.010, "reason": "tyres clear body, liners and trim at full lock and bump"},
            {"id": "V3_C5_ground", "kind": "ground", "min_m": 0.110, "reason": "no body part below 110 mm static"},
            {"id": "V3_C6_glazing", "kind": "glazing", "outline_max_m": 0.001, "min_flange_depth_m": 0.006, "reason": "glazing follows its outlines with a bonding flange"},
            {"id": "V3_C7_handle", "kind": "recess_clearance", "min_depth_m": 0.028, "min_floor_width_m": 0.025, "reason": "door handle hand clearance"},
            {"id": "V3_C8_lamps", "kind": "lens_flush", "max_m": 0.0015, "reason": "lamp lenses follow the surrounding surface within 1.5 mm at their rims"},
            {"id": "V3_C9_quality", "kind": "mesh", "needles": 0, "degenerate": 0, "self_intersections": 0, "unintended_intersections": 0,
             "reason": "valid topology and normals; zero slivers, degenerate faces and unintended intersections"}],
    }
    OUT.write_text(json.dumps(spec, separators=(",", ":")) + "\n", encoding="utf-8")
    print("wrote", OUT.name, round(OUT.stat().st_size / 1024), "KiB")


if __name__ == "__main__":
    main()
