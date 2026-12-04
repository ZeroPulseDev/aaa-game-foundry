"""Phase 2B.2.1 regression tests: Kestrel GT V2 exterior, stance, intersections, drawings.

The thresholds below are the values measured at the 2B.2.1 checkpoint (regression guards), not
claims of perfection: remaining defects are listed in docs/phase2b21_report.md.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from foundry.automotive import drawings as D
from foundry.automotive import stance
from foundry.automotive import validate as V
from foundry.automotive.assemble import _swept_radius, build_all
from foundry.automotive.curves import Spline1D
from foundry.automotive.intersect import find_intersections, intended_reason
from foundry.automotive.layout import PanelMesh, finish_panel
from foundry.automotive.spec import DesignSpec

REPO = Path(__file__).resolve().parents[1]
SPEC_V1 = REPO / "references" / "phase2b" / "zp_kestrel_gt" / "design_spec.json"
SPEC_V2 = REPO / "references" / "phase2b" / "zp_kestrel_gt_v2" / "design_spec.json"
V2_KEYS = ("character_line", "sculpt", "suspension", "fascia_v2")


@pytest.fixture(scope="module")
def spec2():
    return DesignSpec.load(SPEC_V2)


@pytest.fixture(scope="module")
def built2(spec2):
    return build_all(spec2)


# ------------------------------------------------------------------ fast, geometry-free tests
def test_v1_spec_carries_no_v2_opt_ins():
    d = json.loads(SPEC_V1.read_text(encoding="utf-8"))
    for k in V2_KEYS:
        assert k not in d, k
    assert "tangent_foot" not in d["rail"] and "flange_bisector" not in d["panels"]
    assert "layout_v2" not in d["front"] and "layout_v2" not in d["rear"]


def test_v2_spec_is_original_and_records_its_baseline(spec2):
    spec2.validate()
    assert spec2.data["design_id"] == "zp_kestrel_gt_v2"
    assert spec2.data["revision"]["baseline_commit"] == "83ce406"
    for k in V2_KEYS:
        assert k in spec2.data, k


def test_spline_clamped_slopes_and_natural_default():
    x, y = np.array([0.0, 1.0, 2.0, 3.0]), np.array([0.0, 1.0, 0.5, 2.0])
    nat = Spline1D(x, y)
    cl = Spline1D(x, y, slope_lo=0.3, slope_hi=-0.7)
    assert np.allclose(cl(x), y) and np.allclose(nat(x), y)
    assert abs(cl.deriv(1e-6, eps=1e-7) - 0.3) < 1e-4 and abs(cl.deriv(3 - 1e-6, eps=1e-7) + 0.7) < 1e-4
    h = 1e-3  # natural end: zero curvature
    assert abs((nat(2 * h) - 2 * nat(h) + nat(0.0)) / h ** 2) < 1e-2


def test_pillar_foot_rail_is_c1(spec2):
    """A-pillar foot (rail_x0) and backlight base (rail_x1): L5 has no slope break (V1: C0)."""
    v1 = DesignSpec.load(SPEC_V1)
    h = 0.002
    for s, expect_c1 in ((spec2, True), (v1, False)):
        for x0 in (s.rail_x0, s.rail_x1):
            a = np.array(s.rail_point(x0 + h)[:2]) - np.array(s.rail_point(x0)[:2])
            b = np.array(s.rail_point(x0)[:2]) - np.array(s.rail_point(x0 - h)[:2])
            jump = float(np.abs(a / h - b / h).max())
            if expect_c1:
                assert jump < 0.06, (x0, jump)
            elif x0 == s.rail_x0:
                assert jump > 0.15, jump  # documents the V1 defect the opt-in removes


def test_swept_liner_radius_covers_steer_and_bump_envelope(spec2):
    sus = spec2.data["suspension"]
    for front in (True, False):
        tire = spec2.tire_f if front else spec2.tire_r
        rl = _swept_radius(tire, sus, front)
        env = stance.tyre_envelope(tire.radius, tire.width)
        lock = sus["steer_lock_deg"] if front else 0.0
        bump = sus["front_bump" if front else "rear_bump"]
        for st in (-lock, 0.0, lock):
            a = math.radians(st)
            R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
            p = env @ R.T + [0, 0, bump]
            ang = np.arctan2(p[:, 2], p[:, 0])
            rad = np.hypot(p[:, 0], p[:, 2])
            need = np.array([rl(t) for t in ang])
            assert np.all(need >= rad + sus["liner_clearance"] - 1e-3)


def test_intersection_detector_finds_crossings_not_contacts():
    def quad(name, pts):
        return NS(name=name, category="x", verts=np.array(pts, float), faces=[(0, 1, 2, 3)])
    a = quad("A", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)])
    crossing = quad("B", [(0.5, -0.5, -0.5), (0.5, 1.5, -0.5), (0.5, 1.5, 0.5), (0.5, -0.5, 0.5)])
    touching = quad("C", [(1, 0, 0), (2, 0, 0), (2, 1, 0), (1, 1, 0)])  # shares an edge only
    far = quad("D", [(0, 0, 2), (1, 0, 2), (1, 1, 2), (0, 1, 2)])
    r = find_intersections([a, crossing, touching, far])
    pairs = {(p["a"], p["b"]) for p in r["pairs"]}
    assert ("A", "B") in pairs or ("B", "A") in pairs
    assert not any("C" in p or "D" in p for p in pairs)
    assert intended_reason("mirror_L", "door_L") and intended_reason("headlamp_L_housing", "headlamp_L_lens")
    assert intended_reason("door_L", "trim_belt_L") is None and intended_reason("tyre_RL", "rear_diffuser") is None


def _hinge(angle_deg: float, n: int = 6):
    """Two strips meeting along x at a convex hinge (exterior angle ``angle_deg``)."""
    a = math.radians(angle_deg)
    xs = np.linspace(0, 0.3, n)
    ws = np.linspace(0, 0.1, n)
    up = np.array([[x, 0.0, 0.0] for w in ws for x in xs]) + np.array([[0, 1, 0]]) * np.repeat(ws, n)[:, None]
    dn = np.array([[x, 0.0, 0.0] for w in ws for x in xs]) + np.array([[0, -math.cos(a), -math.sin(a)]]) * np.repeat(ws, n)[:, None]
    f = [(j * n + i, j * n + i + 1, (j + 1) * n + i + 1, (j + 1) * n + i) for j in range(n - 1) for i in range(n - 1)]
    fd = [tuple(reversed(q)) for q in f]
    uv = np.zeros((n * n, 2))
    tags = np.array(["panel"] * (n * n), dtype=object)
    return (PanelMesh("up", up, np.array(f), uv, tags.copy(), {}), PanelMesh("dn", dn, np.array(fd), uv, tags.copy(), {}))


def test_seam_bisector_flanges_do_not_cross_at_convex_seams():
    from foundry.automotive.assemble import _seam_bisector
    for ang in (40.0, 70.0):
        up, dn = _hinge(ang)
        look = _seam_bisector([up, dn])

        def fin(pm, bis):
            g = finish_panel(pm, 0.0035, 0.0018, lambda t: 0.012, flange_normal=look if bis else None)
            return NS(name=pm.label, category="x", verts=g.verts, faces=g.faces)
        own = find_intersections([fin(up, False), fin(dn, False)])
        bis = find_intersections([fin(up, True), fin(dn, True)])
        assert own["pairs"], ang  # the V1 construction crosses at these angles
        assert not bis["pairs"], (ang, bis["pairs"])


def test_drawing_hides_lines_behind_faces(tmp_path):
    wall = NS(name="w", category="body_panel", material="paint", verts=np.array([(0, -1, -1), (0, 1, -1), (0, 1, 1), (0, -1, 1)], float),
              faces=[(0, 1, 2, 3)])
    behind = np.array([[[-0.5, -0.5, 0.0], [-0.5, 0.5, 0.0]]])  # behind the wall seen from +x
    front = np.array([[[0.5, -0.5, 0.2], [0.5, 0.5, 0.2]]])
    p = tmp_path / "d.png"
    D.render_view([wall], "front", p, line_sets=[(behind, (255, 0, 0), 3), (front, (0, 0, 255), 3)], width_px=400)
    from PIL import Image
    im = np.asarray(Image.open(p).convert("RGB")).astype(int)
    red = ((im[..., 0] > 200) & (im[..., 1] < 60) & (im[..., 2] < 60)).sum()
    blue = ((im[..., 2] > 200) & (im[..., 0] < 60) & (im[..., 1] < 60)).sum()
    assert red == 0 and blue > 50


# ------------------------------------------------------------------ V2 build (one build per module)
def test_v2_polygon_quality_and_symmetry(built2):
    comps, _ = built2
    for c in comps:
        q = V.polygon_quality(c.verts, c.faces)
        assert q["needles"] == 0 and q["degenerate"] == 0, (c.name, q)
    assert V.mirror_symmetry(comps)["max_deviation_m"] < 1e-9


def test_v2_package_width_and_dimensions(built2, spec2):
    comps, _ = built2
    pkg = V.measure_package(comps, spec2)
    assert abs(pkg["width_body"]["delta_mm"]) <= 3.0, pkg["width_body"]
    for key in ("length", "height", "wheelbase", "track_front", "track_rear"):
        assert abs(pkg[key]["delta_mm"]) <= 5, (key, pkg[key])


def test_v2_continuity_regression_guard(built2):
    _, info = built2
    fl = info["body"].feature_lines
    total = 0
    for region, label, pm in info["design_panels"]:
        r = V.panel_continuity(region, label, pm, fl.get(region))
        total += r["defect_candidates"]
        if region == "main" and label == "glass_windshield":
            assert r["defect_candidates"] == 0, r["defect_examples"]  # the 2B.2 windshield / pillar kink is gone
        if label in ("fender_front", "front_bumper"):
            assert r["defect_candidates"] == 0, (label, r["defect_examples"])  # 2B.2.2: fender/cowl edge fixed
    assert total <= 2, total  # V1: 107; 2B.2.1: 5; 2B.2.2: 2 (rear-bumper corner at Kr, open)


def test_v2_declared_character_line_is_a_crease(built2):
    _, info = built2
    counts = {}
    for region, label, pm in info["design_panels"]:
        r = V.panel_continuity(region, label, pm, info["body"].feature_lines.get(region))
        for k, v in r["sharp_edges"].items():
            counts[k] = counts.get(k, 0) + v
    assert counts.get("intended:side_character_line", 0) > 100
    assert counts.get("intended:hood_corner_line", 0) > 0 and counts.get("intended:deck_corner_line", 0) > 0
    # 2B.2.2: the tip split must not soften the corner creases (curved tip seams took them from
    # 20 / 20 sharp edges to 6 / 0 and were rejected; see docs/phase2b22_remediation.md)
    assert counts["intended:hood_corner_line"] >= 20 and counts["intended:deck_corner_line"] >= 20, counts


def test_v2_pillar_seams_are_g1(built2):
    _, info = built2
    seams = {(s["a"], s["b"]): s for s in V.seam_continuity(info["design_panels"], info["body"].feature_lines)}
    for key, lim in ((("main:pillars", "main:trim_cowl"), 5.0), (("main:door", "main:pillars"), 6.0)):
        s = seams.get(key) or seams.get(key[::-1])
        if s is not None:
            assert s["normal_jump_deg"]["max"] <= lim, (key, s["normal_jump_deg"])


def test_v2_mirror_plane_is_g1(built2):
    _, info = built2
    for m in V.mirror_plane_continuity(info["design_panels"]):
        assert m["crease_deg"]["max"] <= 1.0, m


def test_v2_stance_clearance_coverage_and_ground(built2, spec2):
    comps, _ = built2
    r = stance.evaluate(spec2, comps)
    assert r["all_pass"], [c for c in r["cases"] if not c["pass"]]
    assert min(c["coverage_m"] for c in r["fender_coverage"]) >= 0.0
    assert r["ground"]["min_body_z_m"] >= spec2.pk["ground_clearance"] - 1e-4


def test_v2_openings_have_real_depth(built2):
    comps, info = built2
    by = {c.name: c for c in comps}
    for name in ("headlamp_L_housing", "taillamp_L_housing", "grille_bezel", "intake_L_duct", "exhaust_L_recess"):
        assert name in by, name
    from foundry.automotive.phase2b21 import recess_depths
    d = recess_depths(comps, info["voids"])
    for k in ("headlamp_L_housing", "taillamp_L_housing", "intake_L_duct", "exhaust_L_recess"):
        assert d[k]["max_depth_m"] >= 0.025, (k, d[k])
    assert d["headlamp_L_lens"]["median_m"] > 0.005  # lens set back inside the housing, not flush


def test_v2_no_wheel_or_cabin_interpenetration(built2):
    comps, _ = built2
    keep = [c for c in comps if c.category in ("wheel", "aero", "liner", "interior_placeholder", "body_panel")
            and not c.name.startswith(("brake", "caliper", "rim"))]
    r = find_intersections(keep)
    bad = [p for p in r["pairs"] if p["a"].startswith("tyre") or p["b"].startswith("tyre")]
    assert not bad, bad


# ------------------------------------------------------------------ Phase 2B.2.2 item 7 guards
def test_v2_finish_needs_no_sliver_pass(built2):
    """Folds are fixed at the source: the export sliver pass stays on but finds nothing to drop."""
    _, info = built2
    sl = info.get("slivers") or {}
    assert sum(x["dropped_folded_faces"] for x in sl.values()) == 0, sl
    assert sum(x["collapsed_edges"] for x in sl.values()) == 0, sl


def test_v2_panel_finish_turns_no_design_face_over(built2, spec2):
    _, info = built2
    gap, rad = spec2.data["panels"]["gap"], spec2.data["panels"]["edge_radius"]
    flipped = {}
    for region, label, pm in info["design_panels"]:
        if label.startswith(("glass", "void:")):
            continue
        fin = finish_panel(pm, gap, rad, lambda t: 0.01, fold_guard=True)
        F = np.asarray(pm.faces)
        P0, P1 = pm.verts, fin.verts[:len(pm.verts)]
        a, b, c, d = (P0[F[:, k]] for k in range(4))
        nrm = np.cross(c - a, d - b)
        bad = np.zeros(len(F), bool)
        for i0, i1, i2 in ((0, 1, 2), (0, 2, 3), (0, 1, 3), (1, 2, 3)):
            t0 = (np.cross(P0[F[:, i1]] - P0[F[:, i0]], P0[F[:, i2]] - P0[F[:, i0]]) * nrm).sum(1)
            t1 = (np.cross(P1[F[:, i1]] - P1[F[:, i0]], P1[F[:, i2]] - P1[F[:, i0]]) * nrm).sum(1)
            bad |= (t0 > 0) & (t1 <= 0)
        if bad.any():
            flipped[f"{region}:{label}"] = int(bad.sum())
    assert not flipped, flipped  # 2B.2.1 finish: 58 turned-over design faces (33 on the belt trim)


def test_v2_layout_splits_the_tips_and_declares_the_rear_runout(built2):
    _, info = built2
    body = info["body"]
    labels = {l for _, l, _ in info["design_panels"]}
    assert {"fender_front", "quarter", "hood", "decklid"} <= labels
    rr = body.runout_report["rear"]
    assert rr["stations"] == rr["of"] and rr["max_residual_m"] <= 0.002
    assert any(f["name"] == "belt_crease_T3_runout" for f in body.feature_lines["rear"])


def test_v2_intersections_follow_interface_contracts(built2, spec2):
    from foundry.automotive.interfaces import load_contracts
    comps, _ = built2
    r = find_intersections(comps, contracts=load_contracts(spec2))
    assert r["classification"].startswith("interface contracts")
    bad = [(p["a"], p["b"], p.get("violations")) for p in r["pairs"] if not p["intended"]]
    assert not bad and not r["contract_violations"], bad  # 2B.2.1: 21 unintended pairs

