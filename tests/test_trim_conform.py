"""Phase 2B.2.3: conforming trims and advanced recesses (nurbs.trimmed_recess trim='conform').

Reproduces the 2B.2.2 failure (6 mm rounded slot at 4 mm trim density: 8 self-crossings with
the staircase band) and checks that the conforming trim is valid across coarse, medium and fine
tessellation, that the rim is regular, graded and on the outline, and that every advanced recess
option builds valid geometry or is rejected with a structured error and repair hint."""

from __future__ import annotations

import math

import numpy as np
import pytest

from foundry.modeling import curves as CV
from foundry.modeling import nurbs as N
from foundry.modeling import trim as TR
from foundry.modeling import validate as VV
from foundry.modeling.benchmark_design import rounded_outline_metric
from foundry.modeling.registry import OpError
from foundry.modeling.recipe import run as run_recipe

SLOT_SURF = N.from_sections([[[x, y, 0.02 * math.sin(math.pi * x)] for y in np.linspace(0, 0.3, 6)] for x in np.linspace(0, 1, 8)], samples=6, degree=3)
SLOT = rounded_outline_metric([[0.2, 0.42], [0.8, 0.42], [0.8, 0.58], [0.2, 0.58]], 0.006, (0.3, 1.0))
PANEL = N.from_sections([[[x, y, 0.03 * math.sin(math.pi * x) + 0.02 * y * y] for y in np.linspace(0, 0.4, 6)] for x in np.linspace(0, 1, 8)], samples=6, degree=3)
S_PANEL = TR.local_metric(PANEL, [0.2, 0.2], [0.8, 0.8])
QUAD = [[0.3, 0.3], [0.7, 0.3], [0.7, 0.6], [0.3, 0.6]]


def valid(m):
    q = VV.quality(m)
    return VV.self_intersections(m)["hits"] == 0 and q["needles"] == 0 and q["degenerate"] == 0


def test_legacy_band_reproduces_the_fine_density_fold():
    """The original failure is still reproducible with the 2B.2.2 trim (kept for evidence)."""
    m = N.trimmed_recess(SLOT_SURF, SLOT, depth=0.02, draft_deg=6, entry_radius=0.004, max_edge=0.015, trim_max_edge=0.004, trim="band")
    assert VV.self_intersections(m)["hits"] == 8


@pytest.mark.parametrize("profile,te", [("coarse", 0.012), ("medium", 0.006), ("fine", 0.004), ("extra_fine", 0.003)])
def test_conform_trim_is_valid_across_density_profiles(profile, te):
    m = N.trimmed_recess(SLOT_SURF, SLOT, depth=0.02, draft_deg=6, entry_radius=0.004, max_edge=0.015, trim_max_edge=te)
    assert valid(m), profile
    assert len(m.boundary_loops()) == 1  # outer panel border only: rim, walls and floor are closed
    r = m.meta["recess"]
    assert r["depth_m"] == pytest.approx(0.02, abs=1e-6)
    assert r["trim_max_error_m"] < 1e-5  # rim on the outline
    reg = VV.loop_regularity(m.meta["rim_xyz"])
    assert reg["adjacent_ratio_max"] <= 1.35  # graded rim spacing, no stair-induced jumps


def test_conform_rim_normals_are_closer_to_the_surface_than_legacy():
    """Boundary normal continuity: the auto roll rows keep the rim's smooth normal within ~2 deg
    of the exact surface normal (legacy 3-row roll: ~7.5 deg)."""
    out = {}
    for mode in ("band", "conform"):
        m = N.trimmed_recess(SLOT_SURF, SLOT, depth=0.02, draft_deg=6, entry_radius=0.004, max_edge=0.015, trim_max_edge=0.008, trim=mode)
        out[mode] = VV.shading_normal_error(m, SLOT_SURF, SLOT, 0.015)
    assert out["conform"]["rim"]["max_deg"] < 2.5 < out["band"]["rim"]["max_deg"]
    assert out["conform"]["trim_band"]["p95_deg"] < 0.1


