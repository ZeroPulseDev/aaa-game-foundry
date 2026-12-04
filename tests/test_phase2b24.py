"""Phase 2B.2.4: trim decimation, closed surface networks, shell-aware thickness, resource guard,
independent cabin spec and the door handle revision."""
import ast
import json
import os
from pathlib import Path

import numpy as np
import pytest

from foundry import resources
from foundry.modeling import network as NW
from foundry.modeling import nurbs as N
from foundry.modeling import shell as SH
from foundry.modeling import trim as TR
from foundry.modeling import validate as VV
from foundry.modeling.mesh import PolyMesh
from foundry.modeling.registry import OpError

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ A. trim row decimation

def test_decimate_loop_follows_the_local_rim_spacing():
    # a loop sampled 1 mm apart on one arc and 8 mm elsewhere (graded rim)
    t = np.concatenate([np.linspace(0, 0.5, 40, endpoint=False), np.linspace(0.5, 2 * np.pi, 60, endpoint=False)])
    X = np.stack([0.1 * np.cos(t), 0.1 * np.sin(t), 0 * t], 1)
    cur = np.arange(len(X))
    corner = np.zeros(len(X), bool)
    seg = np.linalg.norm(np.roll(X, -1, 0) - X, axis=1)
    # global threshold (median spacing) strips the refined arc ...
    kept_global = TR._decimate_loop(X, cur, corner, 0.45 * float(np.median(seg)))
    assert np.sum(kept_global < 40) < 20
    # ... a local one keeps it (nothing is closer than 0.45 x its own spacing)
    loc = 0.45 * np.minimum(seg, np.roll(seg, 1))  # as trim.py: the finer neighbouring rim edge
    kept_local = TR._decimate_loop(X, cur, corner, loc)
    assert len(kept_local) == len(X)
    # rows that really bunch are still decimated, corners always kept
    Xs = X.copy()
    Xs[10:30] = Xs[10] + (Xs[30] - Xs[10]) * np.linspace(0, 1, 20)[:, None] * 0.05
    corner[20] = True
    k = TR._decimate_loop(Xs, cur, corner, loc)
    assert 20 in k and len(k) < len(X)


def test_door_conform_trim_has_no_needles_or_self_intersections():
    from foundry.modeling import benchmark_design as D
    from foundry.modeling import benchmark_lanes as BL
    from foundry.modeling.recipe import run as run_recipe
    spec = D.load_spec()
    c = spec["components"]["door"]
    rec, _ = BL.recipe_c("door", c)
    for st in rec["steps"]:
        if st["op"] == "nurbs.trimmed_recess":
            st["args"]["trim"] = "conform"
    F, _ = D.intent("door", c)
    r = run_recipe(rec, None, {"shape": F})
    assert r["ok"], r.get("error")
    m = [v for v in r["outputs"].values() if isinstance(v, PolyMesh)][0]
    from foundry.modeling.phase2b23 import _tri_mesh
    tm = _tri_mesh(m)
    q = VV.quality(tm)
    assert q["needles"] == 0 and q["degenerate"] == 0
    assert VV.self_intersections(tm)["hits"] == 0


# ------------------------------------------------------------------ B. networks

def _patch(x0, name, z=lambda X, Y: 0.05 * np.sin(X * 2.0) + 0.03 * Y * Y):
    u, v = np.linspace(0, 1, 9), np.linspace(0, 1, 9)
    X, Y = np.meshgrid(x0 + u * 0.5, v * 0.5 - 0.25, indexing="ij")
    S = np.stack([X, Y, z(X, Y)], -1)
    return N.fit_grid(S, u, v, 6, 6, 3, name=name)


def test_network_snaps_g0_aligns_g1_and_welds_watertight():
    a = _patch(0.0, "a")
    b = _patch(0.5, "b", z=lambda X, Y: 0.05 * np.sin(X * 2.0) + 0.03 * Y * Y + 0.1 * (X - 0.5))  # ~5.7 deg kink at the join
    J = [{"a": "a", "a_edge": "u1", "b": "b", "b_edge": "u0", "continuity": "G1"}]
    opn = [["a", "u0"], ["a", "v0"], ["a", "v1"], ["b", "u1"], ["b", "v0"], ["b", "v1"]]
    net = NW.build([a, b], J, open_edges=opn)
    j0 = net.meta["joins"][0]
    assert j0["gap_max_m"] < 1e-12  # shared rows snapped: exact G0
    assert j0["normal_jump_max_deg"] > 3.0  # the kink is real before alignment
    g1 = NW.enforce_g1(net, free_span=0)
    assert g1.meta["joins"][0]["normal_jump_max_deg"] < 0.5
    m = NW.tessellate(g1, 0.03, 5.0)
    loops = m.boundary_loops()
    assert len(loops) == 1  # the join is welded: one outer boundary
    ef = m.edge_faces()
    assert not any(len(v) > 2 for v in ef.values())


