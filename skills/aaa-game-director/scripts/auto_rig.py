"""Build a four-wheel vehicle rig or a Rigify humanoid and export the result."""

import argparse
import importlib
import json
from pathlib import Path
import re
import sys
import tempfile

import addon_utils
import bpy
from mathutils import Vector


WHEELS = {"fl": "FL", "lf": "FL", "frontleft": "FL", "fr": "FR", "rf": "FR", "frontright": "FR",
          "rl": "RL", "lr": "RL", "rearleft": "RL", "rr": "RR", "rearright": "RR"}


def select(objects, active):
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.hide_set(False)
        obj.select_set(True)
    bpy.context.view_layer.objects.active = active


def world_bounds(objects):
    bpy.context.view_layer.update()
    corners = [obj.matrix_world @ Vector(corner) for obj in objects for corner in obj.bound_box]
    return tuple(Vector(tuple(operation(point[axis] for point in corners) for axis in range(3)))
                 for operation in (min, max))


def armature(name):
    rig = bpy.data.objects.new(name, bpy.data.armatures.new(name))
    bpy.context.scene.collection.objects.link(rig)
    rig.show_in_front = True
    select([rig], rig)
    return rig


def bake_transforms(meshes):
    bpy.context.view_layer.update()
    matrices = [obj.matrix_world.copy() for obj in meshes]
    for obj, matrix in zip(meshes, matrices):
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        obj.parent = None
        obj.matrix_world = matrix
    select(meshes, meshes[0])
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


def bind_rigid(obj, rig, bone):
    group = obj.vertex_groups.get(bone) or obj.vertex_groups.new(name=bone)
    group.add(list(range(len(obj.data.vertices))), 1, "REPLACE")
    modifier = obj.modifiers.new("Foundry Skin", "ARMATURE")
    modifier.object = rig
    obj.parent = rig


def vehicle(meshes):
    wheels = {}
    for obj in meshes:
        if obj.name.lower().startswith("wheel_"):
            alias = re.sub(r"[^a-z]", "", obj.name[6:].lower())
            if alias not in WHEELS:
                raise ValueError(f"unknown wheel position in {obj.name}")
            key = WHEELS[alias]
            if key in wheels:
                raise ValueError(f"found multiple wheel meshes for {key}")
            wheels[key] = obj
    if set(wheels) != {"FL", "FR", "RL", "RR"} or len(meshes) <= 4:
        raise ValueError("expected a chassis and four meshes named Wheel_FL, Wheel_FR, Wheel_RL, Wheel_RR")
    centers = {}
    for key, obj in wheels.items():
        low, high = world_bounds([obj])
        if min(high - low) <= 0.0001:
            raise ValueError(f"wheel {obj.name} has degenerate bounds")
        centers[key] = (low + high) / 2
    if not (min(centers[k].x for k in ("FL", "FR")) > max(centers[k].x for k in ("RL", "RR"))
            and min(centers[k].y for k in ("FL", "RL")) > max(centers[k].y for k in ("FR", "RR"))):
        raise ValueError("vehicle must face +X with left wheels on the +Y side")
    rig = armature("FoundryVehicle")
    bpy.ops.object.mode_set(mode="EDIT")
    bones = rig.data.edit_bones
    root = bones.new("root")
    root.tail = Vector((0.4, 0, 0))
    for key in ("FL", "FR", "RL", "RR"):
        bone = bones.new(f"Wheel_{key}")
        bone.head = centers[key]
        bone.tail = bone.head + Vector((0.25, 0, 0))
        bone.parent = root
    bpy.ops.object.mode_set(mode="OBJECT")
    for obj in meshes:
        match = next((key for key, wheel in wheels.items() if wheel == obj), None)
        bind_rigid(obj, rig, f"Wheel_{match}" if match else "root")
    return rig


