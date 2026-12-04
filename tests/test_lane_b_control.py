"""Phase 2B.2.3: Lane B feature control - crease-to-angle and target-constrained displacement.

The subdivision rules are unchanged; these ops solve for cage inputs (crease sharpness, cage
displacements) against measured outputs of the existing evaluator, and the Blender/OpenSubdiv
cross-check is kept for the cages they produce."""

from __future__ import annotations

import math

import numpy as np
import pytest

from foundry.modeling import OpError, PolyMesh
from foundry.modeling import cage as C
from foundry.modeling import subd as SD
from foundry.modeling import validate as VV
from foundry.modeling.blender_adapter import find_blender, subd_cross_check


def grid(n=7, m=7, z=None):
    rows = [[[i / (n - 1), j / (m - 1), 0.0 if z is None else z(i / (n - 1), j / (m - 1))] for i in range(n)] for j in range(m)]
    return C.from_rows(rows, row_names=[f"r{j}" for j in range(m)])


def ridge():
    return grid(z=lambda u, v: 0.12 * (0.5 - abs(v - 0.5)))


def dome(u, v):
    return 0.05 * (1 - (2 * u - 1) ** 2) * (1 - (2 * v - 1) ** 2)


def limit(m, i, levels=3):
    return SD.evaluate(m, levels).verts[i]


# ------------------------------------------------------------------------------------- crease control
def test_crease_angle_is_solved_on_the_continuous_range_and_the_gap_is_reported():
    g = ridge()
    path = C.row_path(g, "r3")
    angles = []
    for s in (0.0, 1.0, 2.0, 3.0):
        m = g.copy()
        if s:
            m.set_crease(path, s)
        angles.append(C.crease_line_dihedral(m, path, 3)["mean_deg"])
    assert all(b > a for a, b in zip(angles, angles[1:]))  # sharper crease -> larger dihedral
    r = C.crease_to_angle(g, path, 6.0, levels=3)
    cc = r.meta["crease_control"]
    assert abs(cc["achieved_deg"] - 6.0) <= 0.1 and 0 < cc["sharpness"] < 3
    assert C.crease_line_dihedral(r, path, 3)["mean_deg"] == pytest.approx(cc["achieved_deg"], abs=1e-4)
    full = cc["reachable_deg"]["fully_sharp"]
    assert C.crease_to_angle(g, path, full, levels=3).meta["crease_control"]["sharpness"] == 10.0
    semi = cc["reachable_deg"]["semi_sharp"][1]
    with pytest.raises(OpError) as e:  # between the semi-sharp maximum and the fully sharp fold
        C.crease_to_angle(g, path, 0.5 * (semi + full), levels=3)
    assert e.value.code == "E_GEOMETRY" and "gap" in e.value.message and "support_loops" in e.value.hint
    with pytest.raises(OpError) as e:
        C.crease_to_angle(g, path, 40.0, levels=3)
    assert e.value.code == "E_GEOMETRY" and "offset_rows" in e.value.hint
    q = C.crease_to_angle(g, path, 6.0, levels=3, quantize="integer").meta["crease_control"]
    assert q["sharpness"] == 2.0 and q["error_deg"] < 0.5


def test_feature_aligned_support_loops_follow_the_feature_row():
    g = ridge()
    s = C.support_loops(g, "r3", 0.15)
    for side in ("above", "below"):
        idx = C.row_path(s, f"r3_sup_{side}")
        v = s.uv[idx, 1]
        assert np.ptp(v) < 1e-12  # the loop is parallel to the feature row in the construction domain
    assert C.crease_line_dihedral(s, C.row_path(s, "r3"), 3)["mean_deg"] > C.crease_line_dihedral(g, C.row_path(g, "r3"), 3)["mean_deg"]


# ------------------------------------------------------------------------------- target displacement
def test_cage_move_undershoots_and_move_to_target_is_exact():
    d = grid()
    i = d.landmarks["r3@3"]
    L0 = limit(d, i)
    mv = C.move(d, ["r3@3"], [0, 0, 0.02], 0.3)
    got = limit(mv, i)[2] - L0[2]
    assert got < 0.7 * 0.02  # the documented undershoot of a plain control-point move (measured ~60 %)
    mt = C.move_to_target(d, {"r3@3": (L0 + [0, 0, 0.02]).tolist()}, 0.3)
    assert np.linalg.norm(limit(mt, i) - (L0 + [0, 0, 0.02])) < 1e-9
    assert mt.meta["last_edit"]["target_error_max_m"] < 1e-9 and mt.meta["last_edit"]["displacement_gain"][0] > 1
    # several landmarks at once on a curved panel, including tangential targets
    g = grid(z=dome)
    names = ["r2@2", "r2@4", "r4@3"]
    T = {k: (limit(g, g.landmarks[k]) + np.array(dv)).tolist() for k, dv in zip(names, ([0, 0, 0.01], [0.004, 0, -0.006], [0, 0.003, 0.012]))}
    m = C.move_to_target(g, T, 0.25)
    for k, t in T.items():
        assert np.linalg.norm(limit(m, m.landmarks[k]) - t) < 1e-9


