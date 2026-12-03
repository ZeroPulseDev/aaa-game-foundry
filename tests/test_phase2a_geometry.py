"""Phase 2A geometry foundation tests.

Pure-Python tests cover curves, calibration, lofting, fairness, silhouettes and every validator
(including deliberately broken meshes). The integration test runs the full Blender pipeline and
is skipped, not passed, when Blender is not installed.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile

import numpy as np
import pytest
from PIL import Image, ImageDraw

from foundry.geometry.calibration import CalibrationError, calibrate_reference_set, detect_arches
from foundry.geometry.curves import BezierPath, cubic_bezier, fit_circle, pchip, resample_polyline
from foundry.geometry.loft import fairness, loft_body, symmetry_error
from foundry.geometry.meshdata import MeshData
from foundry.geometry.reference_sheets import draw_sheets
from foundry.geometry.silhouette import Grid, iou, project_mask
from foundry.geometry.validate import validate_mesh

REPO = Path(__file__).resolve().parents[1]
SHEETS = REPO / "references" / "phase2a" / "coupe_fp01" / "sheets"
INTENT = REPO / "references" / "phase2a" / "coupe_fp01" / "design_intent.json"


# ---------------------------------------------------------------- fixtures

def cube(size: float = 1.0, uv: bool = False) -> MeshData:
    s = size / 2
    v = np.array([[-s, -s, -s], [s, -s, -s], [s, s, -s], [-s, s, -s], [-s, -s, s], [s, -s, s], [s, s, s], [-s, s, s]])
    f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    uvs = None
    if uv:  # six non-overlapping tiles
        uvs = []
        for i in range(6):
            u0, v0 = (i % 3) / 3 + 0.01, (i // 3) / 2 + 0.01
            uvs.append([(u0, v0), (u0 + 0.3, v0), (u0 + 0.3, v0 + 0.45), (u0, v0 + 0.45)])
    return MeshData("cube", v, f, uvs, "mechanical_part")


def checks(report):
    return {c["id"]: c for c in report["checks"]}


@pytest.fixture(scope="module")
def profile(tmp_path_factory):
    return calibrate_reference_set(SHEETS, tmp_path_factory.mktemp("cal"))


# ---------------------------------------------------------------- curves

def test_bezier_endpoints_and_g1_continuity():
    p = cubic_bezier([0, 0], [1, 2], [3, 2], [4, 0], [0.0, 1.0])
    assert np.allclose(p, [[0, 0], [4, 0]])
    path = BezierPath([[0, 0], [2, 1], [4, 0]], [([0.5, 0.5], [1.5, 1.0]), ([2.5, 1.0], [3.5, 0.5])])
    assert path.is_g1_continuous()
    kinked = BezierPath([[0, 0], [2, 1], [4, 0]], [([0.5, 0.5], [1.5, 0.2]), ([2.5, 1.0], [3.5, 0.5])])
    assert not kinked.is_g1_continuous()


def test_pchip_does_not_overshoot_and_resample_is_even():
    xk, yk = [0, 1, 2, 3], [0, 1, 1, 0]
    y = pchip(xk, yk, np.linspace(0, 3, 301))
    assert y.max() <= 1.0 + 1e-12 and y.min() >= -1e-12
    pts = resample_polyline(np.array([[0, 0], [1, 0], [1, 1]]), 21)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    assert np.allclose(seg, seg.mean(), atol=1e-9)


def test_circle_fit_recovers_known_circle():
    t = np.linspace(0.3, 2.8, 40)
    pts = np.column_stack([1.2 + 0.4 * np.cos(t), 0.3 + 0.4 * np.sin(t)])
    c, r, rms = fit_circle(pts)
    assert np.allclose(c, [1.2, 0.3], atol=1e-9) and abs(r - 0.4) < 1e-9 and rms < 1e-9


# ---------------------------------------------------------------- calibration

def test_reference_sheets_are_reproducible():
    intent = json.loads(INTENT.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        draw_sheets(intent, Path(tmp))
        for v in ("side", "top", "front"):
            a = np.asarray(Image.open(Path(tmp) / f"{v}.png"))
            b = np.asarray(Image.open(SHEETS / f"{v}.png"))
            assert np.array_equal(a, b), f"{v} sheet differs from the committed reference"


def test_calibration_recovers_dimensions_arches_and_profiles(profile):
    intent = json.loads(INTENT.read_text(encoding="utf-8"))
    assert profile["views_consistent"]
    d = profile["dimensions"]
    assert abs(d["length_m"] - 4.48) < 1e-9 and abs(d["width_m"] - 1.98) < 1e-9 and abs(d["height_m"] - 1.27) < 0.01
    found = sorted(profile["arches"], key=lambda a: a["x"])
    want = sorted(intent["wheel_arches"], key=lambda a: a["x"])
    assert len(found) == 2
    for f, w in zip(found, want):
        assert abs(f["x"] - w["x"]) < 0.005 and abs(f["z"] - w["z"]) < 0.01 and abs(f["radius"] - w["radius"]) < 0.005
    # Profile recovery: median error under 3 mm away from the extreme tips.
    from foundry.geometry.reference_sheets import _profile
    xs = np.asarray(profile["x"])
    inner = np.abs(xs) < 2.15
    for key, spec in (("z_top", "side_top"), ("half_width", "top_half_width")):
        err = np.abs(np.asarray(profile[key]) - _profile(intent[spec], xs))[inner]
        assert np.median(err) < 0.003, key
        assert np.percentile(err, 95) < 0.008, key


def test_calibration_rejects_sheet_without_ground_line():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for v in ("side", "top", "front"):
            shutil.copy(SHEETS / f"{v}.json", tmp / f"{v}.json")
            shutil.copy(SHEETS / f"{v}.png", tmp / f"{v}.png")
        img = Image.open(tmp / "side.png").convert("RGB")
        ImageDraw.Draw(img).rectangle([0, img.height - 70, img.width, img.height], fill=(255, 255, 255))
        img.save(tmp / "side.png")
        with pytest.raises(CalibrationError):
            calibrate_reference_set(tmp, tmp / "out")


def test_arch_detection_on_synthetic_profile():
    xs = np.linspace(-2, 2, 400)
    zb = np.full_like(xs, 0.15)
    for xc in (-1.2, 1.3):
        dx = xs - xc
        inside = np.abs(dx) < 0.35
        zb = np.where(inside, np.maximum(zb, 0.32 + np.sqrt(np.maximum(0.35 ** 2 - dx ** 2, 0))), zb)
    arches, bridged = detect_arches(xs, zb)
    assert [round(a["x"], 2) for a in arches] == [-1.2, 1.3]
    assert all(abs(a["radius"] - 0.35) < 0.01 for a in arches)
    assert bridged.max() < 0.16


# ---------------------------------------------------------------- loft

def test_loft_cage_topology(profile):
    m = loft_body(profile)
    r = validate_mesh(m, "subd_cage", self_intersections=0)
    assert r["passed"], r["failed_checks"]
    t = r["topology"]
    assert t["boundary_edges"] == 0 and t["nonmanifold_edges"] == 0 and t["islands"] == 1
    assert t["ngons"] == 0 and t["triangles"] == 2 * m.metadata["ring_vertices"]  # only the two end caps
    assert symmetry_error(m) < 1e-9


def test_missing_self_intersection_data_never_passes(profile):
    r = validate_mesh(loft_body(profile), "subd_cage")
    c = checks(r)["self_intersections"]
    assert c["status"] == "unverified" and not r["passed"]


def test_silhouettes_match_reference(profile, tmp_path):
    m = loft_body(profile)
    tris = m.triangles()
    cal = Path(profile["reference_masks"]["top"]["mask_npy"])
    # recompute masks from the committed sheets into this test's own calibration folder
    prof = calibrate_reference_set(SHEETS, tmp_path)
    for view in ("top", "front"):
        g = Grid.from_dict(prof["reference_masks"][view]["grid"])
        ref = np.load(tmp_path / prof["reference_masks"][view]["mask_npy"])
        assert iou(project_mask(m.vertices, tris, view, g), ref) > 0.97, view


def test_fairness_detects_profile_noise(profile):
    clean = fairness(loft_body(profile))
    rng = np.random.default_rng(0)
    noisy = dict(profile)
    noisy["z_top"] = (np.asarray(profile["z_top"]) + rng.normal(0, 0.002, len(profile["x"]))).tolist()
    noisy["front_profile"] = {"z": profile["front_profile"]["z"],
                              "half_width": (np.asarray(profile["front_profile"]["half_width"]) + rng.normal(0, 0.002, len(profile["front_profile"]["z"]))).tolist()}
    rough = fairness(loft_body(noisy))
    assert clean["section_ripple_deg_p95"] <= 3.0 and clean["longitudinal_ripple_deg_p95"] <= 2.0
    assert rough["section_ripple_deg_p95"] > 3.0 and rough["longitudinal_ripple_deg_p95"] > 2.0


# ---------------------------------------------------------------- validators on broken meshes

def test_clean_cube_passes_mechanical_profile():
    r = validate_mesh(cube(), "mechanical_part", self_intersections=0)
    assert r["passed"], r["failed_checks"]


def test_validators_detect_each_defect():
    m = cube(); m.faces[0] = m.faces[0][::-1]
    assert checks(validate_mesh(m, "mechanical_part", self_intersections=0))["consistent_winding"]["status"] == "fail"

    m = cube(); m.faces = [f[::-1] for f in m.faces]
    assert checks(validate_mesh(m, "mechanical_part", self_intersections=0))["outward_normals"]["status"] == "fail"

    m = cube(); m.faces = m.faces[1:]
    assert checks(validate_mesh(m, "mechanical_part", self_intersections=0))["closed_surface"]["status"] == "fail"

    m = cube(); m.faces.append([4, 5, 6, 7])
    assert checks(validate_mesh(m, "mechanical_part", self_intersections=0))["nonmanifold_edges"]["status"] == "fail"

    m = cube(); m.vertices = np.vstack([m.vertices, [[0.5, 0.5, 0.5000001]]]); m.faces.append([6, 8, 5])
    assert checks(validate_mesh(m, "mechanical_part", self_intersections=0))["degenerate_faces"]["status"] == "fail"

    a, b = cube(), cube()
    two = MeshData("two", np.vstack([a.vertices, b.vertices + [3, 0, 0]]), a.faces + [[i + 8 for i in f] for f in b.faces], None, "mechanical_part")
    assert checks(validate_mesh(two, "mechanical_part", self_intersections=0))["disconnected_geometry"]["status"] == "fail"

    m = cube(); m.vertices = np.vstack([m.vertices, [[9, 9, 9]]])
    assert checks(validate_mesh(m, "mechanical_part", self_intersections=0))["disconnected_geometry"]["status"] == "fail"

    m = cube(); m.vertices[0] = [np.nan, 0, 0]
    assert checks(validate_mesh(m, "mechanical_part", self_intersections=0))["invalid_normals"]["status"] == "fail"

    assert checks(validate_mesh(cube(), "mechanical_part", self_intersections=3))["self_intersections"]["status"] == "fail"


def test_uv_validators():
    good = cube(uv=True)
    good.component_type = "open_panel"
    r = validate_mesh(good, "open_panel", self_intersections=0)
    assert checks(r)["uv_overlap"]["status"] == "pass"

    overlap = cube(uv=True)
    overlap.uvs = [[(0.1, 0.1), (0.6, 0.1), (0.6, 0.6), (0.1, 0.6)] for _ in range(6)]
    assert checks(validate_mesh(overlap, "open_panel", self_intersections=0))["uv_overlap"]["status"] == "fail"

    out = cube(uv=True)
    out.uvs[0] = [(1.2, 0.1), (1.5, 0.1), (1.5, 0.4), (1.2, 0.4)]
    assert checks(validate_mesh(out, "open_panel", self_intersections=0))["uv_out_of_range"]["status"] == "fail"

    flat = cube(uv=True)
    flat.uvs[0] = [(0.5, 0.5)] * 4
    assert checks(validate_mesh(flat, "open_panel", self_intersections=0))["uv_degenerate"]["status"] == "fail"

    none = cube()
    assert checks(validate_mesh(none, "subd_cage", self_intersections=0))["uv_present"]["status"] == "fail"


def test_silhouette_check_requires_data_and_threshold():
    r = validate_mesh(cube(), "mechanical_part", self_intersections=0, silhouette_min_iou=0.95)
    assert checks(r)["reference_silhouette"]["status"] == "unverified" and not r["passed"]
    r = validate_mesh(cube(), "mechanical_part", self_intersections=0, silhouette={"side": 0.9}, silhouette_min_iou=0.95)
    assert checks(r)["reference_silhouette_side"]["status"] == "fail"


def test_unknown_profile_is_an_error():
    with pytest.raises(ValueError):
        validate_mesh(cube(), "not_a_profile")


def test_iou_basics():
    a = np.zeros((10, 10), bool); a[2:8, 2:8] = True
    b = np.zeros((10, 10), bool); b[3:9, 2:8] = True
    assert iou(a, a) == 1.0 and 0.5 < iou(a, b) < 1.0


# ---------------------------------------------------------------- Blender integration

def _blender() -> str | None:
    from foundry.core.hardware_probe import probe_environment
    return probe_environment()["engines"]["blender"]["executable"]


@pytest.mark.skipif(_blender() is None, reason="Blender not installed: integration test not run (this is a skip, not a pass)")
def test_blender_pipeline_builds_and_validates(tmp_path):
    from foundry.geometry.pipeline import run
    summary = run(SHEETS, tmp_path / "work", tmp_path / "evidence", render=False)
    assert summary["all_validators_passed"]
    assert all(v >= 0.95 for v in summary["silhouette_iou"].values())
    report = json.loads((tmp_path / "evidence" / "fp01_validation.json").read_text(encoding="utf-8"))
    assert report["glb_roundtrip"]["passed"]
    assert report["components"]["assembly"]["passed"]
    for name in ("cage", "skin", "shell", "disc", "hat"):
        si = checks(report["components"][name])["self_intersections"]
        assert si["status"] == "pass" and si["measured"] == 0, name
    # Exported files are re-validated and reported; any defect must be visible, never dropped.
    exp = summary["export_revalidation"]
    assert set(exp) == {"glb", "fbx"}
    for ext in exp.values():
        assert ext["per_mesh"]["FP01_Disc_FL"]["passed"] and ext["per_mesh"]["FP01_Hat_FL"]["passed"]
        shell = ext["per_mesh"]["FP01_Body_Shell"]
        assert shell["passed"] or shell["failed_checks"], "a failing export must list its failed checks"
    assert summary["phase2a_gate_passed"] == (summary["all_validators_passed"] and all(e["passed"] for e in exp.values()))
    names = {r["name"] for r in json.loads((tmp_path / "evidence" / "fp01_hierarchy.json").read_text(encoding="utf-8"))}
    assert {"FP01", "FP01_Body_Shell", "FP01_Brake_FL", "FP01_Disc_FL", "FP01_Hat_FL"} <= names


@pytest.mark.skipif(_blender() is None, reason="Blender not installed: integration test not run (this is a skip, not a pass)")
def test_brake_tool_builds_validates_and_rejects(tmp_path):
    import subprocess, sys
    script = REPO / "skills" / "hard-surface-modeling-master" / "scripts" / "build_brake_assembly.py"
    ok = subprocess.run([sys.executable, str(script), "--out", str(tmp_path / "ok")], capture_output=True, text=True)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    rep = json.loads((tmp_path / "ok" / "brake_report.json").read_text(encoding="utf-8"))
    assert rep["passed"] and rep["disc_hat_overlapping_face_pairs"] == 0
    assert rep["operations"]["disc_boolean"]["faces_after"] > rep["operations"]["disc_boolean"]["faces_before"]
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"hat_radius_m": 0.12}), encoding="utf-8")
    rej = subprocess.run([sys.executable, str(script), "--params", str(bad), "--out", str(tmp_path / "bad")], capture_output=True, text=True)
    assert rej.returncode == 2 and "BRAKE_REJECTED" in rej.stdout


@pytest.mark.skipif(_blender() is None, reason="Blender not installed: integration test not run (this is a skip, not a pass)")
def test_validate_tool_on_exported_files(tmp_path):
    import subprocess, sys
    brake = REPO / "skills" / "hard-surface-modeling-master" / "scripts" / "build_brake_assembly.py"
    subprocess.run([sys.executable, str(brake), "--out", str(tmp_path)], check=True, capture_output=True)
    tool = REPO / "skills" / "retopology-and-uv-engineer" / "scripts" / "validate_asset.py"
    res = subprocess.run([sys.executable, str(tool), "--input", str(tmp_path / "brake_assembly.glb"), "--profile", "mechanical_part",
                          "--out", str(tmp_path / "v.json")], capture_output=True, text=True)
    rep = json.loads((tmp_path / "v.json").read_text(encoding="utf-8"))
    assert res.returncode == 0 and rep["passed"], rep
    assert set(rep["meshes"]) == {"Disc", "Hat"}
    from foundry.core.schema_validator import assert_valid_schema
    for m in rep["meshes"].values():
        assert_valid_schema(m, REPO / "foundry" / "schemas" / "geometry_validation.schema.json")
    bad = subprocess.run([sys.executable, str(tool), "--input", str(tmp_path / "brake_report.json"), "--profile", "mechanical_part",
                          "--out", str(tmp_path / "x.json")], capture_output=True, text=True)
    assert bad.returncode == 2


def test_published_evidence_contains_no_personal_paths():
    """Evidence is published: no image text chunk or JSON may contain an absolute user path."""
    import re
    pattern = re.compile(r"[A-Za-z]:[\/]+Users[\/]|/home/|/Users/", re.I)
    for root in ("benchmarks", "references", "docs"):
        for f in (REPO / root).rglob("*"):
            if f.suffix.lower() == ".png":
                info = Image.open(f).info
                assert not any(isinstance(v, str) and pattern.search(v) for v in info.values()), f
            elif f.suffix.lower() in (".json", ".md"):
                assert not pattern.search(f.read_text(encoding="utf-8", errors="ignore")), f