def test_graded_params_have_no_abrupt_density_step():
    base = N.adaptive_params(PANEL, "v", 0.02, 4.0)
    g = TR.graded_params(PANEL, "v", base, 0.4, 0.6, 0.004, grade=0.3)
    d = np.diff(g)
    assert (d[1:] / d[:-1]).max() < 1.45 and (d[:-1] / d[1:]).max() < 1.45
    inside = g[(g > 0.42) & (g < 0.58)]
    assert np.diff(inside).max() * S_PANEL[1] <= 0.0041


def test_mitred_and_variable_radius_corners():
    m = N.trimmed_recess(PANEL, QUAD, 0.015, draft_deg=8, entry_radius=0.003, max_edge=0.015, trim_max_edge=0.006, corner_mode="mitre")
    assert valid(m) and m.meta["recess"]["mitred_corners"] == 4
    var = CV.rounded_outline(QUAD, [0.0, 0.004, 0.012, 0.025], S_PANEL)
    m = N.trimmed_recess(PANEL, var, 0.015, draft_deg=8, entry_radius=0.003, max_edge=0.015, trim_max_edge=0.006, corner_mode="mitre")
    assert valid(m) and m.meta["recess"]["mitred_corners"] == 1
    # round mode refuses the sharp corner and points to the alternatives
    with pytest.raises(OpError) as e:
        N.trimmed_recess(PANEL, QUAD, 0.015, draft_deg=8, entry_radius=0.003, max_edge=0.015, trim_max_edge=0.006)
    assert e.value.code == "E_GEOMETRY" and "mitre" in e.value.hint


def test_free_form_variable_depth_fillet_and_through_openings():
    free = CV.closed_spline_uv([[0.3, 0.35], [0.5, 0.28], [0.72, 0.4], [0.62, 0.62], [0.4, 0.58]], 200, S_PANEL)
    m = N.trimmed_recess(PANEL, free, 0.012, draft_deg=6, entry_radius=0.003, max_edge=0.015, trim_max_edge=0.006, depth_end=0.03, floor_radius=0.004)
    r = m.meta["recess"]
    assert valid(m) and r["depth_min_m"] == pytest.approx(0.012, abs=1e-5) and r["depth_max_m"] == pytest.approx(0.03, abs=1e-5)
    assert any(t.endswith("_fillet") for t in m.face_tags)
    t = N.trimmed_recess(PANEL, free, 0.02, draft_deg=4, entry_radius=0.003, max_edge=0.015, trim_max_edge=0.006, through=True)
    assert valid(t) and len(t.boundary_loops()) == 2 and not any(x.endswith("_floor") for x in t.face_tags)


def test_narrow_slot_floor_and_infeasible_configurations_are_rejected():
    slot = CV.rounded_outline([[0.3, 0.45], [0.7, 0.45], [0.7, 0.5], [0.3, 0.5]], 0.0099, S_PANEL)
    assert valid(N.trimmed_recess(PANEL, slot, 0.01, draft_deg=4, entry_radius=0.002, max_edge=0.015, trim_max_edge=0.005))
    # a deep drafted wall in a tight slot: the offset is tapered (never folded) and the reduction is reported
    m = N.trimmed_recess(PANEL, slot, 0.06, draft_deg=12, entry_radius=0.002, max_edge=0.015, trim_max_edge=0.005)
    r = m.meta["recess"]
    assert valid(m) and r["rim_vertices_with_reduced_offset"] > 0 and r["min_effective_draft_deg"] < 12
    # beyond what tapering can absorb: structured rejection with a repair hint
    with pytest.raises(OpError) as e:
        N.trimmed_recess(PANEL, slot, 0.1, draft_deg=20, entry_radius=0.002, max_edge=0.015, trim_max_edge=0.005)
    assert e.value.code == "E_GEOMETRY" and "mitre" in e.value.hint
    # radii that do not fit the depth
    with pytest.raises(OpError) as e:
        N.trimmed_recess(PANEL, CV.rounded_outline(QUAD, 0.02, S_PANEL), 0.004, entry_radius=0.003, floor_radius=0.006, max_edge=0.015)
    assert e.value.code == "E_GEOMETRY" and "shallow" in e.value.message
    # conform-only options with the legacy trim
    with pytest.raises(OpError) as e:
        N.trimmed_recess(PANEL, CV.rounded_outline(QUAD, 0.02, S_PANEL), 0.01, trim="band", corner_mode="mitre")
    assert e.value.code == "E_PARAM"
    with pytest.raises(OpError):
        CV.rounded_outline(QUAD, [0.2, 0.2, 0.0, 0.0], S_PANEL)  # radii do not fit the edge


