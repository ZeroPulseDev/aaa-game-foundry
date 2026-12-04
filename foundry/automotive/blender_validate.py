"""Re-import the exported GLB and FBX in a clean Blender session and check them (run in Blender).

    blender --background --factory-startup --python foundry/automotive/blender_validate.py -- \
        --glb exterior.glb --fbx exterior.fbx --bundle exterior.npz --out export_validation.json

Per format: object count, polygon/triangle totals, needle triangles (area < 1e-3 x longest
edge^2, the Phase 2A.1 rule), zero-area faces, missing components versus the source bundle, the
wheel pivot hierarchy, and the overall bounding box. Each format is validated separately.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np


def needles_and_zero(ob) -> tuple[int, int, int]:
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY", ngon_method="BEAUTY")
    nd = zero = 0
    for f in bm.faces:
        a = f.calc_area()
        longest = max(e.calc_length() for e in f.edges)
        if a < 1e-12:
            zero += 1
        elif a / max(longest ** 2, 1e-30) < 1e-3:
            nd += 1
    n = len(bm.faces)
    bm.free()
    return n, nd, zero


def check(fmt: str, path: str, expected: list[str]) -> dict:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if fmt == "glb":
        bpy.ops.import_scene.gltf(filepath=path)
    else:
        bpy.ops.import_scene.fbx(filepath=path)
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    tris = nd = zero = polys = 0
    worst = []
    lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for o in meshes:
        n, a, z = needles_and_zero(o)
        tris += n
        nd += a
        zero += z
        polys += len(o.data.polygons)
        if a or z:
            worst.append({"object": o.name, "needles": a, "zero_area": z})
        for v in o.bound_box:
            w = np.array(o.matrix_world @ __import__("mathutils").Vector(v))
            lo, hi = np.minimum(lo, w), np.maximum(hi, w)
    names = {o.name.split(".")[0] for o in meshes}
    missing = sorted(set(expected) - names)
    pivots = {}
    for o in bpy.data.objects:
        if o.name.startswith(("wheel_", "steer_", "susp_")):
            pivots[o.name] = {"parent": o.parent.name if o.parent else None,
                              "world_location": [round(float(c), 4) for c in o.matrix_world.translation]}
    return {"format": fmt, "file_bytes": Path(path).stat().st_size, "mesh_objects": len(meshes), "polygons": polys,
            "triangles": tris, "needle_triangles": nd, "zero_area_triangles": zero, "objects_with_defects": worst[:20],
            "missing_components": missing, "pivot_hierarchy": pivots,
            "bbox_min_m": [round(float(c), 4) for c in lo], "bbox_max_m": [round(float(c), 4) for c in hi]}


def main(argv) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", required=True)
    ap.add_argument("--fbx", required=True)
    ap.add_argument("--bundle", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    z = np.load(a.bundle)
    idx = json.loads(bytes(z["index"]).decode())
    expected = [c["name"] for c in idx["components"]]
    rep = {"expected_components": len(expected), "glb": check("glb", a.glb, expected), "fbx": check("fbx", a.fbx, expected)}
    for k in ("glb", "fbx"):
        r = rep[k]
        r["pass"] = r["needle_triangles"] == 0 and r["zero_area_triangles"] == 0 and not r["missing_components"]
    Path(a.out).write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    print("[EXPORT_VALIDATION]", json.dumps({k: {"pass": rep[k]["pass"], "needles": rep[k]["needle_triangles"],
                                                "missing": len(rep[k]["missing_components"])} for k in ("glb", "fbx")}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
