"""Trace exported sliver triangles back to their source (run inside Blender).

    blender --background --factory-startup --python foundry/geometry/sliver_diagnostics.py -- \
        --blend build/fp01_phase2a.blend --glb build/fp01_phase2a.glb --profile calibration/reference_profile.json --out report.json

Compares three stages of the body shell: (1) the evaluated polygon mesh saved in the .blend,
(2) the same mesh triangulated in memory with the export triangulation, (3) the mesh re-imported
from the GLB. Every needle triangle (area < 1e-3 x longest edge squared, the validator's rule) is
mapped to its nearest source polygon and classified by origin: wheel-well boolean seam, end cap,
or lofted skin.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402


def needles(bm) -> list:
    out = []
    for f in bm.faces:
        area = f.calc_area()
        longest = max(e.calc_length() for e in f.edges)
        if area < 1e-12 or area / max(longest ** 2, 1e-30) < 1e-3:
            out.append(f)
    return out


def classify(p, arches, x_min, x_max) -> str:
    for a in arches:
        d = math.hypot(p.x - a["x"], p.z - a["z"])
        if abs(d - a["radius"]) < 0.03 or (abs(p.x - a["x"]) < a["radius"] + 0.03 and p.z < a["z"]):
            return "wheel_well_boolean_seam"
    if p.x < x_min + 0.12 or p.x > x_max - 0.12:
        return "end_cap"
    return "lofted_skin"


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", required=True)
    ap.add_argument("--glb", required=True)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--object", default="FP01_Body_Shell")
    a = ap.parse_args(argv)
    prof = json.loads(Path(a.profile).read_text(encoding="utf-8"))
    arches = prof["arches"]
    x_min, x_max = prof["x"][0], prof["x"][-1]

    bpy.ops.wm.open_mainfile(filepath=a.blend)
    src_obj = bpy.data.objects[a.object]
    src = bmesh.new()
    src.from_mesh(src_obj.data)
    src.transform(src_obj.matrix_world)
    src.faces.ensure_lookup_table()
    src_tree = BVHTree.FromBMesh(src)
    src_materials = [m.name if m else "" for m in src_obj.data.materials]

    def describe(stage_bm, stage: str) -> dict:
        rows = []
        for f in needles(stage_bm):
            c = f.calc_center_median()
            loc, normal, idx, dist = src_tree.find_nearest(c)
            sf = src.faces[idx]
            mat = src_materials[sf.material_index] if src_materials else ""
            el = sorted(e.calc_length() for e in f.edges)
            rows.append({
                "centre_m": [round(v, 4) for v in c],
                "edges_mm": [round(e * 1000, 3) for e in el],
                "height_mm": round(2 * f.calc_area() / max(el[-1], 1e-12) * 1000, 4),
                "origin": classify(c, arches, x_min, x_max),
                "source_polygon_sides": len(sf.verts),
                "source_material": mat,
            })
        by = {}
        for r in rows:
            by[r["origin"]] = by.get(r["origin"], 0) + 1
        sides = {}
        for r in rows:
            sides[r["source_polygon_sides"]] = sides.get(r["source_polygon_sides"], 0) + 1
        return {"stage": stage, "needles": len(rows), "by_origin": by, "by_source_polygon_sides": sides, "examples": rows[:12]}

    stages = [describe(src, "1_evaluated_polygons")]

    tri = src.copy()
    bmesh.ops.triangulate(tri, faces=tri.faces, quad_method="BEAUTY", ngon_method="BEAUTY")
    bmesh.ops.dissolve_degenerate(tri, dist=5e-5, edges=tri.edges)
    bmesh.ops.triangulate(tri, faces=[f for f in tri.faces if len(f.verts) > 3], quad_method="BEAUTY", ngon_method="BEAUTY")
    stages.append(describe(tri, "2_export_triangulation"))

    # How many needles can any triangulation avoid? A polygon whose own shape is a sliver cannot
    # be triangulated without one; count source polygons that are slivers in their own right.
    thin_polys = 0
    for f in src.faces:
        if len(f.verts) > 3:
            el = [e.calc_length() for e in f.edges]
            if f.calc_area() / max(max(el) ** 2, 1e-30) < 2e-3:
                thin_polys += 1

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=a.glb)
    imp = bpy.data.objects.get(a.object)
    gl = bmesh.new()
    gl.from_mesh(imp.data)
    gl.transform(imp.matrix_world)
    bmesh.ops.remove_doubles(gl, verts=gl.verts, dist=1e-6)
    stages.append(describe(gl, "3_reimported_glb"))

    report = {"object": a.object, "stages": stages, "source_polygons_that_are_slivers_themselves": thin_polys}
    Path(a.out).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print("[SLIVER_DIAGNOSTICS]", json.dumps({s["stage"]: {"needles": s["needles"], "by_origin": s["by_origin"]} for s in stages}
                                           | {"thin_source_polygons": thin_polys}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