def test_fill_loop_boundary_is_exactly_the_given_loop():
    th = np.linspace(0, 2 * np.pi, 80, endpoint=False)
    loop = np.stack([0.3 * np.cos(th), 0.2 * np.sin(th), 0.02 * np.cos(2 * th)], 1)
    s = NW.crown_surface(loop.tolist(), [0, 0, 0.05], controls=[8, 8])
    assert s.fit_report["crown_residual_m"] < 1e-3
    cap = NW.fill_loop(s, loop.tolist(), 0.04, 5.0)
    assert np.allclose(cap.verts[:80], loop, atol=0)
    lp = cap.boundary_loops()
    assert len(lp) == 1 and sorted(lp[0]) == list(range(80))
    from foundry.modeling.phase2b23 import _tri_mesh
    assert VV.quality(_tri_mesh(cap))["needles"] == 0


# ------------------------------------------------------------------ C. shell

def _sphere(r=0.05, nt=30, nph=60):
    th, ph = np.meshgrid(np.linspace(0.3, np.pi - 0.3, nt), np.linspace(0, 2 * np.pi, nph, endpoint=False), indexing="ij")
    P = (np.stack([np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)], -1) * r).reshape(-1, 3)
    F = [(i * nph + j, (i + 1) * nph + j, (i + 1) * nph + (j + 1) % nph, i * nph + (j + 1) % nph) for i in range(nt - 1) for j in range(nph)]
    m = PolyMesh(P, F)
    if float((m.vertex_normals() * P).sum(1).mean()) < 0:
        m = PolyMesh(P, [f[::-1] for f in F])
    return m


def test_quadric_curvature_recovers_a_sphere_radius():
    m = _sphere()
    R = SH.offset_side_radius(m, m.vertex_normals(), -1.0)
    assert np.percentile(R, 50) == pytest.approx(0.05, rel=0.01)


def test_shell_clamps_strict_refuses_and_reports_thinning():
    m = _sphere(r=0.004)  # 4 mm radius: a 5 mm inward offset would fold
    with pytest.raises(OpError) as e:
        SH.shell(m, 0.005, "inside", "strict")
    assert e.value.code == "E_GEOMETRY"
    with pytest.raises(OpError):
        SH.shell(m, 0.005, "inside", "clamp", min_thickness=0.004)
    s = SH.shell(m, 0.005, "inside", "clamp")
    sm = s.meta["shell"]
    assert not sm["meets_requested_thickness"] and sm["min_m"] <= 0.8 * 0.004 + 1e-6
    from foundry.modeling.phase2b23 import _tri_mesh
    tm = _tri_mesh(s)
    assert VV.self_intersections(tm)["hits"] == 0 and VV.quality(tm)["needles"] == 0
    assert sum(1 for v in s.edge_faces().values() if len(v) == 1) == 0  # rim walls close it
    # an unconstrained case meets the request
    ok = SH.shell(_sphere(r=0.05), 0.003, "inside", "strict")
    assert ok.meta["shell"]["meets_requested_thickness"]


# ------------------------------------------------------------------ resources

def test_resource_guard_declines_with_a_reason_and_can_be_bypassed(monkeypatch):
    monkeypatch.delenv("FOUNDRY_IGNORE_RESOURCE_GUARD", raising=False)
    g = resources.guard("impossible job", need_gb=1e6)
    assert not g["ok"] and "deferred" in g["reason"] and g["snapshot"]["free_gb"] >= 0
    monkeypatch.setenv("FOUNDRY_IGNORE_RESOURCE_GUARD", "1")
    assert resources.guard("impossible job", need_gb=1e6)["ok"]
    src = (ROOT / "foundry/resources.py").read_text(encoding="utf-8")
    for forbidden in ("process_iter", ".kill(", ".terminate(", ".suspend(", "nice("):
        assert forbidden not in src  # system-wide figures only; other processes are never touched


# ------------------------------------------------------------------ independent specs

def _imports(path):
    mods = set()
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            mods |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            mods.add((n.module or "").split(".")[0])
    return mods


def test_cabin_spec_is_independent_and_reproducible(tmp_path):
    gen = ROOT / "references/phase2b24/make_cabin_spec.py"
    assert _imports(gen) <= {"__future__", "json", "math", "pathlib", "numpy"}
    import importlib.util
    sp = importlib.util.spec_from_file_location("mcs", gen)
    mod = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(mod)
    mod.OUT = tmp_path / "spec.json"
    mod.main()
    a = json.loads(mod.OUT.read_text(encoding="utf-8"))
    b = json.loads((ROOT / "references/phase2b24/cabin_roof_spec.json").read_text(encoding="utf-8"))
    assert a == b
    ids = {c["id"] for c in b["contracts"]}
    assert ids == {"C7_belt_seat", "C8_glazing_flange", "C9_head_clearance", "C10_shell", "C11_closed_variant"}


