"""Phase 2B.2.2 regression tests: subdivision core, registry contracts, recipes, cage / NURBS ops,
validators, assembly interface contracts and the candidate gate."""

from __future__ import annotations

import inspect
import math

import numpy as np
import pytest

from foundry.modeling import OpError, PolyMesh, call, contracts
from foundry.modeling import cage as C
from foundry.modeling import nurbs as N
from foundry.modeling import subd as SD
from foundry.modeling import validate as VV
from foundry.modeling.blender_adapter import find_blender, subd_cross_check
from foundry.modeling.examples import EXAMPLES, run_example
from foundry.modeling.recipe import run as run_recipe


def grid(n=5, m=5, z=None):
    rows = [[[i / (n - 1), j / (m - 1), 0.0 if z is None else z(i / (n - 1), j / (m - 1))] for i in range(n)] for j in range(m)]
    return C.from_rows(rows, row_names=[f"r{j}" for j in range(m)])


def dome(u, v):
    return 0.05 * (1 - (2 * u - 1) ** 2) * (1 - (2 * v - 1) ** 2)


# ------------------------------------------------------------------------------------------ subd
def test_subdivision_counts_planarity_and_corners():
    g = grid()
    ev = SD.evaluate(g, 2)
    assert len(ev.faces) == len(g.faces) * 16
    assert np.allclose(ev.verts[:, 2], 0.0, atol=1e-12)  # a plane stays a plane
    # boundary corners are kept (OpenSubdiv edge-and-corner rule)
    for c in ([0, 0], [1, 0], [0, 1], [1, 1]):
        assert np.min(np.linalg.norm(ev.verts[:, :2] - c, axis=1)) < 1e-12


def test_semi_sharp_crease_is_between_smooth_and_sharp():
    g = grid(z=lambda u, v: 0.05 if abs(v - 0.5) < 1e-9 else 0.0)
    row = [g.landmarks[f"r2@{i}"] for i in range(5)]
    hs = []
    for s in (0.0, 2.0, 10.0):
        m = g.copy()
        if s > 0:
            m.set_crease(row, s)
        ev = SD.evaluate(m, 3)
        hs.append(float(ev.verts[row[2], 2]))  # cage vertices keep their indices
    assert hs[0] < hs[1] < hs[2] <= 0.05 + 1e-12


def test_subdivision_matrix_reproduces_evaluate():
    g = grid(z=dome)
    W, _ = SD.subdivision_matrix(g, 2, True)
    ev = SD.evaluate(g, 2, True)
    assert np.abs(W @ g.verts - ev.verts).max() < 1e-12


def test_least_squares_fit_reaches_submillimetre():
    g = grid(7, 7)
    g.uv = np.array([[i / 6, j / 6] for j in range(7) for i in range(7)])
    shape = lambda u, v: np.stack(np.broadcast_arrays(np.asarray(u, float), np.asarray(v, float), dome(np.asarray(u, float), np.asarray(v, float))), -1)  # noqa: E731
    fit = C.fit_surface(g, shape, levels=2, smooth=0.01)
    assert fit.meta["fit"]["rms_dev_m"] < 1e-3


@pytest.mark.skipif(find_blender() is None, reason="Blender not installed")
def test_numpy_subdivision_matches_blender(tmp_path):
    g = grid(z=dome)
    row = [g.landmarks[f"r2@{i}"] for i in range(5)]
    g.set_crease(row, 2.0)
    g.corners = {g.landmarks["r1@1"]}
    r = subd_cross_check({"g": g}, 3, tmp_path)
    assert r["ok"], r
    assert r["cages"]["g"]["max_dist_m"] < 1e-5


# ---------------------------------------------------------------------------------- registry
def test_every_op_has_a_complete_contract_matching_its_signature():
    from foundry.modeling.registry import REGISTRY
    cs = contracts()
    assert len(cs) >= 40
    for c in cs:
        assert c["summary"] and c["returns"] and c["failure_modes"], c["name"]
        assert c["examples"], f"{c['name']} has no runnable example"
        sig = inspect.signature(REGISTRY[c["name"]].fn)
        assert set(c["params"]) == set(sig.parameters), c["name"]


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_contract_example_executes(name):
    r = run_example(name)
    assert r["ok"], (name, r.get("failed_step"), r.get("error"))