def test_recess_spans_adjoining_patches_through_a_composite_surface():
    z = lambda x, y: 0.02 * math.sin(math.pi * y / 0.4) + 0.05 * (x - 0.5) ** 2  # noqa: E731
    a = N.from_sections([[[x, y, z(x, y)] for x in np.linspace(0, 0.5, 6)] for y in np.linspace(0, 0.4, 6)], samples=6, degree=3, name="A")
    b = N.from_sections([[[x, y, z(x, y)] for x in np.linspace(0.5, 1.0, 6)] for y in np.linspace(0, 0.4, 6)], samples=6, degree=3, name="B")
    rec = {"recipe": "span", "steps": [
        {"id": "a", "op": "nurbs.from_sections", "args": {"sections": [[[x, y, z(x, y)] for x in np.linspace(0, 0.5, 6)] for y in np.linspace(0, 0.4, 6)], "samples": 6}},
        {"id": "b", "op": "nurbs.from_sections", "args": {"sections": [[[x, y, z(x, y)] for x in np.linspace(0.5, 1.0, 6)] for y in np.linspace(0, 0.4, 6)], "samples": 6}},
        {"id": "c", "op": "nurbs.composite", "args": {"surfaces": ["$a", "$b"]}},
        {"id": "o", "op": "curve.rounded_outline", "args": {"corners_uv": [[0.35, 0.3], [0.65, 0.3], [0.65, 0.6], [0.35, 0.6]], "radii_m": 0.012, "scale_uv": [1.0, 0.402]}},
        {"id": "r", "op": "nurbs.trimmed_recess", "args": {"surface": "$c", "outline_uv": "$o", "depth": 0.015, "draft_deg": 6, "entry_radius": 0.003,
                                                          "max_edge": 0.015, "trim_max_edge": 0.006}}], "outputs": {"r": "$r", "c": "$c"}}
    res = run_recipe(rec)
    assert res["ok"], res.get("error")
    m, cs = res["outputs"]["r"], res["outputs"]["c"]
    assert valid(m) and len(m.boundary_loops()) == 1
    on_seam = [i for i in range(len(m.verts)) if np.isfinite(m.uv[i]).all() and abs(m.uv[i, 0] - cs.breaks[1]) < 1e-9]
    assert len(on_seam) > 10  # the tessellation conforms to the seam
    with pytest.raises(OpError) as e:
        N.composite([a, a])
    assert e.value.code == "E_GEOMETRY"


def test_mitred_corners_with_a_floor_fillet_stay_monotone():
    """Offset rows of a mitred outline used to overshoot the mitre point when the wall offset
    (with a floor fillet) exceeded the rim spacing; the rows are now monotone."""
    out = CV.rounded_outline([[0.7, 0.25], [0.85, 0.25], [0.85, 0.7], [0.7, 0.7]], [0, 0.01, 0.02, 0], S_PANEL)
    m = N.trimmed_recess(PANEL, out, 0.012, draft_deg=8, entry_radius=0.002, max_edge=0.015, trim_max_edge=0.006, corner_mode="mitre", floor_radius=0.003)
    assert valid(m) and m.meta["recess"]["mitred_corners"] == 2 and any(t.endswith("_fillet") for t in m.face_tags)