def test_target_edit_influence_is_local():
    d = grid(9, 9)
    i = d.landmarks["r4@4"]
    m = C.move_to_target(d, {"r4@4": (limit(d, i) + [0, 0, 0.02]).tolist()}, 0.2)
    dist = np.linalg.norm(d.verts - d.verts[i], axis=1)
    assert np.allclose(m.verts[dist >= 0.2], d.verts[dist >= 0.2], atol=0)  # cage outside the radius untouched
    a, b = SD.evaluate(d, 3).verts, SD.evaluate(m, 3).verts
    far = np.linalg.norm(a - d.verts[i], axis=1) > 0.2 + 3 / 8  # radius + the patch stencil support (two cells, diagonal)
    assert np.abs(b[far] - a[far]).max() < 1e-12
    assert m.meta["last_edit"]["moved_vertices"] < len(d.verts) / 4


def fan(valence):
    V = [[0, 0, 0]]
    for k in range(valence):
        a = 2 * math.pi * k / valence
        V.append([0.5 * math.cos(a), 0.5 * math.sin(a), 0])
        a2 = 2 * math.pi * (k + 0.5) / valence
        V.append([0.7 * math.cos(a2), 0.7 * math.sin(a2), 0.03])
    F = [(0, 1 + 2 * k, 2 + 2 * k, 1 + 2 * ((k + 1) % valence)) for k in range(valence)]
    return PolyMesh(np.array(V, float), F, landmarks={"centre": 0})


@pytest.mark.parametrize("valence", [3, 5, 6])
def test_extraordinary_vertices_hit_their_targets(valence):
    m = fan(valence)
    assert m.valence()[0] == valence
    t = (limit(m, 0) + [0.01, -0.005, 0.02]).tolist()
    out = C.move_to_target(m, {"centre": t})
    assert np.linalg.norm(limit(out, 0) - t) < 1e-9
    assert np.allclose(out.verts[1:], m.verts[1:])  # boundary locked, only the centre moved


def test_mixed_sharp_and_smooth_boundaries():
    g = grid(z=dome)
    path = C.row_path(g, "r3")
    g.set_crease(path[:4], 10.0)  # crease from the open boundary to a dart end mid-panel
    g.set_crease(C.row_path(g, "r1")[1:6], 2.0)  # semi-sharp interior line
    T = {k: (limit(g, g.landmarks[k]) + [0, 0, 0.008]).tolist() for k in ("r3@2", "r3@3", "r5@3", "r1@3")}
    m = C.move_to_target(g, T, 0.2)
    for k, t in T.items():
        assert np.linalg.norm(limit(m, m.landmarks[k]) - t) < 1e-9
    assert m.creases == g.creases  # the edit never changes feature definitions
    with pytest.raises(OpError) as e:
        C.move_to_target(g, {"r0@3": [0.5, 0, 0.01]})
    assert e.value.code == "E_LOCKED"


def cube(s=0.2):
    V = [[x, y, z] for z in (0, s) for y in (0, s) for x in (0, s)]
    F = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    return PolyMesh(np.array(V, float), F, landmarks={"top_corner": 7, "top_a": 4})


def test_closed_solid_with_creases_keeps_targets_and_stays_valid():
    c = cube()
    assert not c.boundary_edges()
    c.set_crease([4, 5, 7, 6, 4], 10.0)  # sharp top loop, smooth elsewhere
    t = (limit(c, 7) + [0.02, 0.02, 0.01]).tolist()
    m = C.move_to_target(c, {"top_corner": t}, 0.1)
    assert np.linalg.norm(limit(m, 7) - t) < 1e-9
    ev = SD.evaluate(m, 3)
    assert not ev.boundary_edges() and VV.self_intersections(ev)["hits"] == 0


def test_panel_split_and_thickness_preserve_targets():
    g = grid(z=dome)
    sp = C.split_panels(g, "r3", gap=0.004)
    i = sp.landmarks["r5@3"]
    t = (limit(sp, i) + [0, 0, 0.006]).tolist()
    m = C.move_to_target(sp, {"r5@3": t}, 0.25)
    assert np.linalg.norm(limit(m, i) - t) < 1e-9
    b = [k for k, f in enumerate(m.faces) if m.face_tags[k].endswith("_b")]
    vb = sorted({v for k in b for v in m.faces[k]})
    assert np.allclose(m.verts[vb], sp.verts[vb])  # the other panel is untouched (shut line kept)
    sh = C.solidify(m, 0.01, crease_rim=2.0)
    ev = SD.evaluate(sh, 2)
    assert not ev.boundary_edges() and VV.self_intersections(ev)["hits"] == 0


@pytest.mark.skipif(find_blender() is None, reason="Blender not installed")
def test_controlled_cages_match_blender(tmp_path):
    g = ridge()
    path = C.row_path(g, "r3")
    cages = {"crease_int": C.crease_to_angle(g, path, 6.0, levels=3, quantize="integer"),
             "target": C.move_to_target(grid(), {"r3@3": [0.5, 0.5, 0.02]}, 0.3)}
    r = subd_cross_check(cages, 3, tmp_path)
    assert r["ok"], r
    for k in cages:
        assert r["cages"][k]["max_dist_m"] < 1e-5, (k, r["cages"][k])
