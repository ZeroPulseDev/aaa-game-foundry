"""Phase 2B.1/2B.2 regression tests: design spec, section field, patch layout, Gordon regions,
panelized exterior quality, continuity classification and the design-sheet scale round trip."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from foundry.automotive import validate as V
from foundry.automotive import views
from foundry.automotive.assemble import build_all
from foundry.automotive.coupe import GordonRegion, _curve_fn
from foundry.automotive.layout import Layout
from foundry.automotive.spec import T_LANDMARKS, DesignSpec, SectionField

REPO = Path(__file__).resolve().parents[1]
SPEC = REPO / "references" / "phase2b" / "zp_kestrel_gt" / "design_spec.json"


@pytest.fixture(scope="module")
def spec():
    return DesignSpec.load(SPEC)


@pytest.fixture(scope="module")
def built(spec):
    return build_all(spec)


def test_spec_is_consistent_and_original(spec):
    spec.validate()
    d = spec.data
    assert "not derived from any manufacturer" in d["description"]
    pk = d["package"]
    assert pk["front_overhang"] + pk["wheelbase"] + pk["rear_overhang"] == pytest.approx(pk["length"])


def test_spec_validation_rejects_inconsistent_package():
    data = json.loads(SPEC.read_text(encoding="utf-8"))
    bad = copy.deepcopy(data)
    bad["package"]["wheelbase"] += 0.05
    with pytest.raises(ValueError):
        DesignSpec(bad).validate()
    bad = copy.deepcopy(data)
    bad["package"]["height"] += 0.03
    with pytest.raises(ValueError):
        DesignSpec(bad).validate()


def test_section_field_respects_creases():
    # A section with a hard tangent break at t = 0.5 must not overshoot next to it.
    xs = np.linspace(0, 1, 6)
    ts = np.linspace(0, 1, 21)
    P = np.zeros((len(xs), len(ts), 3))
    P[:, :, 0] = xs[:, None]
    P[:, :, 1] = np.where(ts <= 0.5, ts * 0.02, 0.01 + (ts - 0.5) * 2.0)[None, :]
    f_cr = SectionField(xs, ts, P, crease_ts=[0.5])
    tq = np.linspace(0.3, 0.7, 401)
    y = f_cr(np.full_like(tq, 0.5), tq)[:, 1]
    assert np.all(np.diff(y) >= -1e-12), "crease-aware interpolation must stay monotonic"
    f_plain = SectionField(xs, ts, P)
    y2 = f_plain(np.full_like(tq, 0.5), tq)[:, 1]
    assert np.any(np.diff(y2) < 0), "the plain stencil overshoots at the crease (the defect this guards)"


def test_layout_balances_opposite_sides():
    L = Layout("toy", lambda u, v: np.stack([u, v, np.zeros_like(u)], -1))
    for n, uv in {"a": (0, 0), "b": (1, 0), "c": (1, 0.3), "d": (0, 0.3), "m": (0.5, 0)}.items():
        L.point(n, *uv)
    L.patch("p", ["a", "m", "b"], ["b", "c"], ["d", "c"], ["a", "d"], "x", 0.05)
    cnt = L.solve_counts()
    k = L._key
    assert cnt[k("a", "m")] + cnt[k("m", "b")] == cnt[k("d", "c")]
    assert cnt[k("a", "d")] == cnt[k("b", "c")]
    pm = L.mesh()[0]
    assert len(pm.faces) == (cnt[k("d", "c")]) * cnt[k("a", "d")]


def test_gordon_region_interpolates_its_boundaries():
    w = np.linspace(0, 1, 50)
    C = _curve_fn(np.stack([np.zeros(50), np.zeros(50), w], 1))
    # Side curve with a corner at w = 0.5 (like the arch/seam junction).
    E = _curve_fn(np.stack([np.where(w < 0.5, w, 0.5), np.ones(50), np.where(w < 0.5, 0.0, w - 0.5)], 1))
    def wc(k):
        c0, e0 = C(np.array([k]))[0], E(np.array([k]))[0]
        return np.linspace(c0, e0, 30)
    G = GordonRegion(C, E, [wc(0.0), wc(1 / 3), wc(2 / 3), wc(1.0)], [0, 1 / 3, 2 / 3, 1])
    ww = np.linspace(0, 1, 21)
    assert np.allclose(G(np.zeros(21), ww), C(ww), atol=2e-3)
    assert np.allclose(G(np.ones(21), ww), E(ww), atol=2e-3)
    # The boundary corner must not propagate into the interior (s = 0.5): no kink there.
    pts = G(np.full(201, 0.5), np.linspace(0.3, 0.7, 201))
    d = np.diff(pts, axis=0)
    d /= np.linalg.norm(d, axis=1)[:, None]
    turn = np.degrees(np.arccos(np.clip((d[1:] * d[:-1]).sum(1), -1, 1)))
    assert turn.max() < 5.0


def test_exterior_components_and_quality(built):
    comps, info = built
    names = {c.name for c in comps}
    for part in ("hood", "roof", "decklid", "front_bumper", "rear_bumper", "door_L", "door_R", "fender_front_L", "quarter_R",
                 "sill_L", "glass_windshield", "tyre_FL", "rim_RR", "caliper_FR", "brake_disc_RL", "headlamp_L_lens",
                 "taillamp_R_lens", "grille_slats", "intake_L_fins", "mirror_L", "front_splitter", "rear_diffuser",
                 "diffuser_strakes", "exhaust_tips", "side_skirt_L", "liner_front_L", "underbody_centre"):
        assert part in names, part
    for c in comps:
        q = V.polygon_quality(c.verts, c.faces)
        assert q["needles"] == 0 and q["degenerate"] == 0, (c.name, q)
    assert V.mirror_symmetry(comps)["max_deviation_m"] < 1e-9


def test_package_matches_spec(built, spec):
    comps, _ = built
    pkg = V.measure_package(comps, spec)
    for key, tol_mm in (("length", 6), ("height", 3), ("wheelbase", 1), ("track_front", 1), ("track_rear", 1),
                        ("front_overhang", 6), ("rear_overhang", 6), ("tyre_diameter_front", 2), ("tyre_diameter_rear", 2)):
        assert abs(pkg[key]["delta_mm"]) <= tol_mm, (key, pkg[key])


def test_main_region_has_no_continuity_defects(built):
    _, info = built
    for region, label, pm in info["design_panels"]:
        if region != "main" or label.startswith("glass"):
            continue
        r = V.panel_continuity(region, label, pm)
        assert r["defect_candidates"] == 0, (label, r["defect_examples"][:3])


def test_end_region_defects_do_not_regress(built):
    # Ceiling recorded at the Phase 2B.2 checkpoint (open backlog item P2B-CONT-01).
    _, info = built
    ceil = {"front_bumper": 30, "rear_bumper": 55}
    for region, label, pm in info["design_panels"]:
        if label in ceil:
            r = V.panel_continuity(region, label, pm)
            assert r["defect_candidates"] <= ceil[label], (label, r["defect_candidates"])
            assert r["dihedral_deg"]["p99"] < 8.0


def test_design_sheet_scale_round_trip(spec, tmp_path):
    from foundry.automotive.phase2b import scale_round_trip
    sheet = views.write_sheet(spec, tmp_path / "dv", field=spec.main_field(dx=0.02, n_per_seg=16))
    rt = scale_round_trip(sheet, tmp_path / "rt")
    for kind in ("png", "svg"):
        assert rt[kind]["mode"] == "complete_orthographic", (kind, rt[kind])
        assert rt[kind]["all_pass"], (kind, rt[kind]["checks"])


def test_clean_component_removes_export_hazards():
    from foundry.automotive.assemble import Component, clean_component
    # Quad with two coincident (distinct-index) vertices: any triangulation has a zero triangle.
    v = np.array([[0, 0, 0], [1, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [2, 0, 0], [2, 1, 0]], float)
    sliver = np.array([[0, 0, 0], [1, 0, 0], [1, 0.0004, 0], [0, 0.0004, 0]], float)
    q = V.polygon_quality(sliver, [(0, 1, 2, 3)])
    assert q["needles"] == 1
    c = clean_component(Component("t", "x", "paint", v, [(0, 1, 2, 3), (1, 5, 6, 4)]))
    assert len(c.verts) == 6
    assert all(len(set(f)) == len(f) >= 3 for f in c.faces)
    assert V.polygon_quality(c.verts, c.faces)["degenerate"] == 0
