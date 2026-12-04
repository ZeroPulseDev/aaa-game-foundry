"""Feature curves: the designer's / LLM's primary input (shoulder, belt, arch, crown lines).

A feature curve is a smooth B-spline through a few control points, sampled densely as a polyline.
Recipes pass these polylines to cage builders (rows on features) and to precision patches
(boundaries / network), and the benchmark uses the same curves as the reference the surface must
honour (reference agreement)."""

from __future__ import annotations

import numpy as np

from .mesh import PolyMesh, merge, weld
from .registry import op


@op("curve.interpolate", "C", "Smooth feature curve through points (cubic B-spline, centripetal), sampled as a dense polyline.",
    params={"points": {"type": "polyline3", "min_points": 2}, "samples": {"type": "integer", "min": 2, "max": 2000, "default": 64},
            "degree": {"type": "integer", "min": 1, "max": 5, "default": 3}},
    returns={"type": "polyline3", "doc": "(samples, 3) array passing exactly through the points"},
    examples=[{"op": "curve.interpolate", "args": {"points": [[0, 0, 0], [0.5, 0, 0.1], [1, 0, 0]], "samples": 32}}])
def interpolate(points, samples=64, degree=3):
    from .nurbs import interpolate_curve
    c = interpolate_curve(points, degree)
    return c(np.linspace(0, 1, samples))


@op("curve.arc", "C", "Circular arc in a plane (wheel arches, openings): centre, radius, start/end angle in degrees measured in the plane basis (u, v).",
    params={"center": {"type": "vec3"}, "radius": {"type": "number", "min": 1e-4}, "start_deg": {"type": "number"}, "end_deg": {"type": "number"},
            "u_axis": {"type": "vec3", "default": [1, 0, 0]}, "v_axis": {"type": "vec3", "default": [0, 0, 1]},
            "samples": {"type": "integer", "min": 2, "max": 2000, "default": 64}},
    returns={"type": "polyline3", "doc": "(samples, 3)"})
def arc(center, radius, start_deg, end_deg, u_axis=(1, 0, 0), v_axis=(0, 0, 1), samples=64):
    a = np.radians(np.linspace(start_deg, end_deg, samples))
    u, v = np.asarray(u_axis, float), np.asarray(v_axis, float)
    return np.asarray(center, float) + radius * (np.cos(a)[:, None] * u + np.sin(a)[:, None] * v)


@op("mesh.join", "E", "Join meshes into one (optionally welding coincident vertices, e.g. patches sharing exact boundaries).",
    params={"meshes": {"type": "list", "min_items": 1}, "weld_tol": {"type": "number", "min": 0, "default": 0.0, "doc": "0 = no welding"}},
    returns={"type": "mesh", "doc": "joined mesh; face tags preserved"})
def join(meshes, weld_tol=0.0):
    m = merge(list(meshes), [mm.face_tags[0] if mm.face_tags else str(i) for i, mm in enumerate(meshes)])
    return weld(m, weld_tol) if weld_tol > 0 else m


@op("curve.rounded_outline", "C", "Closed outline in a surface's uv domain with a per-corner radius in metres (0 = sharp corner; variable-radius corners); the rounding is done in the metric-scaled domain so radii are true lengths on an anisotropic patch.",
    params={"corners_uv": {"type": "polyline2", "min_points": 3, "doc": "polygon corners in uv (any orientation)"},
            "radii_m": {"type": "any", "doc": "one radius (m) for all corners, or a list with one per corner; 0 keeps the corner sharp"},
            "scale_uv": {"type": "vec2", "doc": "metres per unit u and per unit v of the target surface (trim.local_metric)"},
            "per_corner": {"type": "integer", "min": 2, "max": 64, "default": 12}},
    returns={"type": "polyline2", "doc": "closed uv polyline"},
    failure_modes=[{"code": "E_GEOMETRY", "when": "two neighbouring corner radii do not fit on their shared edge", "hint": "reduce the radii or lengthen the edge"}])