def test_registry_rejects_bad_arguments_with_codes():
    with pytest.raises(OpError) as e:
        call("no.such_op")
    assert e.value.code == "E_UNKNOWN_OP"
    with pytest.raises(OpError) as e:
        call("curve.arc", center=[0, 0, 0], start_deg=0, end_deg=90)  # radius missing
    assert e.value.code == "E_PARAM"
    with pytest.raises(OpError) as e:
        call("curve.arc", center=[0, 0, 0], radius=-1, start_deg=0, end_deg=90)  # out of range
    assert e.value.code == "E_PARAM"
    with pytest.raises(OpError) as e:
        call("nurbs.insert_knot", surface=N.from_sections([[[0, 0, 0], [1, 0, 0]], [[0, 0, 1], [1, 0, 1]]], degree=1), direction="w", t=0.5)
    assert e.value.code == "E_PARAM"


# ------------------------------------------------------------------------------------ recipes
def test_recipe_failures_are_machine_readable():
    ok = run_recipe({"recipe": "t", "params": {"r": 0.5}, "steps": [{"id": "a", "op": "curve.arc", "args": {
        "center": [0, 0, 0], "radius": "=r*2", "start_deg": 0, "end_deg": 90}}], "outputs": {"a": "$a"}})
    assert ok["ok"] and np.isclose(np.linalg.norm(ok["outputs"]["a"][0]), 1.0)
    bad_ref = run_recipe({"recipe": "t", "steps": [{"id": "s", "op": "subd.evaluate", "args": {"mesh": "$nothing"}}], "outputs": {}})
    assert not bad_ref["ok"] and bad_ref["failed_step"] == "s" and bad_ref["error"]["code"]
    bad_arg = run_recipe({"recipe": "t", "steps": [{"id": "s", "op": "curve.arc", "args": {"center": [0, 0, 0]}}], "outputs": {}})
    assert not bad_arg["ok"] and bad_arg["error"]["code"] == "E_PARAM"
    # override changes the result
    r2 = run_recipe({"recipe": "t", "params": {"r": 0.5}, "steps": [{"id": "a", "op": "curve.arc", "args": {
        "center": [0, 0, 0], "radius": "${r}", "start_deg": 0, "end_deg": 90}}], "outputs": {"a": "$a"}}, {"r": 2.0})
    assert np.isclose(np.linalg.norm(r2["outputs"]["a"][0]), 2.0)


def test_recipe_wraps_unexpected_op_errors():
    from foundry.modeling.registry import REGISTRY
    spec = REGISTRY["curve.arc"]
    orig = spec.fn
    spec.fn = lambda **k: (_ for _ in ()).throw(ZeroDivisionError("boom"))
    try:
        r = run_recipe({"recipe": "t", "steps": [{"id": "a", "op": "curve.arc", "args": {"center": [0, 0, 0], "radius": 1, "start_deg": 0,
                                                                                         "end_deg": 9}}], "outputs": {}})
    finally:
        spec.fn = orig
    assert not r["ok"] and r["error"]["code"] == "E_INTERNAL"


# ---------------------------------------------------------------------------------- cage ops
def test_from_sections_uses_per_section_station_fractions():
    """Regression: stations were sampled with the whole fraction row instead of one value per section."""
    secs = [[[x, 0, 0], [x, 0, 1]] for x in (0.0, 0.5, 1.0)]
    m = C.from_sections(secs, {"lo": 0.0, "mid": [0.2, 0.5, 0.8], "hi": 1.0})
    z = [m.verts[m.landmarks[f"mid@{i}"], 2] for i in range(3)]
    assert np.allclose(z, [0.2, 0.5, 0.8])
    assert len(m.verts) == 9 and len(m.faces) == 4


