"""Standalone Blender entry points for the Phase 2A skills.

    blender --background --factory-startup --python foundry/geometry/blender_tools.py -- brake --params p.json --out DIR
    blender --background --factory-startup --python foundry/geometry/blender_tools.py -- validate --input a.glb --profile mechanical_part --out r.json

`brake`    builds a parametric cross-drilled disc and hat (exact booleans, controlled bevels),
           validates both parts and their clearance, and exports .blend/GLB plus a report.
`validate` imports a GLB, FBX or OBJ file and runs the Foundry validators on every mesh,
           including BVH self-intersection, with the chosen component profile.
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

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

from foundry.geometry import blender_ops as B  # noqa: E402
from foundry.geometry.validate import PROFILES, validate_mesh  # noqa: E402

BRAKE_DEFAULTS = {
    "disc_radius_m": 0.170, "disc_thickness_m": 0.028, "disc_bore_m": 0.100,
    "hole_radius_m": 0.0045, "hole_rows_m": [0.118, 0.133, 0.148], "holes_per_row": 18,
    "hat_radius_m": 0.0995, "hat_depth_m": 0.040, "centre_bore_m": 0.033,
    "lug_count": 5, "lug_pcd_radius_m": 0.05715, "lug_radius_m": 0.007,
    "edge_bevel_m": 0.0008, "segments": 128,
}


def _validate_params(p: dict) -> list[str]:
    errs = []
    if not 0 < p["disc_bore_m"] < p["disc_radius_m"]:
        errs.append("disc_bore_m must be between 0 and disc_radius_m")
    for r in p["hole_rows_m"]:
        if not p["disc_bore_m"] + p["hole_radius_m"] < r < p["disc_radius_m"] - p["hole_radius_m"]:
            errs.append(f"hole row radius {r} must sit inside the friction ring")
    if p["hat_radius_m"] >= p["disc_bore_m"]:
        errs.append("hat_radius_m must be smaller than disc_bore_m (parts must not intersect)")
    if not p["centre_bore_m"] + p["lug_radius_m"] < p["lug_pcd_radius_m"] < p["hat_radius_m"] - p["lug_radius_m"]:
        errs.append("lug circle must sit between the centre bore and the hat edge")
    if p["holes_per_row"] < 1 or p["lug_count"] < 3 or p["segments"] < 16:
        errs.append("holes_per_row >= 1, lug_count >= 3 and segments >= 16 are required")
    if p["edge_bevel_m"] <= 0 or p["edge_bevel_m"] >= p["hole_radius_m"]:
        errs.append("edge_bevel_m must be positive and smaller than hole_radius_m")
    return errs


def build_brake(params: dict, hub: Vector = Vector((0, 0, 0))):
    p = {**BRAKE_DEFAULTS, **params}
    errs = _validate_params(p)
    if errs:
        raise ValueError("; ".join(errs))
    rot = Matrix.Rotation(math.radians(90), 4, "X")
    seg = int(p["segments"])
    disc_y = hub.y
    mats = {"disc": B.make_material("DiscIron", (0.42, 0.42, 0.44, 1), 1.0, 0.4),
            "hat": B.make_material("HatAlloy", (0.62, 0.60, 0.56, 1), 1.0, 0.3)}
    disc = B.cylinder("Disc", p["disc_radius_m"], p["disc_thickness_m"], seg, Matrix.Translation((hub.x, disc_y, hub.z)) @ rot, mats["disc"])
    cuts = [B.cylinder("cut_bore", p["disc_bore_m"], p["disc_thickness_m"] * 3, seg, Matrix.Translation((hub.x, disc_y, hub.z)) @ rot)]
    n = int(p["holes_per_row"])
    for row, radius in enumerate(p["hole_rows_m"]):
        for k in range(n):
            a = 2 * math.pi * k / n + row * (2 * math.pi / n) / len(p["hole_rows_m"])
            c = Vector((hub.x + radius * math.cos(a), disc_y, hub.z + radius * math.sin(a)))
            cuts.append(B.cylinder(f"cut_h{row}_{k}", p["hole_radius_m"], p["disc_thickness_m"] * 3, 24, Matrix.Translation(c) @ rot))
    ops = {"disc_boolean": B.boolean_difference(disc, B.join_meshes(cuts, "cut_disc"))}
    ops["disc_bevelled_edges"] = B.bevel_feature_edges(disc, p["edge_bevel_m"], 2, 60.0)
    hat_y = disc_y + p["disc_thickness_m"] / 2 + 0.0005 + p["hat_depth_m"] / 2
    hat = B.cylinder("Hat", p["hat_radius_m"], p["hat_depth_m"], seg, Matrix.Translation((hub.x, hat_y, hub.z)) @ rot, mats["hat"])
    hcuts = [B.cylinder("cut_c", p["centre_bore_m"], p["hat_depth_m"] * 3, 64, Matrix.Translation((hub.x, hat_y, hub.z)) @ rot)]
    for k in range(int(p["lug_count"])):
        a = 2 * math.pi * k / p["lug_count"]
        c = Vector((hub.x + p["lug_pcd_radius_m"] * math.cos(a), hat_y, hub.z + p["lug_pcd_radius_m"] * math.sin(a)))
        hcuts.append(B.cylinder(f"cut_l{k}", p["lug_radius_m"], p["hat_depth_m"] * 3, 32, Matrix.Translation(c) @ rot))
    ops["hat_boolean"] = B.boolean_difference(hat, B.join_meshes(hcuts, "cut_hat"))
    ops["hat_bevelled_edges"] = B.bevel_feature_edges(hat, p["edge_bevel_m"] * 1.25, 2, 60.0)
    root = B.empty("BrakeAssembly", hub)
    for o in (disc, hat):
        B.set_origin(o, hub)
        B.set_parent_keep_transform(o, root)
    return root, disc, hat, ops, p


def _overlap(a, b) -> int:
    def tree(o):
        mw = o.matrix_world
        return BVHTree.FromPolygons([mw @ v.co for v in o.data.vertices], [tuple(p.vertices) for p in o.data.polygons], epsilon=0.0)
    return len(tree(a).overlap(tree(b)))


def cmd_brake(args) -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    params = json.loads(Path(args.params).read_text(encoding="utf-8")) if args.params else {}
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    try:
        root, disc, hat, ops, p = build_brake(params)
    except ValueError as exc:
        (out / "brake_report.json").write_text(json.dumps({"passed": False, "error": str(exc)}, indent=1) + "\n", encoding="utf-8")
        print("[BRAKE_REJECTED]", exc, flush=True)
        return 2
    report = {
        "params": p,
        "operations": ops,
        "disc": validate_mesh(B.object_to_meshdata(disc, "mechanical_part"), "mechanical_part", self_intersections=B.self_intersections(disc)),
        "hat": validate_mesh(B.object_to_meshdata(hat, "mechanical_part"), "mechanical_part", self_intersections=B.self_intersections(hat)),
        "disc_hat_overlapping_face_pairs": _overlap(disc, hat),
    }
    report["passed"] = report["disc"]["passed"] and report["hat"]["passed"] and report["disc_hat_overlapping_face_pairs"] == 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "brake_assembly.blend"))
    report["export_triangulation"] = {o.name: B.triangulate_for_export(o) for o in (disc, hat)}
    B.select_tree(root)
    bpy.ops.export_scene.gltf(filepath=str(out / "brake_assembly.glb"), export_format="GLB", use_selection=True, export_yup=True)
    report["hierarchy"] = B.hierarchy_record(root)
    (out / "brake_report.json").write_text(json.dumps(report, indent=1, default=float) + "\n", encoding="utf-8")
    print("[BRAKE_OK]" if report["passed"] else "[BRAKE_FAILED]", json.dumps({
        "passed": report["passed"], "disc_faces": report["disc"]["topology"]["faces"],
        "hat_faces": report["hat"]["topology"]["faces"], "failed": report["disc"]["failed_checks"] + report["hat"]["failed_checks"]}), flush=True)
    return 0 if report["passed"] else 1


def cmd_validate(args) -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    path = Path(args.input).resolve()
    ext = path.suffix.lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    else:
        print(f"[VALIDATE_ERROR] unsupported file type {ext}", flush=True)
        return 2
    overrides = json.loads(args.profiles) if args.profiles else {}
    results = {}
    welded = {}
    import bmesh
    for o in bpy.context.scene.objects:
        if o.type != "MESH":
            continue
        # Exchange formats split vertices at UV seams and hard edges. Weld exact duplicates so the
        # topology checks see the surface, not the vertex-buffer layout.
        bm = bmesh.new()
        bm.from_mesh(o.data)
        n0 = len(bm.verts)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        welded[o.name] = n0 - len(bm.verts)
        bm.to_mesh(o.data)
        bm.free()
        prof = overrides.get(o.name, args.profile)
        results[o.name] = validate_mesh(B.object_to_meshdata(o, prof), prof, self_intersections=B.self_intersections(o))
    report = {"input": path.name, "default_profile": args.profile, "welded_split_vertices": welded, "meshes": results,
              "passed": bool(results) and all(r["passed"] for r in results.values())}
    if not results:
        report["error"] = "no meshes found"
    Path(args.out).write_text(json.dumps(report, indent=1, default=float) + "\n", encoding="utf-8")
    print("[VALIDATE_DONE]", json.dumps({"passed": report["passed"], "failed": {k: v["failed_checks"] for k, v in results.items() if not v["passed"]}}), flush=True)
    return 0 if report["passed"] else 1


def cmd_retopo(args) -> int:
    """Retopologize one object from a .blend, build an LOD chain, validate and measure everything."""
    from foundry.geometry.retopology import lod_chain, retopologize
    from foundry.geometry.silhouette import Grid, iou, project_mask

    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(Path(args.input).resolve()))
    src = bpy.data.objects.get(args.object)
    if src is None or src.type != "MESH":
        print(f"[RETOPO_ERROR] no mesh object named {args.object!r}", flush=True)
        return 2
    keep = {src.name}
    for o in list(bpy.data.objects):
        if o.name not in keep:
            bpy.data.objects.remove(o, do_unlink=True)
    src.parent = None
    sil_ref = None
    if args.reference_profile:
        prof_path = Path(args.reference_profile).resolve()
        prof = json.loads(prof_path.read_text(encoding="utf-8"))
        import numpy as np
        sil_ref = {v: (np.load(prof_path.parent / d["mask_npy"]), Grid.from_dict(d["grid"])) for v, d in prof["reference_masks"].items()}

    def silhouettes(o):
        if not sil_ref:
            return None
        md = B.object_to_meshdata(o, args.profile)
        tris = md.triangles()
        return {v: round(iou(project_mask(md.vertices, tris, v, g), ref), 4) for v, (ref, g) in sil_ref.items() if v != "side"}

    report = {"input": Path(args.input).name, "object": args.object, "profile": args.profile,
              "source": {"faces": len(src.data.polygons), "validation": validate_mesh(B.object_to_meshdata(src, args.profile), args.profile, self_intersections=B.self_intersections(src))}}
    retopo, info = retopologize(src, args.target_faces, src.name + "_Retopo")
    if not info["quadriflow_finished"]:
        report.update({"retopology": info, "lods": [], "passed": False})
        (out / "retopology_report.json").write_text(json.dumps(report, indent=1, default=float) + "\n", encoding="utf-8")
        print("[RETOPO_FAILED]", info["error"], flush=True)
        return 1
    info["validation"] = validate_mesh(B.object_to_meshdata(retopo, args.profile), args.profile, self_intersections=B.self_intersections(retopo))
    info["silhouette_iou_top_front"] = silhouettes(retopo)
    report["retopology"] = info
    report["lods"] = []
    for lod, li in lod_chain(retopo, tuple(args.lod_ratios), prefix=src.name + "_LOD"):
        li["validation"] = validate_mesh(B.object_to_meshdata(lod, args.profile), args.profile, self_intersections=B.self_intersections(lod))
        li["silhouette_iou_top_front"] = silhouettes(lod)
        report["lods"].append(li)
    # LODs decimated directly from the validated source, for comparison with the retopology route.
    report["lods_from_source"] = []
    for lod, li in lod_chain(src, tuple(args.lod_ratios), prefix=src.name + "_SrcLOD"):
        li["validation"] = validate_mesh(B.object_to_meshdata(lod, args.profile), args.profile, self_intersections=B.self_intersections(lod))
        li["silhouette_iou_top_front"] = silhouettes(lod)
        report["lods_from_source"].append(li)
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "retopology.blend"))
    report["passed"] = info["validation"]["passed"] and all(l["validation"]["passed"] for l in report["lods"])
    (out / "retopology_report.json").write_text(json.dumps(report, indent=1, default=float) + "\n", encoding="utf-8")
    print("[RETOPO_DONE]", json.dumps({"passed": report["passed"], "faces": info["faces"], "quad_fraction": info["quad_fraction"],
                                      "deviation": info["deviation_from_source"], "failed": info["validation"]["failed_checks"],
                                      "lods": [(l["triangles"], l["deviation_from_source"]["p95_mm"], l["validation"]["failed_checks"]) for l in report["lods"]],
                                      "lods_from_source": [(l["triangles"], l["deviation_from_source"]["p95_mm"], l["silhouette_iou_top_front"], l["validation"]["failed_checks"]) for l in report["lods_from_source"]]}), flush=True)
    return 0 if report["passed"] else 1


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("brake")
    b.add_argument("--params")
    b.add_argument("--out", required=True)
    v = sub.add_parser("validate")
    v.add_argument("--input", required=True)
    v.add_argument("--profile", required=True, choices=sorted(PROFILES))
    v.add_argument("--profiles", help='JSON map of object name -> profile, e.g. {"Glass": "open_panel"}')
    v.add_argument("--out", required=True)
    r = sub.add_parser("retopo")
    r.add_argument("--input", required=True, help=".blend file")
    r.add_argument("--object", required=True)
    r.add_argument("--target-faces", type=int, required=True)
    r.add_argument("--profile", default="class_a_shell_cut", choices=sorted(PROFILES))
    r.add_argument("--lod-ratios", type=float, nargs="*", default=[0.5, 0.25])
    r.add_argument("--reference-profile")
    r.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    return {"brake": cmd_brake, "validate": cmd_validate, "retopo": cmd_retopo}[args.cmd](args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