def test_several_openings_on_one_surface():
    ops = [{"name": "left", "outline_uv": CV.rounded_outline([[0.15, 0.2], [0.35, 0.2], [0.35, 0.5], [0.15, 0.5]], 0.015, S_PANEL), "depth": 0.02,
            "draft_deg": 6, "entry_radius": 0.003},
           {"name": "centre", "outline_uv": CV.closed_spline_uv([[0.5, 0.3], [0.58, 0.26], [0.64, 0.45], [0.55, 0.6], [0.48, 0.5]], 160, S_PANEL),
            "depth": 0.015, "draft_deg": 4, "entry_radius": 0.003, "through": True},
           {"name": "right", "outline_uv": CV.rounded_outline([[0.74, 0.25], [0.88, 0.25], [0.88, 0.7], [0.74, 0.7]], [0, 0.01, 0.02, 0], S_PANEL),
            "depth": 0.012, "draft_deg": 8, "entry_radius": 0.002, "corner_mode": "mitre", "floor_radius": 0.003}]
    m = N.trimmed_openings(PANEL, ops, max_edge=0.015, trim_max_edge=0.006)
    assert valid(m) and len(m.boundary_loops()) == 2  # panel border + the through aperture
    got = {o["name"]: o for o in m.meta["openings"]}
    assert got["left"]["depth_m"] == pytest.approx(0.02, abs=1e-6) and got["right"]["mitred_corners"] == 2 and got["centre"]["through"]
    assert all(o["trim_max_error_m"] < 1e-5 for o in got.values())
    assert {"patch_left_floor", "patch_right_fillet", "patch_centre_wall"} <= set(m.face_tags)
    near = dict(ops[0], name="near", outline_uv=(np.asarray(ops[0]["outline_uv"]) + [0.21, 0]).tolist())
    with pytest.raises(OpError) as e:
        N.trimmed_openings(PANEL, [ops[0], near], max_edge=0.015, trim_max_edge=0.006)
    assert e.value.code == "E_GEOMETRY" and "too close" in e.value.message
    with pytest.raises(OpError) as e:
        N.trimmed_openings(PANEL, [dict(ops[0], colour="red")])
    assert e.value.code == "E_PARAM"


def test_drawn_pocket_floor_is_the_rim_translated_along_the_draw_direction():
    """draw_direction (V3 revision 6): walls and floor sink along one die-draw direction, so the floor is a rigid
    translation of the footprint (cannot fold on a tightly curved skin). A direction the rim faces away from is refused."""
    D = np.array([0.15, 0.0, -1.0]) / np.linalg.norm([0.15, 0.0, -1.0])  # PANEL's outward side is -z
    op_ = {"name": "pk", "outline_uv": CV.rounded_outline([[0.3, 0.2], [0.6, 0.2], [0.6, 0.6], [0.3, 0.6]], 0.02, S_PANEL), "depth": 0.02,
           "draft_deg": 0, "entry_radius": 0.003, "draw_direction": D.tolist()}
    m = N.trimmed_openings(PANEL, [op_], max_edge=0.015, trim_max_edge=0.006)
    # floor = inset footprint on the curved skin, translated by depth along D: measured from the rim it reads depth plus
    # the skin's rise between rim and footprint (about 0.5 mm on this panel)
    assert valid(m) and 0.02 - 1e-6 <= m.meta["openings"][0]["depth_m"] <= 0.021
    assert "patch_pk_floor" in set(m.face_tags) and VV.self_intersections(m)["hits"] == 0
    with pytest.raises(OpError) as e:
        N.trimmed_openings(PANEL, [dict(op_, draw_direction=[1.0, 0.0, -0.05])], max_edge=0.015, trim_max_edge=0.006)
    assert e.value.code == "E_GEOMETRY"