def rounded_outline(corners_uv, radii_m, scale_uv, per_corner=12):
    import math
    from .registry import OpError
    S = np.asarray(scale_uv, float)
    P = np.asarray(corners_uv, float) * S
    n = len(P)
    R = np.full(n, float(radii_m)) if np.isscalar(radii_m) else np.asarray(radii_m, float)
    if len(R) != n:
        raise OpError("E_PARAM", f"radii_m has {len(R)} values for {n} corners")
    tl = np.zeros(n)
    for i in range(n):
        a, b, c = P[i - 1], P[i], P[(i + 1) % n]
        d1, d2 = (a - b) / np.linalg.norm(a - b), (c - b) / np.linalg.norm(c - b)
        ang = math.acos(np.clip(d1 @ d2, -1, 1))
        tl[i] = R[i] / math.tan(ang / 2) if R[i] > 0 else 0.0
    for i in range(n):
        L = np.linalg.norm(P[(i + 1) % n] - P[i])
        if tl[i] + tl[(i + 1) % n] > L + 1e-12:
            raise OpError("E_GEOMETRY", f"corner radii {R[i]} and {R[(i + 1) % n]} m do not fit on edge {i} ({L:.4f} m)", "reduce the radii or lengthen the edge")
    out = []
    for i in range(n):
        a, b, c = P[i - 1], P[i], P[(i + 1) % n]
        if R[i] <= 0:
            out.append(b)
            continue
        d1, d2 = (a - b) / np.linalg.norm(a - b), (c - b) / np.linalg.norm(c - b)
        ang = math.acos(np.clip(d1 @ d2, -1, 1))
        p1 = b + d1 * tl[i]
        bis = (d1 + d2) / np.linalg.norm(d1 + d2)
        cen = b + bis * (R[i] / math.sin(ang / 2))
        a1 = math.atan2(*(p1 - cen)[::-1])
        a2 = math.atan2(*((b + d2 * tl[i]) - cen)[::-1])
        da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        for k in range(per_corner + 1):
            th = a1 + da * k / per_corner
            out.append(cen + R[i] * np.array([math.cos(th), math.sin(th)]))
    return np.array(out) / S


@op("curve.closed_spline_uv", "C", "Smooth closed free-form outline in uv through points (periodic centripetal Catmull-Rom), for curved / organic openings.",
    params={"points_uv": {"type": "polyline2", "min_points": 3}, "samples": {"type": "integer", "min": 8, "max": 4000, "default": 160},
            "scale_uv": {"type": "vec2", "default": [1.0, 1.0], "doc": "metric scale (centripetal parametrisation in metres)"}},
    returns={"type": "polyline2", "doc": "closed uv polyline (samples points)"})
def closed_spline_uv(points_uv, samples=160, scale_uv=(1.0, 1.0)):
    S = np.asarray(scale_uv, float)
    P = np.asarray(points_uv, float) * S
    n = len(P)
    out = []
    per = max(2, samples // n)
    for i in range(n):
        p0, p1, p2, p3 = P[i - 1], P[i], P[(i + 1) % n], P[(i + 2) % n]
        t0 = 0.0
        t1 = t0 + np.linalg.norm(p1 - p0) ** 0.5
        t2 = t1 + np.linalg.norm(p2 - p1) ** 0.5
        t3 = t2 + np.linalg.norm(p3 - p2) ** 0.5
        for t in np.linspace(t1, t2, per, endpoint=False):
            a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
            a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
            a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
            b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
            b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
            out.append((t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2)
    return np.array(out) / S


@op("curve.surface_metric", "C", "Metres per unit u and per unit v of a surface around a uv box (for metric outlines and radii).",
    params={"surface": {"type": "surface"}, "lo": {"type": "vec2", "default": [0.0, 0.0]}, "hi": {"type": "vec2", "default": [1.0, 1.0]}},
    returns={"type": "vec2", "doc": "[su, sv]"})
def surface_metric(surface, lo=(0.0, 0.0), hi=(1.0, 1.0)):
    from .trim import local_metric
    return local_metric(surface, lo, hi).tolist()