def test_door_revision_keeps_the_contract_and_changes_one_dimension():
    gen = ROOT / "references/phase2b24/make_door_revision.py"
    assert _imports(gen) <= {"__future__", "importlib", "json", "math", "pathlib"}
    rev = json.loads((ROOT / "references/phase2b24/door_handle_revision.json").read_text(encoding="utf-8"))
    p23 = json.loads((ROOT / "references/phase2b23/independent_benchmark_spec.json").read_text(encoding="utf-8"))
    c2 = next(c for c in p23["contracts"] if c["id"].startswith("C2"))
    assert rev["contract"] == c2 and c2["min_floor_width_m"] == 0.025
    assert list(rev["changed"]) == ["handles[0].size[1]"]
    calc = rev["prospective_calculation"]
    assert calc["2b23"]["analytic_flat_floor_mm"] < 25.0 <= calc["2b24"]["analytic_flat_floor_mm"]
    for k in ("depth_mm", "draft_deg", "entry_radius_mm", "floor_radius_mm", "corner_radius_mm"):
        assert calc["2b23"][k] == calc["2b24"][k]


# ------------------------------------------------------------------ cabin fixture (one build)

@pytest.mark.skipif(os.environ.get("FOUNDRY_FAST_TESTS") == "1", reason="cabin build ~50 s")
def test_cabin_network_builds_watertight_with_exact_belt_seat():
    from foundry.modeling import phase2b24 as P
    spec = P.load_cabin_spec()
    cb = P.cabin_build(spec)
    t = P._topology(cb["mesh"])
    assert t["non_manifold_edges"] == 0 and t["self_intersections"] == 0
    assert t["quality_triangulated"]["needles"] == 0 and t["quality_triangulated"]["degenerate"] == 0
    assert t["boundary_loops"] == 1 + len(spec["glazing"])  # belt + one flange end per glazing opening
    assert max(j["normal_jump_max_deg"] for j in cb["net"].meta["joins"]) < 0.5
    belt = min(cb["mesh"].boundary_loops(), key=lambda lp: float(cb["mesh"].verts[list(lp)][:, 2].mean()))
    d = P._poly_dist(cb["mesh"].verts[list(belt)], np.asarray(spec["belt_loop"]))
    assert d.max() <= 0.0005
    for o in cb["ring"].meta["openings"]:
        assert o["depth_m"] >= 0.006 and o["trim_max_error_m"] <= 0.001


# ------------------------------------------------------------------ E. panel edges

def test_panel_edge_insets_exactly_without_folding_near_tight_rows():
    # a 0.4 x 0.3 m panel whose second row sits only 1 mm inside the boundary (the case that folded
    # when only the boundary vertices moved, and gave an uneven gap when the inset was clamped)
    xs = np.concatenate([[0.0, 0.001], np.linspace(0.02, 0.38, 10), [0.399, 0.4]])
    ys = np.concatenate([[0.0, 0.001], np.linspace(0.02, 0.28, 8), [0.299, 0.3]])
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    P = np.stack([X, Y, 0.02 * np.sin(3 * X)], -1).reshape(-1, 3)
    nx, ny = len(xs), len(ys)
    F = [(i * ny + j, (i + 1) * ny + j, (i + 1) * ny + j + 1, i * ny + j + 1) for i in range(nx - 1) for j in range(ny - 1)]
    m = PolyMesh(P, F, {}, {}, None, ["panel"] * len(F))
    e = SH.panel_edge(m, gap=0.0035, radius=0.0018, depth=0.009, roll_rows=3, loops="outer")
    lp = e.meta["panel_edge"]["loops"][0]
    want = 0.0035 / 2 + 0.0018
    # measured: distance of the new edge to the original boundary polyline (curved panel: tangent-plane offset)
    assert lp["inset_min_m"] == pytest.approx(want, abs=2e-5) and lp["inset_max_m"] <= want + 2e-5 and lp["clamped_vertices"] == 0
    from foundry.modeling.phase2b23 import _tri_mesh
    tm = _tri_mesh(e)
    assert VV.self_intersections(tm)["hits"] == 0 and VV.quality(tm)["needles"] == 0
    # the panel boundary is `want` inside the original straight edges (plan distance), uniformly
    loop = [i for i in m.boundary_loops()[0]]
    q = e.verts[loop]
    mid = (q[:, 0] > 0.05) & (q[:, 0] < 0.35)
    assert np.allclose(np.minimum(q[mid, 1], 0.3 - q[mid, 1]), want, atol=2e-4)
    assert {"panel_edge_roll", "panel_edge_flange"} <= set(e.face_tags)