def humanoid(meshes):
    addon = next((module.__name__ for module in addon_utils.modules()
                  if module.__name__.split(".")[-1] == "rigify"), None)
    if addon is None:
        raise RuntimeError("Rigify humanoid mode requires the installed Blender Rigify extension")
    if not addon_utils.check(addon)[1] and addon_utils.enable(addon, default_set=True) is None:
        raise RuntimeError("Blender found Rigify but could not enable it in this session")
    create_human = importlib.import_module(f"{addon}.metarigs.human").create
    generate_rig = importlib.import_module(f"{addon}.generate").generate_rig
    low, high = world_bounds(meshes)
    size = high - low
    if min(size) <= 0.001:
        raise ValueError("humanoid mesh requires nondegenerate bounds in all axes")
    if not 0.25 <= size.x / size.z <= 1.4:
        raise ValueError("humanoid must stand Z-up in a symmetric neutral pose with arms across X")
    meta = armature("FoundryHumanMetarig")
    create_human(meta)
    bpy.ops.object.mode_set(mode="EDIT")
    bones = list(meta.data.edit_bones)
    endpoints = [point.copy() for bone in bones for point in (bone.head, bone.tail)]
    source_low = Vector(tuple(min(point[axis] for point in endpoints) for axis in range(3)))
    source_high = Vector(tuple(max(point[axis] for point in endpoints) for axis in range(3)))
    source_center = (source_low + source_high) / 2
    source_center.z = source_low.z
    center = (low + high) / 2
    center.z = low.z
    source_size = source_high - source_low
    ratio = size.z / source_size.z
    scales = (size.x / source_size.x, min(ratio * 1.25, size.y / source_size.y), ratio)
    transformed = [center + Vector(tuple((point[i] - source_center[i]) * scales[i] for i in range(3)))
                   for point in endpoints]
    for index, bone in enumerate(bones):
        bone.head, bone.tail = transformed[index * 2:index * 2 + 2]
    bpy.ops.object.mode_set(mode="OBJECT")
    generate_rig(bpy.context, meta)
    rig = meta.data.rigify_target_rig
    if rig is None:
        raise RuntimeError("Rigify did not create an output rig")
    select([*meshes, rig], rig)
    if "FINISHED" not in bpy.ops.object.parent_set(type="ARMATURE_AUTO"):
        raise RuntimeError("Blender automatic weights failed")
    names = {bone.name for bone in rig.data.bones if bone.use_deform}
    for obj in meshes:
        groups = {group.index for group in obj.vertex_groups if group.name in names}
        missed = sum(not any(link.group in groups and link.weight > 1e-6 for link in vertex.groups)
                     for vertex in obj.data.vertices)
        if missed:
            raise RuntimeError(f"{obj.name} has {missed} unweighted vertices. Check topology or metarig alignment")
    return rig


def export(out, rig, meshes):
    out.parent.mkdir(parents=True, exist_ok=True)
    select([rig, *meshes], rig)
    with tempfile.TemporaryDirectory(prefix=".rig-", dir=out.parent) as folder:
        staged = Path(folder) / out.name
        if out.suffix.lower() == ".blend":
            bpy.ops.file.make_paths_absolute()
            bpy.ops.file.pack_all()
            result = bpy.ops.wm.save_as_mainfile(filepath=str(staged), copy=True, relative_remap=False)
        elif out.suffix.lower() == ".fbx":
            result = bpy.ops.export_scene.fbx(
                filepath=str(staged), use_selection=True, object_types={"ARMATURE", "MESH"},
                axis_forward="-Y", axis_up="Z", primary_bone_axis="X", secondary_bone_axis="-Y",
                apply_scale_options="FBX_SCALE_UNITS", add_leaf_bones=False, use_armature_deform_only=True,
                path_mode="COPY", embed_textures=True, bake_anim=False)
        else:
            result = bpy.ops.export_scene.gltf(filepath=str(staged), export_format="GLB", use_selection=True,
                                               export_yup=True, export_def_bones=True, export_animations=False)
        if "FINISHED" not in result or not staged.is_file():
            raise RuntimeError(f"rig export failed for {out}")
        staged.replace(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rig-type", required=True, choices=("vehicle", "humanoid"))
    parser.add_argument("--input", type=Path, help="BLEND, FBX or GLB; defaults to the Blender scene already loaded")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    output = args.out.resolve()
    if output.suffix.lower() not in (".blend", ".fbx", ".glb"):
        parser.error("--out must end in .blend, .fbx or .glb")
    if args.input:
        source = args.input.resolve()
        if not source.is_file() or source == output:
            parser.error("--input must be a readable file distinct from the output")
        suffix = source.suffix.lower()
        if suffix == ".blend":
            bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False)
        elif suffix in (".fbx", ".glb"):
            bpy.ops.wm.read_factory_settings(use_empty=True)
            operator = bpy.ops.import_scene.fbx if suffix == ".fbx" else bpy.ops.import_scene.gltf
            if "FINISHED" not in operator(filepath=str(source)):
                raise RuntimeError(f"could not import {source}")
        else:
            parser.error("--input must end in .blend, .fbx or .glb")
    meshes = [obj for obj in bpy.context.view_layer.objects if obj.type == "MESH" and not obj.hide_get()
              and not obj.name.startswith("UCX_") and len(obj.data.vertices)]
    if not meshes or any(obj.find_armature() for obj in meshes):
        raise ValueError("provide visible unrigged source meshes")
    bake_transforms(meshes)
    rig = (vehicle if args.rig_type == "vehicle" else humanoid)(meshes)
    export(output, rig, meshes)
    bones = rig.data.bones
    summary = {"type": args.rig_type, "output": str(output), "bone_count": len(bones),
               "deform_bone_count": sum(bone.use_deform for bone in bones), "meshes": len(meshes)}
    if args.rig_type == "vehicle":
        summary["bones"] = [bone.name for bone in bones]
    print("[RIG_OK]", json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
