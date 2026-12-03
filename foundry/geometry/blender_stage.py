"""Phase 2A Blender stage: build, validate, export and render the demonstration assets.

    blender --background --factory-startup --python foundry/geometry/blender_stage.py -- \
        --profile workspace/phase2a/coupe_fp01/calibration/reference_profile.json \
        --out workspace/phase2a/coupe_fp01/build --evidence benchmarks/v2/phase2a

Steps: loft cage -> subdivided skin -> wheel wells (exact boolean) + controlled bevels -> brake
disc assembly placed from the reference -> validation (topology, normals, UVs, BVH
self-intersection, component intersection, silhouettes) -> .blend/GLB/FBX export -> hierarchy
round-trip check -> Workbench renders.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import time

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

from foundry.geometry import blender_ops as B  # noqa: E402
from foundry.geometry.body import BodySettings, build_body  # noqa: E402
from foundry.geometry.loft import LoftSettings, fairness, loft_body, symmetry_error  # noqa: E402
from foundry.geometry.silhouette import Grid, iou, boundary_error_m, project_mask  # noqa: E402
from foundry.geometry.validate import validate_mesh  # noqa: E402

WELL_DEPTH_M = 0.30
SILHOUETTE_MIN_IOU = 0.95


def timed(log: dict, key: str):
    class _T:
        def __enter__(self):
            self.t = time.perf_counter()

        def __exit__(self, *a):
            log[key] = round(time.perf_counter() - self.t, 2)
    return _T()


def component_intersections(objs: list) -> list[dict]:
    """Face overlaps between separate components, in world space."""
    trees = {}
    for o in objs:
        mw = o.matrix_world
        verts = [mw @ v.co for v in o.data.vertices]
        trees[o.name] = BVHTree.FromPolygons(verts, [tuple(p.vertices) for p in o.data.polygons], epsilon=0.0)
    out = []
    names = sorted(trees)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            out.append({"a": a, "b": b, "overlapping_face_pairs": len(trees[a].overlap(trees[b]))})
    return out


def build_brake_assembly(hub: Vector, mats: dict) -> tuple:
    """Cross-drilled brake disc and hat as separate components, axis along Y, pivots at the hub."""
    rot = Matrix.Rotation(math.radians(90), 4, "X")
    disc_y = hub.y - 0.06
    disc = B.cylinder("FP01_Disc_FL", 0.170, 0.028, 128, Matrix.Translation((hub.x, disc_y, hub.z)) @ rot, mats["disc"])
    bore = B.cylinder("cut_bore", 0.100, 0.06, 128, Matrix.Translation((hub.x, disc_y, hub.z)) @ rot)
    holes = []
    for row, radius in enumerate((0.118, 0.133, 0.148)):
        for k in range(18):
            a = 2 * math.pi * k / 18 + row * math.radians(6.6667)
            c = Vector((hub.x + radius * math.cos(a), disc_y, hub.z + radius * math.sin(a)))
            holes.append(B.cylinder(f"cut_hole_{row}_{k}", 0.0045, 0.06, 24, Matrix.Translation(c) @ rot))
    cutter = B.join_meshes([bore, *holes], "cut_disc")
    disc_bool = B.boolean_difference(disc, cutter)
    disc_bevel = B.bevel_feature_edges(disc, 0.0008, 2, 60.0)

    hat_y = disc_y + 0.014 + 0.0005 + 0.020
    hat = B.cylinder("FP01_Hat_FL", 0.0995, 0.040, 128, Matrix.Translation((hub.x, hat_y, hub.z)) @ rot, mats["hat"])
    cuts = [B.cylinder("cut_centre", 0.033, 0.06, 64, Matrix.Translation((hub.x, hat_y, hub.z)) @ rot)]
    for k in range(5):
        a = 2 * math.pi * k / 5
        c = Vector((hub.x + 0.05715 * math.cos(a), hat_y, hub.z + 0.05715 * math.sin(a)))
        cuts.append(B.cylinder(f"cut_lug_{k}", 0.007, 0.06, 32, Matrix.Translation(c) @ rot))
    hat_bool = B.boolean_difference(hat, B.join_meshes(cuts, "cut_hat"))
    hat_bevel = B.bevel_feature_edges(hat, 0.001, 2, 60.0)
    for o in (disc, hat):
        B.set_origin(o, hub)
    return disc, hat, {"disc_boolean": disc_bool, "disc_bevelled_edges": disc_bevel,
                       "hat_boolean": hat_bool, "hat_bevelled_edges": hat_bevel, "drill_holes": len(holes)}


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--evidence", required=True, type=Path)
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--wells", choices=("topology", "boolean"), default="topology",
                    help="topology: arches built into the cage (Phase 2A.1). boolean: legacy Phase 2A cut, kept to reproduce its defects")
    ap.add_argument("--stations", type=int, help="override the number of loft stations (density study)")
    ap.add_argument("--station-mode", choices=("adaptive", "cosine"), help="override station placement (density study)")
    args = ap.parse_args(argv)
    out, ev = args.out.resolve(), args.evidence.resolve()
    (ev / "renders").mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    times: dict[str, float] = {}

    bpy.ops.wm.read_factory_settings(use_empty=True)
    profile = json.loads(args.profile.read_text(encoding="utf-8"))
    cal_dir = args.profile.parent
    mats = {
        "body": B.make_material("FP01_Body", (0.78, 0.78, 0.80, 1.0)),
        "liner": B.make_material("FP01_WellLiner", (0.12, 0.12, 0.13, 1.0)),
        "disc": B.make_material("FP01_DiscIron", (0.42, 0.42, 0.44, 1.0), metallic=1.0, roughness=0.4),
        "hat": B.make_material("FP01_HatAlloy", (0.62, 0.60, 0.56, 1.0), metallic=1.0, roughness=0.3),
        "wire": B.make_material("Wire", (0.05, 0.05, 0.06, 1.0)),
    }
    src = bpy.data.collections.new("FP01_Source")
    bpy.context.scene.collection.children.link(src)

    report: dict = {"profile": str(args.profile.name), "components": {}, "operations": {}}

    xs = np.asarray(profile["x"])
    hw = np.asarray(profile["half_width"])
    arches = profile["arches"]
    report["wells"] = args.wells

    if args.wells == "topology":
        # 1. Cage with wheel arches, rolled lips and liners built into the topology
        with timed(times, "loft_cage_s"):
            body_settings = BodySettings()
            if args.stations:
                body_settings.stations = args.stations
            if args.station_mode:
                body_settings.station_mode = args.station_mode
            cage_md = build_body(profile, body_settings, name="FP01_Body_Cage")
            cage = B.mesh_to_object(cage_md, collection=src, material=mats["body"])
            cage.data.materials.append(mats["liner"])
            idx = [1 if m_ == "liner" else 0 for m_ in cage_md.metadata["face_materials"]]
            cage.data.polygons.foreach_set("material_index", idx)
            cage.data.update()
        report["operations"]["body"] = {k: v for k, v in cage_md.metadata.items() if k != "face_materials"}
        report["operations"]["body"]["symmetry_error_m"] = symmetry_error(cage_md)
        # 2. Skin and shell: one level of Catmull-Clark. No boolean is involved.
        with timed(times, "subdivide_skin_s"):
            skin = B.duplicate(cage, "FP01_Body_Skin", collection=src)
            sub = skin.modifiers.new("subd", "SUBSURF")
            sub.levels = sub.render_levels = 1
            sub.uv_smooth = "PRESERVE_BOUNDARIES"
            B.apply_modifiers(skin)
            B.shade_smooth(skin)
            shell = B.duplicate(skin, "FP01_Body_Shell")
            B.shade_smooth(shell)
        report["operations"]["arch_lip_treatment"] = (
            f"rolled lip: fillet radius {body_settings.lip_radius_m * 1000:.0f} mm from the side surface into a cylindrical liner, "
            "lip and support loops on concentric arcs, harmonic relaxation of the surrounding grid")
        fair = cage_md.metadata["fairness"]
    else:
        # Legacy Phase 2A path: loft, then exact-boolean wheel wells. Kept so the regression test can
        # reproduce the sliver defect it caused.
        with timed(times, "loft_cage_s"):
            settings = LoftSettings()
            cage_md = loft_body(profile, settings, name="FP01_Body_Cage")
            cage = B.mesh_to_object(cage_md, collection=src, material=mats["body"])
        with timed(times, "subdivide_skin_s"):
            skin = B.duplicate(cage, "FP01_Body_Skin", collection=src)
            sub = skin.modifiers.new("subd", "SUBSURF")
            sub.levels = sub.render_levels = 1
            sub.uv_smooth = "PRESERVE_BOUNDARIES"
            B.apply_modifiers(skin)
            B.shade_smooth(skin)
        with timed(times, "wheel_wells_s"):
            shell = B.duplicate(skin, "FP01_Body_Shell")
            cutters = []
            for i, arch in enumerate(arches):
                local_w = float(np.interp(arch["x"], xs, hw))
                for side in (1, -1):
                    y_out = side * (local_w + 0.10)
                    y_in = side * (local_w - WELL_DEPTH_M)
                    centre = Vector((arch["x"], (y_out + y_in) / 2, arch["z"]))
                    m = Matrix.Translation(centre) @ Matrix.Rotation(math.radians(90), 4, "X")
                    cutters.append(B.cylinder(f"cut_well_{i}_{side}", arch["radius"], abs(y_out - y_in), 256, m, mats["liner"]))
            report["operations"]["wheel_well_boolean"] = B.boolean_difference(shell, B.join_meshes(cutters, "cut_wells"))
            shell.data.set_sharp_from_angle(angle=math.radians(40))
            names = [m.name for m in shell.data.materials]
            liner_index = names.index("FP01_WellLiner") if "FP01_WellLiner" in names else None
            boxes = [(0.94, 0.50, 0.99, 0.61), (0.94, 0.62, 0.99, 0.73), (0.94, 0.74, 0.99, 0.85), (0.94, 0.86, 0.99, 0.97)]
            k = 0
            for a in arches:
                for side in (1, -1):
                    def flt(f, uv, a=a, side=side):
                        c = f.calc_center_median()
                        if side * c.y <= 0 or math.hypot(c.x - a["x"], c.z - a["z"]) > a["radius"] + 0.03:
                            return False
                        us = [l[uv].uv.x for l in f.loops]
                        return (liner_index is not None and f.material_index == liner_index) or (max(us) - min(us) > 0.2)
                    B.well_uv(shell, flt, Vector((a["x"], 0, a["z"])), boxes[k])
                    k += 1
            B.shade_smooth(shell)
        report["operations"]["arch_lip_treatment"] = "legacy: sharp boolean edge (Phase 2A)"
        fair = fairness(cage_md)

    # 4. Brake assembly at the front-left wheel centre taken from the reference arch
    with timed(times, "brake_assembly_s"):
        fl = max(arches, key=lambda a: a["x"])
        track_half = float(np.interp(fl["x"], xs, hw)) - 0.13
        hub = Vector((fl["x"], track_half, fl["z"]))
        disc, hat, brake_ops = build_brake_assembly(hub, mats)
        report["operations"]["brake_assembly"] = brake_ops

    # 5. Hierarchy
    root = B.empty("FP01", (0, 0, 0))
    B.set_parent_keep_transform(shell, root)
    brake = B.empty("FP01_Brake_FL", hub, parent=root)
    B.set_parent_keep_transform(disc, brake)
    B.set_parent_keep_transform(hat, brake)

    # 6. Validation
    with timed(times, "validation_s"):
        report["operations"]["fairness"] = fair
        fairness_checks = [
            {"id": "fairness_section_ripple", "measured": fair["section_ripple_deg_p95"], "limit": "<= 3.0 deg (p95)",
             "status": "pass" if fair["section_ripple_deg_p95"] <= 3.0 else "fail"},
            {"id": "fairness_longitudinal_ripple", "measured": fair["longitudinal_ripple_deg_p95"], "limit": "<= 2.0 deg (p95)",
             "status": "unverified" if fair["longitudinal_ripple_deg_p95"] is None else ("pass" if fair["longitudinal_ripple_deg_p95"] <= 2.0 else "fail")},
        ]
        masks = {v: (np.load(cal_dir / d["mask_npy"]), Grid.from_dict(d["grid"])) for v, d in profile["reference_masks"].items()}
        sil, sil_err, mesh_masks = {}, {}, {}
        shell_md = B.object_to_meshdata(shell, "class_a_shell_cut")
        tris = shell_md.triangles()
        # A side elevation shows the outer skin's arch outline; well liners sit behind the opening,
        # so they are left out of the side projection (they are part of the body, not the silhouette).
        outer = [f for f, mname in zip(shell_md.faces, shell_md.metadata["face_materials"]) if mname != "FP01_WellLiner"]
        from foundry.geometry.meshdata import MeshData as _MD
        outer_tris = _MD("outer", shell_md.vertices, outer).triangles()
        for view, (ref, grid) in masks.items():
            mk = project_mask(shell_md.vertices, outer_tris if view == "side" else tris, view, grid)
            mesh_masks[view] = mk
            sil[view] = iou(mk, ref)
            sil_err[view] = boundary_error_m(mk, ref, grid.m_per_px)
            np.save(out / f"shell_{view}_mask.npy", mk)
        results = {
            "cage": validate_mesh(B.object_to_meshdata(cage, "subd_cage"), "subd_cage", self_intersections=B.self_intersections(cage),
                                  extra_checks=fairness_checks),
            "skin": validate_mesh(B.object_to_meshdata(skin, "class_a_shell"), "class_a_shell", self_intersections=B.self_intersections(skin)),
            "shell": validate_mesh(shell_md, "class_a_shell_cut", self_intersections=B.self_intersections(shell),
                                   silhouette=sil, silhouette_min_iou=SILHOUETTE_MIN_IOU),
            "disc": validate_mesh(B.object_to_meshdata(disc, "mechanical_part"), "mechanical_part", self_intersections=B.self_intersections(disc)),
            "hat": validate_mesh(B.object_to_meshdata(hat, "mechanical_part"), "mechanical_part", self_intersections=B.self_intersections(hat)),
        }
        inter = component_intersections([shell, disc, hat])
        results["assembly"] = {
            "passed": all(i["overlapping_face_pairs"] == 0 for i in inter),
            "component_intersections": inter,
        }
        report["silhouette_boundary_error"] = sil_err
        report["components"] = results

    # 7. Save and export
    with timed(times, "save_blend_s"):
        live = B.duplicate(cage, "FP01_Body_Cage_LiveSubD", collection=src)
        m = live.modifiers.new("subd", "SUBSURF")
        m.levels, m.render_levels = 2, 2
        live.hide_render = True
        blend = out / "fp01_phase2a.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    # 8. Renders
    renders = []
    if not args.no_render:
        with timed(times, "render_s"):
            B.setup_workbench()
            L = profile["dimensions"]["length_m"]
            Wd = profile["dimensions"]["width_m"]
            H = profile["dimensions"]["height_m"]
            c = (0, 0, H / 2)
            vis_shell = [shell, disc, hat]
            views = {
                "fp01_side": B.camera("cam_side", (0, 20, H / 2), c, ortho_scale=L * 1.12),
                "fp01_front": B.camera("cam_front", (20, 0, H / 2), c, ortho_scale=Wd * 1.6),
                "fp01_rear": B.camera("cam_rear", (-20, 0, H / 2), c, ortho_scale=Wd * 1.6),
                "fp01_top": B.camera("cam_top", (0, 0, 20), (0, 0, 0), ortho_scale=L * 1.12),
                "fp01_persp_front_left": B.camera("cam_p1", (5.2, 4.6, 2.1), (0.1, 0, 0.55), lens=50),
                "fp01_persp_rear_right": B.camera("cam_p2", (-5.4, -4.3, 2.4), (0, 0, 0.55), lens=50),
            }
            for name, cam in views.items():
                renders.append(B.render(cam, str(ev / "renders" / f"{name}.png"), vis_shell))
            wire = B.wire_overlay(cage, 0.0025, mats["wire"])
            renders.append(B.render(views["fp01_persp_front_left"], str(ev / "renders" / "fp01_cage_wire_persp.png"), [cage, wire]))
            renders.append(B.render(views["fp01_side"], str(ev / "renders" / "fp01_cage_wire_side.png"), [cage, wire]))
            nose_cam = B.camera("cam_nose", (L / 2 + 1.6, 1.3, 0.9), (L / 2 - 0.1, 0.0, 0.45), lens=50)
            renders.append(B.render(nose_cam, str(ev / "renders" / "fp01_nose_cage_wire.png"), [cage, wire]))
            shell_wire = B.wire_overlay(shell, 0.0012, mats["wire"])
            hub_cam = B.camera("cam_well", (fl["x"] + 0.9, 2.4, 0.75), (fl["x"], hub.y, fl["z"]), lens=60)
            renders.append(B.render(hub_cam, str(ev / "renders" / "fp01_front_well_closeup.png"), vis_shell))
            renders.append(B.render(hub_cam, str(ev / "renders" / "fp01_front_well_wire.png"), [shell, shell_wire, disc, hat]))
            brake_cam = B.camera("cam_brake", (hub.x + 0.25, hub.y + 0.55, hub.z + 0.2), (hub.x, hub.y - 0.04, hub.z), lens=50)
            disc_wire = B.wire_overlay(disc, 0.0004, mats["wire"])
            hat_wire = B.wire_overlay(hat, 0.0004, mats["wire"])
            renders.append(B.render(brake_cam, str(ev / "renders" / "fp01_brake_closeup.png"), [disc, hat]))
            renders.append(B.render(brake_cam, str(ev / "renders" / "fp01_brake_wire.png"), [disc, hat, disc_wire, hat_wire]))
            for o in (wire, shell_wire, disc_wire, hat_wire):
                bpy.data.objects.remove(o, do_unlink=True)
    report["renders"] = [str(Path(r).name) for r in renders]

    # 7b. Export (after the renders, so wireframes show the polygon topology, not export triangles)
    with timed(times, "export_s"):
        # The .blend above keeps the editable polygon source. The exported game mesh is triangulated
        # here (the glTF exporter's own fan triangulation leaves slivers on boolean caps), and the
        # exported files are re-validated by the pipeline.
        report["operations"]["export_triangulation"] = {o.name: B.triangulate_for_export(o) for o in (shell, disc, hat)}
        B.select_tree(root)
        glb = out / "fp01_phase2a.glb"
        bpy.ops.export_scene.gltf(filepath=str(glb), export_format="GLB", use_selection=True, export_apply=True, export_yup=True)
        fbx = out / "fp01_phase2a.fbx"
        bpy.ops.export_scene.fbx(filepath=str(fbx), use_selection=True, apply_unit_scale=True, object_types={"EMPTY", "MESH"},
                                 axis_forward="-Y", axis_up="Z", bake_space_transform=False)
        hierarchy = B.hierarchy_record(root)
        report["exports"] = {p.name: p.stat().st_size for p in (blend, glb, fbx)}
        (ev / "fp01_hierarchy.json").write_text(json.dumps(hierarchy, indent=1) + "\n", encoding="utf-8")

    # 9. Round-trip: re-import the GLB into an empty scene and compare the hierarchy
    with timed(times, "roundtrip_s"):
        expected = {r["name"]: r for r in hierarchy}
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(glb))
        bpy.context.view_layer.update()
        rt = []
        for name, rec in expected.items():
            o = bpy.data.objects.get(name)
            if o is None:
                rt.append({"name": name, "found": False})
                continue
            d = max(abs(a - b) for ra, rb in zip(rec["matrix_world"], o.matrix_world) for a, b in zip(ra, rb))
            rt.append({"name": name, "found": True, "parent_match": (o.parent.name if o.parent else None) == rec["parent"],
                       "max_matrix_delta": round(d, 6)})
        report["glb_roundtrip"] = {
            "passed": all(r.get("found") and r["parent_match"] and r["max_matrix_delta"] < 1e-4 for r in rt),
            "objects": rt,
        }

    times["total_s"] = round(time.perf_counter() - t_all, 2)
    report["timings"] = times
    report["blender_version"] = bpy.app.version_string
    report["all_passed"] = all(v["passed"] for v in report["components"].values()) and report["glb_roundtrip"]["passed"]
    (ev / "fp01_validation.json").write_text(json.dumps(report, indent=1, default=float) + "\n", encoding="utf-8")
    print("[PHASE2A_BLENDER_OK]", json.dumps({
        "all_passed": report["all_passed"],
        "failed": {k: v.get("failed_checks", []) for k, v in report["components"].items() if not v["passed"]},
        "silhouette_iou": {k: round(v, 4) for k, v in sil.items()},
        "roundtrip": report["glb_roundtrip"]["passed"],
        "timings": times,
    }), flush=True)
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
