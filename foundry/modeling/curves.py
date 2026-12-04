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