def test_open_routes_rim_onto_outline_and_measures_depth():
    g = grid(9, 9, dome)
    out = C.open_(g, "cage", [[0.3, 0.3], [0.7, 0.3], [0.7, 0.7], [0.3, 0.7]], depth=0.02, lip=0.005, name="p")
    # measured rim-to-floor depth (the curved dome adds to the nominal depth)
    assert 0.018 <= out.meta["opening"]["depth_m"] <= 0.025
    assert VV.topology(out)["non_manifold_edges"] == 0
    assert VV.self_intersections(SD.evaluate(out, 2))["hits"] == 0


def test_split_panels_does_not_fold_on_tight_rows():
    """Regression (Phase 2B.2.2 armor variant): half the gap exceeded the support spacing and folded."""
    secs = [[[x, 0.03 * math.sin(a), 0.03 * math.cos(a)] for a in np.linspace(-1.2, 1.2, 9)] for x in np.linspace(0, 0.3, 7)]
    m = C.from_sections(secs, {"e0": 0, "a": 0.3, "split": 0.4, "b": 0.45, "e1": 1.0})
    m = C.orient(m, [0, 0, 1])
    sp = C.split_panels(m, "split", gap=0.004, support=0.15)
    ev = SD.evaluate(C.solidify(sp, 0.003), 2)
    assert sp.meta["split"]["support_vertices_pushed"] > 0
    assert VV.self_intersections(ev)["hits"] == 0
    assert VV.quality(ev)["needles"] == 0


def test_solidify_closes_the_shell():
    s = C.solidify(grid(), 0.01)
    assert not s.boundary_loops()
    assert VV.topology(s)["non_manifold_edges"] == 0


# -------------------------------------------------------------------------------------- nurbs
def test_bspline_basis_partition_and_exact_interpolation():
    U = N.clamped_knots(8, 3)
    x = np.linspace(0, 1, 101)
    B = N.basis(U, 3, x)[0]
    assert np.allclose(B.sum(1), 1.0)
    pts = np.array([[0, 0, 0], [0.3, 0.2, 0], [0.6, -0.1, 0.1], [1.0, 0.0, 0.0], [1.3, 0.4, 0.0]])
    c = N.interpolate_curve(pts, 3)
    t = N.chord_params(pts)
    assert np.abs(c(t) - pts).max() < 1e-10


def test_knot_insertion_preserves_the_surface():
    s = N.from_sections([[[0, 0, 0], [0, 0.5, 0.1], [0, 1, 0]], [[0.5, 0, 0.05], [0.5, 0.5, 0.2], [0.5, 1, 0.05]], [[1, 0, 0], [1, 0.5, 0.1], [1, 1, 0]]],
                        samples=5, degree=2)
    s2 = N.insert_knot(s, "u", 0.37)
    g = np.linspace(0, 1, 17)
    assert np.abs(s.grid(g, g) - s2.grid(g, g)).max() < 1e-12


def test_trimmed_recess_tight_corners_and_elongated_outline_do_not_fold():
    """Regression (Phase 2B.2.2): walls pointed at the outline centroid and were offset past small
    corner radii, folding at the ends of a slot. Sharp corners are now rejected with a repair hint."""
    from foundry.modeling.benchmark_design import rounded_outline_metric
    s = N.from_sections([[[x, y, 0.02 * math.sin(math.pi * x)] for y in np.linspace(0, 0.3, 6)] for x in np.linspace(0, 1, 8)], samples=6, degree=3)
    quad = [[0.2, 0.42], [0.8, 0.42], [0.8, 0.58], [0.2, 0.58]]
    slot = rounded_outline_metric(quad, 0.006, (0.3, 1.0))  # 6 mm corners, wall offset ~5.9 mm
    m = N.trimmed_recess(s, slot, depth=0.02, draft_deg=6, entry_radius=0.004, max_edge=0.015, trim_max_edge=0.008)
    assert VV.self_intersections(m)["hits"] == 0
    assert VV.quality(m)["needles"] == 0
    assert m.meta["recess"]["depth_m"] == pytest.approx(0.02, abs=1e-6)
    assert m.meta["recess"]["trim_uv_max_error"] < 2e-3
    with pytest.raises(OpError) as e:
        N.trimmed_recess(s, quad, depth=0.02, draft_deg=6, entry_radius=0.004, max_edge=0.015, trim_max_edge=0.008)
    assert e.value.code == "E_GEOMETRY" and "round the outline" in e.value.hint


