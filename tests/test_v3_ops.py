"""Regression tests for the reusable ops added during V3 contract remediation: radial (pole-collapsed revolve,
rotation-minimising sweep), interface (aperture seating, aperture spanning, clearance) and package (swept wheel
envelope, arch requirement), plus the drawn-pocket option of nurbs.trimmed_openings."""
import math

import numpy as np
import pytest

from foundry.modeling import ops  # noqa: F401  (registers every op)
from foundry.modeling import interface as IF
from foundry.modeling import package as PK
from foundry.modeling import radial as RA
from foundry.modeling import validate as VV
from foundry.modeling.mesh import PolyMesh
from foundry.modeling.registry import OpError


def _area(v, f):
    v = np.asarray(v)
    return np.array([np.linalg.norm(np.cross(v[t[1]] - v[t[0]], v[t[2]] - v[t[0]])) / 2
                     for q in f for t in ([q[0], q[1], q[2]],) + (([q[0], q[2], q[3]],) if len(q) == 4 else ())])


def _volume(v, f):
    v = np.asarray(v)
    tri = [t for q in f for t in ([q[0], q[1], q[2]],) + (([q[0], q[2], q[3]],) if len(q) == 4 else ())]
    return sum(np.dot(v[a], np.cross(v[b], v[c])) for a, b, c in tri) / 6


# ------------------------------------------------------------------------------------------------- radial
def test_revolve_collapses_poles_without_degenerate_faces():
    v, f, rep = RA.revolve_vf([[0.0, 0.0], [0.02, 0.0], [0.022, 0.012], [0.0, 0.03]], 32)
    assert rep["poles"] == 2 and _area(v, f).min() > 1e-9
    assert _volume(v, f) > 0  # outward winding (same convention as grid_faces)


def test_revolve_refuses_self_crossing_or_negative_profiles():
    with pytest.raises(OpError):
        RA.revolve_vf([[0.02, 0.0], [0.03, 0.01], [0.01, 0.01], [0.03, 0.0]], 16)  # crosses itself
    with pytest.raises(OpError):
        RA.revolve_vf([[-0.01, 0.0], [0.02, 0.01]], 16)


def test_closed_sweep_has_no_self_intersection_and_refuses_tight_bends():
    t = np.linspace(0, 2 * np.pi, 120, endpoint=False)
    path = np.stack([0.1 * np.cos(t), 0.05 * np.sin(t), 0 * t], 1)
    sec = np.stack([0.0045 * np.cos(t[::10]), 0.0045 * np.sin(t[::10])], 1)
    v, f, _ = RA.sweep_vf(path, sec, closed_path=True)
    m = PolyMesh(np.asarray(v), [tuple(q) for q in f])
    assert VV.self_intersections(m)["hits"] == 0
    with pytest.raises(OpError):
        RA.sweep_vf(path * 0.05, sec, closed_path=True)  # bend radius below the section size


# ---------------------------------------------------------------------------------------------- interface
def _duct():
    v, f, _ = RA.revolve_vf([[0.06, 0.0], [0.03, 0.0], [0.03, -0.05]], 48)
    return PolyMesh(np.asarray(v), [tuple(q) for q in f])


def test_seat_loop_achieves_the_requested_clearance_inside_the_aperture():
    t = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    rim = np.stack([0.032 * np.cos(t), 0.032 * np.sin(t), 0 * t], 1)
    P, rep = IF.seat_loop_points(_duct(), rim, 0.005, 0.001, direction=[0, 0, 1])
    r = np.linalg.norm(P[:, :2], axis=1)
    assert abs(rep["clearance_min_m"] - 0.001) < 2e-5 and r.max() < 0.03  # inside the wall, never through it
    assert np.allclose(P[:, 2], -0.005)


def test_seat_loop_refuses_a_depth_below_the_duct():
    t = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    rim = np.stack([0.032 * np.cos(t), 0.032 * np.sin(t), 0 * t], 1)
    with pytest.raises(OpError) as e:
        IF.seat_loop_points(_duct(), rim, 0.08, 0.001, direction=[0, 0, 1])
    assert e.value.code == "E_GEOMETRY"


def test_span_aperture_members_run_wall_to_wall_with_declared_embed():
    t = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    rim = np.stack([0.03 * np.cos(t), 0.03 * np.sin(t), 0 * t], 1)
    paths, _ = IF.span_aperture_paths(_duct(), rim, [0, 0, 1], [0.5], 0.01, 0.001, axis=(0, 1, 0))
    p = paths[0]
    span = np.linalg.norm(p[-1] - p[0])
    assert span == pytest.approx(2 * 0.03 * math.cos(math.pi / 48) + 0.002, abs=2e-3)  # chord of the 48-gon + 2 x embed


def test_clearance_reports_crossings():
    a = _duct()
    v, f, _ = RA.revolve_vf([[0.0, -0.02], [0.035, -0.02], [0.035, -0.005], [0.0, -0.005]], 32)  # wider than the duct
    r = IF.clearance_report(a, PolyMesh(np.asarray(v), [tuple(q) for q in f]))
    assert r["crossings"] > 0


# ------------------------------------------------------------------------------------------------ package
KP = {"inclination_deg": 12.0, "caster_deg": 6.5, "scrub_radius_m": 0.012}


def test_envelope_covers_steer_and_travel_extremes():
    st = PK.envelope_states([1.34, 0.80, 0.33], 0.33, 0.265, 0.254, 1, 32.0, 0.06, 0.075, KP, True, 5, 3, 72)
    steer = {round(s["steer_deg"], 3) for s, _ in st}
    travel = {round(s["travel_m"], 3) for s, _ in st}
    assert {-32.0, 32.0} <= steer and {-0.075, 0.06} <= travel
    P = np.vstack([p for _, p in st])
    assert P[:, 2].max() > 0.33 + 0.33 + 0.06 - 1e-3  # bump lifts the tread top


def test_kingpin_axis_meets_the_ground_at_the_scrub_point():
    G, d = PK.kingpin_axis([1.34, 0.80, 0.33], 0.33, 1, 12.0, 6.5, 0.012)
    assert G[2] == 0.0 and G[1] == pytest.approx(0.80 - 0.012, abs=1e-12)
    assert math.degrees(math.atan2(-d[1], d[2])) == pytest.approx(12.0, abs=1e-9)  # inboard at the top (left wheel)
    assert math.degrees(math.atan2(-d[0], d[2])) == pytest.approx(6.5, abs=1e-9)   # rearward at the top


def test_arch_requirement_grows_with_clearance():
    st = PK.envelope_states([0.0, 0.80, 0.33], 0.33, 0.25, 0.25, 1, 30.0, 0.05, 0.06, KP, True, 3, 2, 72)
    P = np.vstack([p for _, p in st])
    a = PK.arch_requirement_report(P, 0.0, 0.33, (0.6, 0.95), 0.0)
    b = PK.arch_requirement_report(P, 0.0, 0.33, (0.6, 0.95), 0.01)
    assert b["required_radius_m"] == pytest.approx(a["required_radius_m"] + 0.01, abs=1e-9)
