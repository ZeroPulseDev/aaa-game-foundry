"""Phase 2B.2.2 item 7 regression tests: folded faces, interface contracts, panel finish guards.

Synthetic, geometry-only tests. The full-vehicle guards (no sliver drops, contract verdicts,
defect counts) live in tests/test_kestrel_v2.py next to the module-scoped V2 build.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from foundry.automotive import interfaces as IF
from foundry.automotive.intersect import find_intersections
from foundry.automotive.layout import PanelMesh, boundary_vertices, finish_panel, mirror_weld
from foundry.automotive.spec import DesignSpec

REPO = Path(__file__).resolve().parents[1]
SPEC_V2 = REPO / "references" / "phase2b" / "zp_kestrel_gt_v2" / "design_spec.json"
GAP, RAD = 0.0035, 0.0018


def _grid(xs, ys_of_x, label="p"):
    """Quad grid over columns xs; ys_of_x(x) gives the row positions (z = 0, normal +z)."""
    rows = [ys_of_x(x) for x in xs]
    nj = len(rows[0])
    v = np.array([[x, y, 0.0] for x, r in zip(xs, rows) for y in r])
    f = np.array([(i * nj + j, (i + 1) * nj + j, (i + 1) * nj + j + 1, i * nj + j + 1)
                  for i in range(len(xs) - 1) for j in range(nj - 1)])
    tags = np.array(["panel"] * len(v), dtype=object)
    return PanelMesh(label, v, f, np.zeros((len(v), 2)), tags, {})


def _flipped(pm, fin):
    """Design quads whose finished copy has any triangle (either diagonal) turned over."""
    F = np.asarray(pm.faces)
    P0, P1 = pm.verts, fin.verts[:len(pm.verts)]
    a, b, c, d = (P0[F[:, k]] for k in range(4))
    nrm = np.cross(c - a, d - b)
    bad = np.zeros(len(F), bool)
    for i0, i1, i2 in ((0, 1, 2), (0, 2, 3), (0, 1, 3), (1, 2, 3)):
        t0 = (np.cross(P0[F[:, i1]] - P0[F[:, i0]], P0[F[:, i2]] - P0[F[:, i0]]) * nrm).sum(1)
        t1 = (np.cross(P1[F[:, i1]] - P1[F[:, i0]], P1[F[:, i2]] - P1[F[:, i0]]) * nrm).sum(1)
        bad |= (t0 > 0) & (t1 <= 0)
    return int(bad.sum())


# ------------------------------------------------------------------ item 1: folds at the source
def test_mirror_weld_snap_closes_the_symmetry_slit():
    # half panel whose plane-side boundary drifted by up to 3e-6 m (sculpt displacement)
    pm = _grid(np.linspace(0, 0.1, 6), lambda x: np.linspace(0.0, 0.05, 4))
    on = np.abs(pm.verts[:, 1]) < 1e-12
    pm.verts[on, 1] = np.linspace(-3e-6, 3e-6, on.sum())
    loose = mirror_weld(pm, tol=1e-6)
    snapped = mirror_weld(pm, tol=1e-5, snap=True)
    nb = lambda m: int(boundary_vertices(np.asarray(m.faces), len(m.verts))[np.abs(m.verts[:, 1]) < 1e-5].sum())
    assert nb(loose) > 2  # unwelded vertices on the plane: a zero-width slit the finish folds
    assert nb(snapped) == 2  # only the two ends of the welded seam remain on the outer boundary
    assert np.all(snapped.verts[np.abs(snapped.verts[:, 1]) < 1e-5, 1] == 0.0)


def test_fold_guard_keeps_a_narrow_tip_from_turning_over():
    # one-cell-wide strip tapering from 12 mm to 0.6 mm: the nominal shrink (gap/2 + radius) is
    # wider than the tip, so both sides cross and the tip faces turn over without the guard
    xs = np.linspace(0.0, 0.2, 21)
    pm = _grid(xs, lambda x: np.array([0.0, 0.012 - 0.0114 * x / 0.2]))
    plain = finish_panel(pm, GAP, RAD, lambda t: 0.01)
    guarded = finish_panel(pm, GAP, RAD, lambda t: 0.01, fold_guard=True)
    assert _flipped(pm, plain) > 0
    assert _flipped(pm, guarded) == 0
    info = guarded.meta["fold_guard"]
    assert info["guarded_vertices"] > 0 and 0 < info["min_kept_shrink_m"] < GAP / 2 + RAD


def test_fold_guard_leaves_wide_cells_alone():
    pm = _grid(np.linspace(0, 0.2, 9), lambda x: np.linspace(0.0, 0.1, 5))
    a = finish_panel(pm, GAP, RAD, lambda t: 0.01)
    b = finish_panel(pm, GAP, RAD, lambda t: 0.01, fold_guard=True)
    assert b.meta["fold_guard"]["guarded_vertices"] == 0
    assert np.allclose(a.verts, b.verts)


def test_gap_for_gives_no_gap_against_glass():
    pm = _grid(np.linspace(0, 0.2, 9), lambda x: np.linspace(0.0, 0.1, 5))
    pm.boundary_tag[:] = np.where(pm.verts[:, 1] > 0.099, "glass_side", "door")
    bnd = boundary_vertices(np.asarray(pm.faces), len(pm.verts))
    fin = finish_panel(pm, GAP, 0.0008, lambda t: 0.01, gap_for=lambda t: 0.0 if t.startswith("glass") else GAP)
    shrink = np.linalg.norm(fin.verts[:len(pm.verts)] - pm.verts, axis=1)
    mid = (pm.verts[:, 0] > 0.03) & (pm.verts[:, 0] < 0.17) & bnd
    glass = mid & (pm.verts[:, 1] > 0.099)
    other = mid & (pm.verts[:, 1] < 0.001)
    assert np.allclose(shrink[glass], 0.0008, atol=1e-9)
    assert np.allclose(shrink[other], GAP / 2 + 0.0008, atol=1e-9)


def test_seam_clearance_keeps_flanges_on_their_own_side_of_a_sharp_crest():
    from foundry.automotive.assemble import _seam_bisector
    n = 7
    xs, ws = np.linspace(0, 0.3, n), np.linspace(0, 0.1, n)
    a = math.radians(115.0)  # sharp crest: the two panels meet at a 65 deg included angle
    up = np.array([[x, w, 0.0] for w in ws for x in xs])
    dn = np.array([[x, -math.cos(a) * w, -math.sin(a) * w] for w in ws for x in xs])
    f = np.array([(j * n + i, j * n + i + 1, (j + 1) * n + i + 1, (j + 1) * n + i) for j in range(n - 1) for i in range(n - 1)])
    tags = np.array(["panel"] * (n * n), dtype=object)
    pu = PanelMesh("up", up, f, np.zeros((n * n, 2)), tags.copy(), {})
    pd = PanelMesh("dn", dn, f[:, ::-1].copy(), np.zeros((n * n, 2)), tags.copy(), {})
    look = _seam_bisector([pu, pd])
    clr = 0.0015
    for pm in (pu, pd):
        fin = finish_panel(pm, GAP, RAD, lambda t: 0.012, flange_normal=look, seam_clearance=clr)
        new = fin.verts[len(pm.verts):]
        bis = look(np.array([[0.15, 0.0, 0.0]]))[0]
        m = np.cross([1.0, 0, 0], bis)
        side = pm.verts[pm.verts[:, 1] ** 2 + pm.verts[:, 2] ** 2 > 0.05 ** 2].mean(0)
        m = m if np.dot(side, m) > 0 else -m
        mid = (new[:, 0] > 0.01) & (new[:, 0] < 0.29) & (np.hypot(new[:, 1], new[:, 2]) < 0.03)
        assert mid.any()
        assert (new[mid] @ m).min() >= clr / 2 - 1e-9, pm.label


# ------------------------------------------------------------------ item 3: interface contracts
def _c(**kw):
    c = {"name": "t", "a": "part_?", "b": "skin", "kind": "bonded", "max_depth_m": 0.002, "reason": "r",
         "region": {"type": "aabb", "lo": [0, 0, 0], "hi": [1, 1, 1], "mirror_y": True}}
    c.update(kw)
    return c


def test_contract_schema_is_validated():
    IF.validate_contract(_c())
    for bad in ({"kind": "glued"}, {"max_depth_m": 0.0}, {"max_depth_m": 0.5}, {"region": {"type": "cone"}}):
        with pytest.raises(ValueError):
            IF.validate_contract(_c(**bad))
    c = _c()
    del c["reason"]
    with pytest.raises(ValueError):
        IF.validate_contract(c)


def test_contract_accepts_only_hits_inside_region_and_depth():
    cs = [_c()]
    inside = np.array([[0.5, -0.5, 0.5], [0.2, 0.3, 0.4]])  # mirror_y folds |y|
    ok = IF.classify("part_L", "skin", inside, np.array([0.001, 0.002]), cs)
    assert ok["intended"] and ok["contract"] == ["t"] and ok["violations"] == 0
    deep = IF.classify("skin", "part_R", inside, np.array([0.001, 0.003]), cs)  # either order
    assert not deep["intended"] and deep["too_deep"] == 1 and deep["outside_region"] == 0
    out = IF.classify("part_L", "skin", np.array([[0.5, 0.5, 0.5], [1.5, 0.5, 0.5]]), np.array([0.001, 0.001]), cs)
    assert not out["intended"] and out["outside_region"] == 1 and out["violation_example_m"] == [1.5, 0.5, 0.5]
    none = IF.classify("door_L", "skin", inside, np.array([0.001, 0.001]), cs)
    assert not none["intended"] and none["contract"] is None


def test_legacy_classification_only_without_contracts():
    r = IF.classify("mirror_L", "door_L", np.zeros((1, 3)), np.zeros(1), None)
    assert r["intended"] and r["classification"] == "legacy name pattern"
    r = IF.classify("mirror_L", "door_L", np.zeros((1, 3)), np.zeros(1), [])
    assert not r["intended"]  # a spec with contracts gets no name-pattern excuse


def test_find_intersections_reports_contract_violations():
    from types import SimpleNamespace as NS

    def quad(name, pts):
        return NS(name=name, category="x", verts=np.array(pts, float), faces=[(0, 1, 2, 3)])
    skin = quad("skin", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)])
    root = quad("part_L", [(0.5, 0.2, -0.001), (0.6, 0.2, -0.001), (0.6, 0.2, 0.05), (0.5, 0.2, 0.05)])
    near = [_c(region={"type": "aabb", "lo": [0.4, 0.1, -0.01], "hi": [0.7, 0.3, 0.01]})]
    far = [_c(region={"type": "aabb", "lo": [0.0, 0.6, -0.01], "hi": [0.2, 0.9, 0.01]})]
    shallow = [_c(region=near[0]["region"], max_depth_m=0.0005)]
    r = find_intersections([skin, root], contracts=near)
    assert r["pairs"] and r["pairs"][0]["intended"] and not r.get("contract_violations")
    assert r["pairs"][0]["max_depth_m"] == pytest.approx(0.001, abs=2e-4)
    for cs in (far, shallow):
        r = find_intersections([skin, root], contracts=cs)
        assert not r["pairs"][0]["intended"] and r["contract_violations"], cs


def test_v2_spec_contracts_load_with_resolved_wheel_bands():
    spec = DesignSpec.load(SPEC_V2)
    cs = IF.load_contracts(spec)
    assert cs and len(cs) >= 15
    assert all(c.get("derivation") for c in cs)  # every region / depth says how it was measured
    bands = [c for c in cs if c["region"]["type"] == "wheel_band"]
    assert bands and all(len(c["region"]["centres"]) == 4 for c in bands)
    # rims / tyres carry no contract: any rim-tyre hit would count as unintended
    assert not [c for c in cs if "tyre" in c["a"] + c["b"]]