def test_densify_params_limits_spacing_locally():
    s = N.from_sections([[[x, y, 0] for y in np.linspace(0, 0.5, 4)] for x in np.linspace(0, 2.0, 4)], samples=4, degree=2)
    base = np.linspace(0, 1, 11)
    d = N.densify_params(s, "v", base, 0.4, 0.6, 0.01)
    inside = d[(d >= 0.45) & (d <= 0.55)]
    assert np.diff(inside).max() * 2.0 <= 0.0101  # v spans 2 m
    assert all(np.isclose(d, b).any() for b in base[(base < 0.3) | (base > 0.7)])


# --------------------------------------------------------------------------------- validators
def test_validators_detect_crossings_and_respect_declared_lines():
    a = PolyMesh(np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], float), [(0, 1, 2, 3)])
    b = PolyMesh(np.array([[0.5, 0.5, -0.5], [0.5, 0.5, 0.5], [0.5, 1.5, 0.5], [0.5, 1.5, -0.5]], float), [(0, 1, 2, 3)])
    assert len(VV.cross_hits(a, b)) > 0
    tent = grid(5, 5, lambda u, v: 0.2 * abs(v - 0.5))
    row = set(tent.landmarks[f"r2@{i}"] for i in range(5))
    assert VV.dihedral(tent, 8.0)["sharp_off_declared"] > 0
    assert VV.dihedral(tent, 8.0, row)["sharp_off_declared"] == 0


def test_section_inflections_count_waves():
    x = np.linspace(0, 1, 41)
    rows = [[[xi, y, 0.01 * math.sin(4 * math.pi * xi)] for xi in x] for y in (0.0, 0.5, 1.0)]
    m = C.from_rows(rows)
    r = VV.sections(m, [0, 1, 0], [0.5], step=0.01, k_min=0.5)
    assert r["sections"][0]["inflections"] >= 3


# ----------------------------------------------------------------------------------- assembly
def _box(z0):
    return SD.evaluate(C.solidify(C.orient(grid(3, 3, lambda u, v: z0), [0, 0, 1]), 0.02), 1)


def test_assembly_interfaces_are_contracts_not_whitelists():
    a, b = _box(0.0), _box(0.01)  # b's lower skin sits 1 cm inside a
    none = call("assembly.build", name="t", nodes=[{"name": "a", "mesh": a}, {"name": "b", "mesh": b}])
    assert none.report["violations"] == 1 and "no interface contract" in none.report["pairs"][0]["detail"]
    region = {"region_min": [-0.1, -0.1, -0.1], "region_max": [1.1, 1.1, 0.1]}
    shallow = call("assembly.build", name="t", nodes=[{"name": "a", "mesh": a}, {"name": "b", "mesh": b}],
                   interfaces=[{"a": "a", "b": "b", "kind": "press", "max_depth_m": 0.001, "reason": "test", **region}])
    assert shallow.report["violations"] == 1 and "penetration" in shallow.report["pairs"][0]["detail"]
    ok = call("assembly.build", name="t", nodes=[{"name": "a", "mesh": a, "materials": ["paint"], "provenance": "unit"}, {"name": "b", "mesh": b}],
              interfaces=[{"a": "a", "b": "b", "kind": "press", "max_depth_m": 0.03, "reason": "test", **region}])
    assert ok.report["violations"] == 0 and ok.report["intended"] == 1
    man = {n["name"]: n for n in ok.manifest()["nodes"]}
    assert man["a"]["materials"] == {"slot0": "paint"} and man["a"]["provenance"] == {"source": "unit"}


def test_candidate_gate_rejects_wrong_size():
    s = SD.evaluate(grid(3, 3, lambda u, v: 0.02), 1)
    assert call("candidate.gate", mesh=s, expected_size=[1.0, 1.0, 0.0], size_tolerance=0.2)["accepted"]
    assert not call("candidate.gate", mesh=s, expected_size=[3.0, 3.0, 0.0], size_tolerance=0.2)["accepted"]
