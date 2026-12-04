"""Phase 2A.1 regression tests: the export sliver defect, the arch-integrated body topology,
surface diagnostics and retopology.

Blender-dependent tests are skipped (never passed) when Blender is not installed.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from foundry.geometry.body import BodySettings, build_body
from foundry.geometry.calibration import calibrate_reference_set
from foundry.geometry.silhouette import Grid, iou, project_mask
from foundry.geometry.validate import validate_mesh

REPO = Path(__file__).resolve().parents[1]
SHEETS = REPO / "references" / "phase2a" / "coupe_fp01" / "sheets"


def _blender():
    from foundry.core.hardware_probe import probe_environment
    return probe_environment()["engines"]["blender"]["executable"]


BLENDER = _blender()
needs_blender = pytest.mark.skipif(BLENDER is None, reason="Blender not installed: test not run (a skip, not a pass)")


@pytest.fixture(scope="module")
def profile(tmp_path_factory):
    d = tmp_path_factory.mktemp("cal")
    prof = calibrate_reference_set(SHEETS, d)
    prof["_dir"] = str(d)
    return prof


@pytest.fixture(scope="module")
def body(profile):
    return build_body(profile)


# ---------------------------------------------------------------- body topology (pure Python)

def test_body_cage_is_closed_all_quad_and_clean(body):
    r = validate_mesh(body, "subd_cage", self_intersections=0,
                      extra_checks=[])
    assert r["passed"], r["failed_checks"]
    t = r["topology"]
    assert t["triangles"] == 0 and t["ngons"] == 0, "cage must be all quads (no fan caps, no boolean polygons)"
    assert t["boundary_edges"] == 0 and t["nonmanifold_edges"] == 0 and t["loose_vertices"] == 0
    assert body.metadata["removed_unused_vertices"] > 0


def test_end_caps_have_no_high_valence_pole(body):
    """Phase 2A closed the nose with a 104-spoke triangle fan; the caps are now structured patches."""
    from collections import Counter
    val = Counter()
    for f in body.faces:
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            if a < b:
                val[a] += 1
                val[b] += 1
    assert max(val.values()) <= 6


def test_arch_lip_and_support_loops_lie_on_concentric_arcs(profile, body):
    s = BodySettings()
    for a in body.metadata["arches"]:
        assert a["support_loops"] >= 1
        r0 = a["lip_loop_radius_m"]
        assert abs(r0 - (a["radius"] + s.lip_radius_m)) < 1e-9
        # lip vertices: body-side vertices at distance r0 from the arch axis (side projection)
        v = body.vertices
        d = np.hypot(v[:, 0] - a["x"], v[:, 2] - a["z"])
        on_lip = np.abs(d - r0) < 1e-6
        assert on_lip.sum() >= 2 * (2 * (a["lip_loop_top"] - s.n_bottom) + (a["stations"][1] - a["stations"][0]) + 1)


def test_body_is_symmetric(body):
    v = np.round(body.vertices, 7)
    keys = {tuple(p) for p in v}
    missing = sum(1 for p in v if (p[0], -p[1] if p[1] != 0 else 0.0, p[2]) not in keys and (p[0], -p[1], p[2]) not in keys)
    assert missing == 0, f"{missing} vertices have no mirror partner"


def test_body_uv_has_no_overlap_and_fairness_within_limits(body):
    r = validate_mesh(body, "subd_cage", self_intersections=0)
    assert r["uv"]["overlap_fraction"] == 0.0
    f = body.metadata["fairness"]
    assert f["section_ripple_deg_p95"] <= 3.0 and f["longitudinal_ripple_deg_p95"] <= 2.0


def test_body_silhouette_preserved(profile, body):
    d = Path(profile["_dir"])
    tris = body.triangles()
    for view in ("top", "front"):
        g = Grid.from_dict(profile["reference_masks"][view]["grid"])
        ref = np.load(d / profile["reference_masks"][view]["mask_npy"])
        assert iou(project_mask(body.vertices, tris, view, g), ref) > 0.97, view


def test_cosine_station_variant_also_builds(profile):
    m = build_body(profile, BodySettings(station_mode="cosine", stations=96))
    r = validate_mesh(m, "subd_cage", self_intersections=0)
    assert r["passed"], r["failed_checks"]


# ---------------------------------------------------------------- export sliver regression (Blender)

def _stage(tmp: Path, prof_path: Path, wells: str) -> dict:
    cmd = [BLENDER, "--background", "--factory-startup", "--python", str(REPO / "foundry" / "geometry" / "blender_stage.py"), "--",
           "--profile", str(prof_path), "--out", str(tmp / "build"), "--evidence", str(tmp / "ev"), "--no-render", "--wells", wells]
    p = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True)
    assert "[PHASE2A_BLENDER_OK]" in p.stdout, (p.stdout + p.stderr)[-2000:]
    return json.loads((tmp / "ev" / "fp01_validation.json").read_text(encoding="utf-8"))


def _export_needles(tmp: Path, ext: str) -> dict:
    out = tmp / f"v_{ext}.json"
    cmd = [BLENDER, "--background", "--factory-startup", "--python", str(REPO / "foundry" / "geometry" / "blender_tools.py"), "--",
           "validate", "--input", str(tmp / "build" / f"fp01_phase2a.{ext}"), "--profile", "mechanical_part",
           "--profiles", json.dumps({"FP01_Body_Shell": "class_a_shell_cut"}), "--out", str(out)]
    subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True)
    return json.loads(out.read_text(encoding="utf-8"))["meshes"]["FP01_Body_Shell"]


@needs_blender
def test_legacy_boolean_wells_reproduce_export_slivers(profile, tmp_path):
    """Reproduces the Phase 2A defect: exact-boolean wells pass in Blender, but the exported shell
    contains needle triangles, all at the wheel-well seams."""
    prof_path = Path(profile["_dir"]) / "reference_profile.json"
    rep = _stage(tmp_path, prof_path, "boolean")
    assert rep["components"]["shell"]["passed"]
    glb = _export_needles(tmp_path, "glb")
    assert glb["topology"]["degenerate_faces"] > 0
    diag = tmp_path / "diag.json"
    subprocess.run([BLENDER, "--background", "--factory-startup", "--python", str(REPO / "foundry" / "geometry" / "sliver_diagnostics.py"), "--",
                    "--blend", str(tmp_path / "build" / "fp01_phase2a.blend"), "--glb", str(tmp_path / "build" / "fp01_phase2a.glb"),
                    "--profile", str(prof_path), "--out", str(diag)], cwd=str(REPO), capture_output=True, text=True)
    d = json.loads(diag.read_text(encoding="utf-8"))
    stages = {s["stage"]: s for s in d["stages"]}
    assert stages["1_evaluated_polygons"]["needles"] == 0
    assert stages["3_reimported_glb"]["needles"] > 0
    assert set(stages["3_reimported_glb"]["by_origin"]) == {"wheel_well_boolean_seam"}


@needs_blender
def test_topology_wells_export_without_slivers(profile, tmp_path):
    prof_path = Path(profile["_dir"]) / "reference_profile.json"
    rep = _stage(tmp_path, prof_path, "topology")
    assert rep["all_passed"], {k: v.get("failed_checks") for k, v in rep["components"].items()}
    for ext in ("glb", "fbx"):
        shell = _export_needles(tmp_path, ext)
        assert shell["passed"] and shell["topology"]["degenerate_faces"] == 0, (ext, shell["failed_checks"])
        assert shell["topology"]["invalid_normals"] == 0


# ---------------------------------------------------------------- retopology (Blender)

@needs_blender
def test_retopology_succeeds_on_valid_mesh_and_refuses_invalid_input(tmp_path):
    blend = tmp_path / "sphere.blend"
    expr = ("import bpy; bpy.ops.wm.read_factory_settings(use_empty=True); "
            "bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=0.5); "
            "bpy.context.active_object.name='Ball'; "
            f"bpy.ops.wm.save_as_mainfile(filepath=r'{blend}')")
    subprocess.run([BLENDER, "--background", "--factory-startup", "--python-exit-code", "1", "--python-expr", expr], capture_output=True, text=True, check=True)
    tool = REPO / "foundry" / "geometry" / "blender_tools.py"
    ok = subprocess.run([BLENDER, "--background", "--factory-startup", "--python", str(tool), "--", "retopo", "--input", str(blend),
                         "--object", "Ball", "--target-faces", "600", "--profile", "mechanical_part", "--lod-ratios", "0.5",
                         "--out", str(tmp_path / "ok")], capture_output=True, text=True)
    rep = json.loads((tmp_path / "ok" / "retopology_report.json").read_text(encoding="utf-8"))
    r = rep["retopology"]
    assert r["quadriflow_finished"] and r["quad_fraction"] > 0.95
    assert 300 < r["faces"] < 1200, "face count must follow the target, not the input"
    assert r["deviation_from_source"]["p95_mm"] < 10.0
    # On failure, report the measured values (not only the check names) so an intermittent failure
    # can be diagnosed from the log (P2A1_RETOPO_TEST_INTERMITTENT; see docs/phase2b22_remediation.md).
    assert r["validation"]["passed"], {"failed": r["validation"]["failed_checks"], "faces": r["faces"],
                                       "checks": [c for c in r["validation"].get("checks", []) if c.get("status") == "fail"]}
    # A non-manifold input (a cube with a fin face on one edge) must be refused, not returned unchanged.
    expr2 = ("import bpy, bmesh; bpy.ops.wm.read_factory_settings(use_empty=True); "
             "bpy.ops.mesh.primitive_cube_add(); o=bpy.context.active_object; o.name='Sheet'; "
             "bm=bmesh.new(); bm.from_mesh(o.data); bm.verts.ensure_lookup_table(); bm.edges.ensure_lookup_table(); "
             "e=bm.edges[0]; v=bm.verts.new((3,3,3)); bm.faces.new((e.verts[0], e.verts[1], v)); bm.to_mesh(o.data); "
             f"bpy.ops.wm.save_as_mainfile(filepath=r'{tmp_path / 'sheet.blend'}')")
    subprocess.run([BLENDER, "--background", "--factory-startup", "--python-exit-code", "1", "--python-expr", expr2], capture_output=True, text=True, check=True)
    bad = subprocess.run([BLENDER, "--background", "--factory-startup", "--python", str(tool), "--", "retopo", "--input", str(tmp_path / "sheet.blend"),
                          "--object", "Sheet", "--target-faces", "100", "--profile", "mechanical_part", "--out", str(tmp_path / "bad")],
                         capture_output=True, text=True)
    rep2 = json.loads((tmp_path / "bad" / "retopology_report.json").read_text(encoding="utf-8"))
    assert rep2["passed"] is False and rep2["retopology"]["quadriflow_finished"] is False
    assert bad.returncode == 1
