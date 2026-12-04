"""Phase 2B.2.3: independent benchmark spec, recipe compilers and the generic ops they needed.

The spec is authored by analytic design functions (references/phase2b23/make_independent_spec.py),
not derived from Lane A, B or C. These tests keep it reproducible, self-consistent and independent,
and pin the engine changes the recipe compilers depend on."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from foundry.modeling import OpError
from foundry.modeling import cage as C
from foundry.modeling import nurbs as N
from foundry.modeling import phase2b23 as B
from foundry.modeling import subd as SD

ROOT = Path(__file__).resolve().parents[1]
GEN = ROOT / "references" / "phase2b23" / "make_independent_spec.py"


@pytest.fixture(scope="module")
def spec():
    return B.load_spec()


def _gen():
    s = importlib.util.spec_from_file_location("make_independent_spec", GEN)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


# ----------------------------------------------------------------------------------- spec integrity
def test_spec_is_reproducible_from_its_generator(spec):
    m = _gen()
    for comp, fn, p in (("fender", m.fender, m.FENDER), ("door", m.door, m.DOOR), ("fascia", m.fascia, m.FASCIA), ("helmet", m.helmet, m.HELMET)):
        fresh = json.loads(json.dumps(fn(p), default=float))
        assert fresh["construction"] == spec["components"][comp]["construction"], comp
        assert [o["outline_3d"] for o in fresh["features"]["openings"]] == [o["outline_3d"] for o in spec["components"][comp]["features"]["openings"]]


def test_spec_generator_is_independent_of_the_lanes():
    # numpy + math only: no lane, library or earlier spec is imported or referenced in code (the provenance prose may name them)
    import ast
    tree = ast.parse(GEN.read_text(encoding="utf-8"))
    mods = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    mods |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert mods <= {"__future__", "copy", "json", "math", "pathlib", "numpy", "hashlib", "sys"}, mods
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not any(k in x for x in names for k in ("foundry", "benchmark_lanes", "surfacing", "phase2b22", "importlib", "__import__"))


def test_spec_outlines_are_dense_and_inside_their_panels(spec):
    for comp, cs in spec["components"].items():
        for o in cs["features"]["openings"]:
            O = np.asarray(o["outline_3d"])
            seg = np.linalg.norm(np.diff(np.vstack([O, O[:1]]), axis=0), axis=1)
            assert seg.max() <= 0.008, (comp, o["name"], seg.max())  # no long chords cutting into a curved panel
        if "patches" in cs["construction"]:
            allc = np.vstack([np.vstack(p["sections"]) for p in cs["construction"]["patches"]])
            lo, hi = allc.min(0) - 1e-6, allc.max(0) + 1e-6
            for o in cs["features"]["openings"]:
                O = np.asarray(o["outline_3d"])
                assert np.all(O >= lo) and np.all(O <= hi), (comp, o["name"])


def test_spec_has_variants_contracts_and_budgets(spec):
    assert {"fender", "door", "fascia", "helmet"} <= set(spec["variants"])
    for comp, vs in spec["variants"].items():
        assert {"dimensional", "layout"} <= set(vs), comp
    assert len(spec["contracts"]) >= 6
    assert spec["budgets"]["max_edge_m"] == 0.015 and spec["budgets"]["subd_levels"] == 3


# --------------------------------------------------------------------------------- new generic ops
def test_cage_corner_keeps_a_boundary_corner():
    rows = [[[i / 4, j / 4, 0.0] for i in range(5)] for j in range(5)]
    rows[4] = [[i / 4, 1.0 + 0.25 * (1 - abs(i - 2) / 2), 0.0] for i in range(5)]  # border turns at column 2
    g = C.from_rows(rows, row_names=[f"r{j}" for j in range(5)])
    k = g.landmarks["r4@2"]
    smooth = SD.evaluate(g, 3).verts[k]
    sharp = SD.evaluate(C.corner(g, ["r4@2"]), 3).verts[k]
    assert np.linalg.norm(sharp - g.verts[k]) < 1e-12  # the corner is interpolated
    assert np.linalg.norm(smooth - g.verts[k]) > 0.02  # without it the border is rounded off
    with pytest.raises(OpError) as e:
        C.corner(g, ["nope@1"])
    assert e.value.code == "E_LANDMARK"


def _patch(dx, kink=0.0):
    secs = [[[x, y, 0.05 * np.sin(np.pi * y) + kink * (x - dx)] for y in np.linspace(0, 1, 5)] for x in (dx, dx + 0.5, dx + 1.0)]
    return N.from_sections(secs, samples=8, degree=3, name="p")


def test_align_g1_free_end_blends_out_toward_a_border_corner():
    a, b = _patch(0.0), _patch(1.0, kink=0.3)
    full = N.align_g1(a, b, "v1", "v0", 1.0)
    free = N.align_g1(a, b, "v1", "v0", 1.0, free_ends=["end"], free_span=3)
    leg_a = a.P[:, -1] - a.P[:, -2]
    for s in (full, free):
        assert np.allclose(s.P[:, 0], a.P[:, -1])  # G0 on the whole edge
    lf = full.P[:, 1] - full.P[:, 0]
    assert np.allclose(np.cross(lf, leg_a), 0, atol=1e-12)  # full alignment: collinear legs everywhere
    lg = free.P[:, 1] - free.P[:, 0]
    own = b.P[:, 1] - b.P[:, 0]
    assert np.allclose(lg[-1], own[-1])  # the free end keeps B's own leg
    assert np.allclose(lg[:-3], lf[:-3])  # away from the free end the edge is G1-aligned as before
    with pytest.raises(OpError) as e:
        N.align_g1(a, b, "v1", "v0", 1.0, free_ends=["middle"])
    assert e.value.code == "E_PARAM"


# --------------------------------------------------------------------------------- recipe candidates
def test_door_lane_c_candidate_meets_the_spec(spec):
    cs = spec["components"]["door"]
    c = B.build(cs, "door", "C", spec["budgets"])
    assert c["ok"], c.get("error")
    m = B.measure(cs, "C", c["mesh"], c["base"], c["meta"])
    assert m["valid"] and m["self_intersections"]["hits"] == 0
    assert m["dimensions"]["max_abs_error_mm"] < 1.0
    assert abs(m["recesses"]["handle"]["measured"]["median_mm"] - 32.0) < 0.5
    assert m["continuity"]["sharp_off_declared"] == 0
    assert m["reference_validation"]["rms_mm"] < 1.0


def test_fender_lane_b_keeps_border_corners_and_opening_density(spec):
    cs = spec["components"]["fender"]
    c = B.build(cs, "fender", "B", spec["budgets"])
    assert c["ok"], c.get("error")
    assert any(s["op"] == "cage.corner" for s in c["recipe"]["steps"])
    m = B.measure(cs, "B", c["mesh"], c["base"], c["meta"])
    assert m["valid"] and m["self_intersections"]["hits"] == 0
    assert m["dimensions"]["max_abs_error_mm"] < 1.0  # border corners kept: no overshoot past the panel edge


def _cylinder(n=24, rows=7, r=0.15, h=0.3):
    import math
    ring = lambda z: [[r * math.cos(2 * math.pi * k / n + math.pi), r * math.sin(2 * math.pi * k / n + math.pi), z] for k in range(n)]  # noqa: E731
    return C.from_rows([ring(h * j / (rows - 1)) for j in range(rows)], row_names=[f"r{j}" for j in range(rows)], closed_u=True)


def test_opening_on_a_closed_cage_ignores_faces_across_the_seam():
    m = _cylinder()
    # a wide band at the front (u ~ 0.5); the seam (u = 0 / 1) is at the back
    outline = [[0.3, 0.3], [0.7, 0.3], [0.7, 0.62], [0.3, 0.62]]
    out = C.open_(m, "cage", outline, depth=0.0, name="w")
    seam_faces = [k for k, f in enumerate(m.faces) if np.ptp(m.uv[list(f), 0]) > 0.5]
    assert seam_faces and all(tuple(m.faces[k]) in {tuple(f) for f in out.faces} for k in seam_faces)  # seam faces kept
    assert out.meta["opening"]["kind"] == "hole"


def test_local_wall_mode_follows_a_wrapped_opening():
    from foundry.modeling import validate as VV
    m = _cylinder()
    outline = [[0.25, 0.3], [0.75, 0.3], [0.75, 0.62], [0.25, 0.62]]  # wraps 180 deg round the cylinder
    loc = C.open_(m, "cage", outline, depth=0.02, draft_deg=4, lip=0.004, name="v", wall_mode="local")
    rim = [loc.landmarks[f"v_rim@{j}"] for j in range(loc.meta["opening"]["loop"])]
    flo = [loc.landmarks[f"v_wall2@{j}"] for j in range(len(rim))]
    r_rim = np.linalg.norm(loc.verts[rim][:, :2], axis=1)
    r_flo = np.linalg.norm(loc.verts[flo][:, :2], axis=1)
    assert np.allclose(r_rim - r_flo, 0.02, atol=0.004)  # every wall steps in radially by the depth
    assert abs(loc.meta["opening"]["depth_m"] - 0.02) < 0.002
    assert VV.self_intersections(SD.evaluate(loc, 2))["hits"] == 0
    mean = C.open_(m, "cage", outline, depth=0.02, draft_deg=4, lip=0.004, name="v")
    flo_m = [mean.landmarks[f"v_wall2@{j}"] for j in range(len(rim))]
    assert np.ptp(np.linalg.norm(mean.verts[flo_m][:, :2], axis=1)) > 0.01  # one mean normal cannot follow the wrap
    with pytest.raises(OpError) as e:
        C.open_(m, "cage", outline, depth=0.02, name="v", wall_mode="radial")
    assert e.value.code == "E_PARAM"


def test_composite_tessellation_has_no_zero_length_edges_at_seams():
    a = _patch(0.0)
    b = N.align_g1(a, _patch(1.0), "v1", "v0", 1.0)
    comp = N.composite([N.swap_uv(a), N.swap_uv(b)], name="c")
    br = float(comp.breaks[1])
    u = N._with_breaks(np.array([0.0, 0.2, br - 1e-7, br + 3e-7, 0.8, 1.0]), comp.breaks)
    assert np.min(np.diff(u)) > 1e-3 and br in u  # the seam is kept exactly, the near-coincident samples dropped
    m = N.tessellate(comp, max_edge=0.05, max_angle_deg=5.0, tag="c")
    V = m.verts
    lens = [np.linalg.norm(V[f[k]] - V[f[(k + 1) % len(f)]]) for f in m.faces for k in range(len(f))]
    assert min(lens) > 1e-4


def test_declared_feature_proximity_measures_distance_to_the_curve_not_its_samples():
    # a vertex 0.3 mm from a sparsely sampled curve but 15 mm from its nearest sample is on the feature
    from foundry.modeling.mesh import PolyMesh
    m = PolyMesh(np.array([[0.015, 0.0003, 0.0], [0.015, 0.02, 0.0], [0.0, 0.02, 0.0]]), [[0, 1, 2]])
    curve = [[0.0, 0.0, 0.0], [0.03, 0.0, 0.0]]
    assert B.near_vertices(m, [curve], 0.008) == {0}


def test_gap_flush_contract_compares_edges_only_where_both_are_sampled():
    # two flush edges on a crowned side; the b edge starts 30 mm higher, which interpolation used to clamp into a flush error
    from foundry.modeling.mesh import PolyMesh

    def panel(x0, x1, z0):
        z = np.linspace(z0, 0.84, 25)
        y = 0.86 - 0.35 * (z - 0.6) ** 2
        V = np.vstack([np.c_[np.full_like(z, x0), y, z], np.c_[np.full_like(z, x1), y, z]])
        F = [[i, i + 1, 26 + i, 25 + i] for i in range(24)]
        return PolyMesh(V, F, face_tags=["panel"] * len(F))

    spec = {"contracts": [{"id": "C1_t", "kind": "gap_flush", "a": "a", "b": "b", "a_edge": "max_x", "b_edge": "min_x", "z_range": [0.36, 0.84],
                           "gap_m": [0.003, 0.005], "flush_max_m": 0.001, "normal_max_deg": 3.0, "reason": "test"}]}
    built = {("a", "C"): {"ok": True, "mesh": panel(0.8, 1.0, 0.36)}, ("b", "C"): {"ok": True, "mesh": panel(1.004, 1.2, 0.39)}}
    r = [x for x in B.check_contracts(spec, built) if x["lane"] == "C"][0]
    assert r["status"] == "pass" and r["flush_max_mm"] < 0.1 and r["z_compared_m"][0] >= 0.39
