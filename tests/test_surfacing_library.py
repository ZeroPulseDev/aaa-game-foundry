"""Regression tests for the reusable surfacing library (Phase 2B.2.1)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from foundry.automotive.layout import Layout
from foundry.automotive.surfacing import ContractError
from foundry.automotive.surfacing import examples as E
from foundry.automotive.surfacing.contracts import mesh_report
from foundry.automotive.surfacing.continuity import boundary_continuity, classify_sharp_edges, grade, line_continuity
from foundry.automotive.surfacing.edges import RolledEdge
from foundry.automotive.surfacing.fields import Bump, Crease, Ridge, SculptField, features_from_spec
from foundry.automotive.surfacing.loft import adaptive_loft
from foundry.automotive.surfacing.openings import recessed_opening
from foundry.automotive.surfacing.patches import BezierPatch, MultiPatchSurface, bezier_curve, coons_patch
from foundry.automotive.surfacing.refine import curvature_weights, feature_grid, refine_patches


def plane(u, v):
    u, v = np.asarray(u, float), np.asarray(v, float)
    return np.stack([u, v, np.zeros(np.broadcast(u, v).shape)], -1)


UP = lambda p: np.tile([0.0, 0.0, 1.0], (len(p), 1))  # noqa: E731


# ------------------------------------------------------------------------------- patches
def test_bezier_patch_derivatives_and_curvature():
    # Bicubic patch sampling z = 0.5 (x^2 + y^2) approximately; check derivatives by differences
    # and that the exact curvature is positive (bowl) and finite everywhere.
    g = np.linspace(-0.5, 0.5, 4)
    P = np.array([[[x, y, 0.5 * (x * x + y * y)] for y in g] for x in g])
    bp = BezierPatch(P)
    u, v, h = np.array([0.3]), np.array([0.6]), 1e-5
    fd = (bp.eval(u + h, v) - bp.eval(u - h, v)) / (2 * h)
    assert np.allclose(bp.eval(u, v, 1, 0), fd, atol=1e-6)
    c = bp.curvature(np.linspace(0.05, 0.95, 9), np.linspace(0.05, 0.95, 9))
    assert np.all(c["K"] > 0) and np.all(np.isfinite(c["H"]))
    flat = BezierPatch(np.array([[[i, j, 0.0] for j in range(3)] for i in range(3)], float))
    assert np.allclose(flat.curvature(np.array([0.4]), np.array([0.7]))["K"], 0)


def test_coons_patch_matches_boundaries_and_rejects_bad_corners():
    c0 = np.array([[0, 0, 0], [1, 0, 0.2], [2, 0, 0.2], [3, 0, 0]], float)
    c1 = c0 + [0, 3, 0]
    d0 = np.array([[0, 0, 0], [0, 1, 0.3], [0, 2, 0.3], [0, 3, 0]], float)
    d1 = d0 + [3, 0, 0]
    p = coons_patch(c0, c1, d0, d1)
    t = np.linspace(0, 1, 11)
    assert np.allclose(p.eval(t, np.zeros_like(t)), bezier_curve(c0, t))
    assert np.allclose(p.eval(np.ones_like(t), t), bezier_curve(d1, t))
    with pytest.raises(ContractError):
        coons_patch(c0, c1 + [0, 0, 0.1], d0, d1)


def test_multipatch_g1_enforcement():
    rng_free = np.linspace(0, 1, 4)
    A = np.array([[[x, y, 0.1 * x] for y in rng_free] for x in rng_free])
    B = np.array([[[1 + x, y, 0.1 + 0.4 * x * (1 - 0.3 * x)] for y in rng_free] for x in rng_free])
    B[0] = A[-1]
    s = MultiPatchSurface([[BezierPatch(A), BezierPatch(B)]])
    before = s.continuity()[0]["g1_angle_deg"]
    after = s.enforce_g1().continuity()[0]
    assert before > 5 and after["g0_gap"] < 1e-12 and after["g1_angle_deg"] < 1e-6
    v, f, meta = s.mesh(7, 7)
    assert mesh_report(v, f)["valid"]


# -------------------------------------------------------------------------------- fields
@pytest.mark.parametrize("lip,depth,aw,bw", [(0.003, 0.008, 0.05, 0.18), (0.002, 0.004, 0.06, 0.12), (0.004, 0.012, 0.04, 0.25)])
def test_crease_kink_matches_measured_g1(lip, depth, aw, bw):
    cr = Crease(path=[(-1.0, 0.0), (1.0, 0.0)], lip=lip, above_width=aw, depth=depth, below_width=bw)
    F = SculptField([cr], outward=UP).wrap(plane)
    line = np.stack([np.linspace(-0.5, 0.5, 15), np.zeros(15)], 1)
    r = line_continuity(F, line, np.array([0.0, 1.0]), h=5e-4)
    assert abs(r["g1_mean_deg"] - cr.kink_deg()) < 0.5
    assert grade(r) == "G0"  # a crease is positionally continuous but not tangent continuous


def test_crease_contract_rejects_unusable_angles():
    with pytest.raises(ContractError):
        Crease(path=[(0, 0), (1, 0)], lip=0.0, depth=0.0001, above_width=0.05, below_width=0.5).validate() or \
            SculptField([Crease(path=[(0, 0), (1, 0)], lip=0.0, depth=0.0001, above_width=0.05, below_width=0.5)])
    with pytest.raises(ContractError):
        SculptField([Crease(path=[(0, 0), (1, 0)], lip=0.02, depth=0.05, above_width=0.02, below_width=0.03)])
    with pytest.raises(ContractError):
        SculptField([Ridge(path=[(0, 0), (0, 0)], width=0.05, height=0.004)])
    with pytest.raises(ContractError):
        SculptField([Bump(radii=(0.05, 0.05), height=0.04)])


def test_bump_profile_is_local_and_signed():
    for h in (0.01, -0.01):
        f = SculptField([Bump(center=(0.5, 0.5), radii=(0.2, 0.1), height=h)], outward=UP)
        d = f.displacement(plane, np.array([0.5, 0.75, 0.5]), np.array([0.5, 0.5, 0.65]))
        assert math.isclose(d[0], h) and d[1] == 0 and d[2] == 0


def test_one_sided_features_express_asymmetry():
    f = SculptField(features_from_spec([{"type": "bump", "center": [0.5, 0.5], "radii": [0.2, 0.2], "height": 0.01, "side": "left"}]),
                    outward=UP)
    assert f.displacement(plane, np.array([0.5]), np.array([0.5]), side=1)[0] > 0
    assert f.displacement(plane, np.array([0.5]), np.array([0.5]), side=-1)[0] == 0


def test_displacement_direction_survives_base_creases():
    # A base surface with a 30-degree fold along u = 0.5: the smoothed normal stays continuous so
    # a bump across the fold does not tear the surface.
    def fold(u, v):
        u, v = np.asarray(u, float), np.asarray(v, float)
        return np.stack([u, v, 0.58 * np.clip(u - 0.5, 0, None)], -1)
    f = SculptField([Bump(center=(0.5, 0.5), radii=(0.3, 0.3), height=0.02)], step=(0.05, 0.05), outward=UP)
    u = np.linspace(0.45, 0.55, 41)
    p = f.apply(fold, u, np.full_like(u, 0.5))
    gaps = np.linalg.norm(np.diff(p, axis=0), axis=1)
    assert gaps.max() < 3 * np.median(gaps)


# ---------------------------------------------------------------------------------- loft
def test_adaptive_loft_refines_only_where_needed():
    sec = lambda s: 0.05 * np.stack([np.cos(np.linspace(0, 2 * np.pi, 16, endpoint=False)), np.sin(np.linspace(0, 2 * np.pi, 16, endpoint=False))], 1)  # noqa: E731
    v1, f1, st1 = adaptive_loft(np.array([[0, 0, 0], [1, 0, 0]], float), sec, tol=5e-4, up=(0, 0, 1))
    assert len(st1) == 3
    t = np.linspace(0, np.pi, 50)
    arc = np.stack([np.cos(t), np.sin(t), np.zeros_like(t)], 1)
    v2, f2, st2 = adaptive_loft(arc, sec, tol=5e-4, up=(0, 0, 1))
    assert len(st2) > 10 and mesh_report(v2, f2)["valid"]
    taper = lambda s: sec(s) * (1 - 0.6 * s)  # noqa: E731
    v3, f3, st3 = adaptive_loft(np.array([[0, 0, 0], [1, 0, 0]], float), taper, tol=5e-4, up=(0, 0, 1))
    assert len(st3) == 3  # linear taper is exactly ruled: no extra stations


# ------------------------------------------------------------------------------ openings
@pytest.mark.parametrize("depth,draft", [(0.01, 0.0), (0.025, 0.15), (0.04, 0.3)])
def test_recessed_opening_has_real_depth(depth, draft):
    n = 9
    g = np.stack(np.meshgrid(np.linspace(0, 0.2, n), np.linspace(0, 0.06, n), indexing="xy"), -1).reshape(-1, 2)
    verts = np.column_stack([g, np.zeros(len(g))])
    faces = [(j * n + i, j * n + i + 1, (j + 1) * n + i + 1, (j + 1) * n + i) for j in range(n - 1) for i in range(n - 1)]
    o = recessed_opening(verts, faces, depth=depth, entry_radius=0.003, draft=draft)
    W, wf = o["walls"]
    fv, ff = o["floor"]
    assert np.isclose(fv[:, 2].max(), -depth) and np.isclose(W[:, 2].min(), -depth)
    assert mesh_report(W, wf)["valid"] and mesh_report(fv, ff)["valid"]
    # Draft narrows the floor.
    assert np.ptp(fv[:, 0]) <= np.ptp(verts[:, 0]) + 1e-9
    with pytest.raises(ContractError):
        recessed_opening(verts, faces, depth=0.002, entry_radius=0.003)


def test_rolled_edge_contract():
    with pytest.raises(ContractError):
        RolledEdge(gap=0.03).validate()
    with pytest.raises(ContractError):
        RolledEdge(radius=0.005, flange_depth={"panel": 0.004}).validate()


# -------------------------------------------------------------------------------- refine
def test_curvature_weights_concentrate_samples():
    t = np.linspace(0, 1, 400)
    p = np.stack([t, np.where(t < 0.5, 0, (t - 0.5) * 0.0), np.zeros_like(t)], 1)
    p[:, 1] = 0.05 * np.tanh((t - 0.5) * 60)
    w = curvature_weights(p, 2.0)
    assert w.min() >= 1.0 and w[150:250].max() > 2 * w[:50].mean()


def test_feature_grid_rejects_crossing_rows_and_refines_locally():
    L = Layout("t", plane)
    with pytest.raises(ContractError):
        feature_grid(L, "x", [0, 1], [0.0, lambda u: 0.5 - u, 0.3, 1.0], "p")
    L = Layout("t", plane)
    g = feature_grid(L, "g", [0, 0.5, 1], [0.0, lambda u: 0.4 + 0.1 * u, 1.0], "p", target=0.1)
    base = {p.name: p.target for p in L.patches}
    refine_patches(L, [g["cells"][(0, 0)]], 0.5)
    assert [p.target for p in L.patches if p.name == g["cells"][(0, 0)]][0] == 0.5 * base[g["cells"][(0, 0)]]
    with pytest.raises(ContractError):
        refine_patches(L, ["nope"], 0.5)
    pm = L.mesh()[0]
    # The feature row is a mesh line: some vertices lie exactly on v = 0.4 + 0.1 u.
    on = np.abs(pm.uv[:, 1] - (0.4 + 0.1 * pm.uv[:, 0])) < 1e-9
    assert on.sum() >= 11


def test_classifier_flags_declared_but_smooth_lines():
    r = E.hood_panel(target=0.03)
    fake = [{"name": "not_a_crease", "path": [(0.0, 0.5), (1.0, 0.5)]}]
    pm = r["design"]
    c = classify_sharp_edges(pm.verts, pm.faces, pm.uv, fake)
    assert c["lines"]["not_a_crease"]["declared_but_smooth"]
    # Without declarations the real hood creases count as defect candidates.
    c2 = classify_sharp_edges(pm.verts, pm.faces, pm.uv, [])
    assert c2["defect_candidates"] > 0 and c2["intended"] == {}


def test_boundary_continuity_detects_mismatch():
    A = plane
    B = lambda u, v: plane(u, v) + np.array([0, 0, 0.001])  # noqa: E731
    uv = np.stack([np.ones(9), np.linspace(0, 1, 9)], 1)
    r = boundary_continuity(A, uv, np.array([-1.0, 0]), B, uv, np.array([1.0, 0]))
    assert r["g0_max"] > 9e-4 and grade(r) == "broken"
    r2 = boundary_continuity(A, uv, np.array([-1.0, 0]), A, uv, np.array([1.0, 0]))
    assert grade(r2) == "G2"


# ------------------------------------------------------------------------------ examples
def _assert_valid(r):
    rep = r["reports"]
    for k, v in rep.items():
        if isinstance(v, dict) and "valid" in v:
            assert v["valid"], (k, v)
    assert rep["sharp_edges"]["defect_candidates"] == 0, rep["sharp_edges"]["defects"]
    for name, c in rep["crease_g1"].items():
        assert abs(c["measured_g1_mean_deg"] - c["declared_kink_deg"]) < 1.0, (name, c)
        assert c["g0_max"] < 1e-9
    for name, ln in rep["sharp_edges"]["lines"].items():
        assert not ln["declared_but_smooth"], name


@pytest.mark.parametrize("kw", [{}, {"lip": 0.002, "depth": 0.006}, {"lip": 0.0035, "depth": 0.012, "crease_v": 0.58, "crease_rise": 0.07},
                                {"handle_depth": 0.035, "target": 0.016}])
def test_door_panel_parameter_sweep(kw):
    r = E.door_panel(**kw)
    _assert_valid(r)
    assert r["reports"]["sharp_edges"]["intended"].get("character_line", 0) > 30
    assert "void:handle" in r["openings"]


@pytest.mark.parametrize("kw", [{}, {"haunch_height": 0.035, "lip_height": 0.008}, {"lip_offset": 0.07, "split_deg": 35.0},
                                {"adapt": 1.5, "refine_band": 0.5}])
def test_fender_panel_parameter_sweep(kw):
    _assert_valid(E.fender_panel(**kw))


def test_fender_asymmetric_fuel_door():
    left, right = E.fender_panel(side=1), E.fender_panel(side=-1)
    _assert_valid(left)
    _assert_valid(right)
    assert "void:fuel_door" in left["openings"] and not right["openings"]
    # The haunch (symmetric feature) is identical on both sides at a point away from the door.
    q = (np.array([0.55]), np.array([0.62]))
    assert np.allclose(left["surface"](*q), right["surface"](*q))
    q2 = (np.array([0.87]), np.array([0.90]))
    assert not np.allclose(left["surface"](*q2), right["surface"](*q2))


@pytest.mark.parametrize("kw", [{}, {"bulge": 0.028, "vent_depth": 0.045}, {"crease_lip": 0.003, "crease_depth": 0.006}])
def test_hood_panel_parameter_sweep(kw):
    r = E.hood_panel(**kw)
    _assert_valid(r)
    assert set(r["openings"]) == {"void:vent_L", "void:vent_R"}
    for layers in r["louvres"].values():
        for v, f in layers:
            assert mesh_report(v, f)["valid"]


def test_examples_are_deterministic():
    a, b = E.door_panel(target=0.02), E.door_panel(target=0.02)
    assert np.array_equal(a["finished"].verts, b["finished"].verts)
