"""Build a grounded static game asset from a trusted Blender Python generator."""

import argparse
from itertools import product
import json
import math
import os
from pathlib import Path
import re
import runpy
import shutil
import sys
import tempfile
import time

import bmesh
import bpy
from mathutils import Vector


RATIOS = (1.0, 0.5, 0.2)
PBR_INPUTS = {
    "base_color": "Base Color", "roughness": "Roughness", "metallic": "Metallic",
    "emission": "Emission Color", "normal": "Normal",
}


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--lods", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--collision", choices=("convex", "none"), default="convex")
    parser.add_argument("--asset-name")
    parser.add_argument("--tri-budget", type=int)
    parser.add_argument("--dimensions", nargs=3, type=float, metavar=("X", "Y", "Z"))
    parser.add_argument("--texture-size", type=int, choices=(256, 512, 1024, 2048, 4096), default=1024)
    parser.add_argument("--tex-res", choices=("1k", "2k", "4k"),
                        help="set both the source PBR tier and baked atlas size")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    args.script = args.script.resolve()
    args.out = args.out.resolve()
    args.asset_name = args.asset_name or args.out.stem
    if not args.script.is_file() or args.script.suffix.lower() != ".py":
        parser.error("--script must point to a Python file")
    if args.out.suffix.lower() not in (".fbx", ".glb"):
        parser.error("--out must end in .fbx or .glb")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", args.asset_name):
        parser.error("--asset-name must contain at most 40 ASCII letters, digits or underscores")
    if args.tri_budget is not None and args.tri_budget < 1:
        parser.error("--tri-budget must be positive")
    if args.dimensions and any(not math.isfinite(value) or value <= 0 for value in args.dimensions):
        parser.error("--dimensions must be finite and positive")
    return args


def select(objects, active):
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.hide_set(False)
        obj.hide_viewport = False
        obj.select_set(True)
    bpy.context.view_layer.objects.active = active


def fallback_material():
    material = bpy.data.materials.new("Foundry Neutral")
    material.use_nodes = True
    tree = material.node_tree
    shader = tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (0.21, 0.25, 0.28, 1)
    shader.inputs["Metallic"].default_value = 0.22
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 18
    ramp = tree.nodes.new("ShaderNodeMapRange")
    ramp.inputs["To Min"].default_value = 0.42
    ramp.inputs["To Max"].default_value = 0.68
    tree.links.new(noise.outputs["Fac"], ramp.inputs["Value"])
    tree.links.new(ramp.outputs["Result"], shader.inputs["Roughness"])
    return material


def build_source(script, asset_name, *, keep_glazing=True):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1
    sys.path.insert(0, str(script.parent))
    try:
        runpy.run_path(str(script), run_name="__main__")
    finally:
        sys.path.pop(0)
    source = sorted((obj for obj in scene.objects if obj.type == "MESH" and not obj.get("foundry_helper")
                     and (keep_glazing or not obj.get("foundry_glazing"))),
                    key=lambda obj: obj.name)
    if not source:
        raise ValueError("generator created no mesh objects")
    select(source, source[0])
    # Evaluated copies preserve modifier results and world transforms, including parent chains.
    depsgraph = bpy.context.evaluated_depsgraph_get()
    parts = []
    for obj in source:
        if obj.find_armature() or obj.data.shape_keys:
            raise ValueError(f"{obj.name}: expected a static mesh")
        evaluated = obj.evaluated_get(depsgraph)
        mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=depsgraph)
        if not mesh.polygons:
            raise ValueError(f"{obj.name}: expected a mesh with faces")
        mesh.transform(evaluated.matrix_world)
        part = bpy.data.objects.new(f"Factory {obj.name}", mesh)
        parts.append((part, bool(obj.get("foundry_beveled", False))))

    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    default = fallback_material()
    for part, beveled in parts:
        scene.collection.objects.link(part)
        if not len(part.data.materials):
            part.data.materials.append(default)
        for index, material in enumerate(part.data.materials):
            if material is None:
                part.data.materials[index] = default
        if not beveled:
            bevel = part.modifiers.new("Edge highlights", "BEVEL")
            bevel.width = 0.008
            bevel.segments = 2
            bevel.limit_method = "ANGLE"
            select([part], part)
            bpy.ops.object.modifier_apply(modifier=bevel.name)

    objects = [part for part, _ in parts]
    obj = objects[0]
    select(objects, obj)
    if len(objects) > 1:
        bpy.ops.object.join()
    obj.name = f"{asset_name}_LOD0"
    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    coordinates = [vertex.co for vertex in mesh.vertices]
    if any(not all(map(math.isfinite, co)) for co in coordinates):
        raise ValueError("mesh contains nonfinite coordinates")
    low = Vector(tuple(min(co[axis] for co in coordinates) for axis in range(3)))
    high = Vector(tuple(max(co[axis] for co in coordinates) for axis in range(3)))
    offset = Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z))
    for vertex in mesh.vertices:
        vertex.co -= offset
    mesh.update()
    return obj, high - low


def unwrap(obj, resolution):
    select([obj], obj)
    uv = obj.data.uv_layers.new(name="FoundryAtlas", do_init=False)
    obj.data.uv_layers.active = uv
    uv.active_render = True
    uv_name = uv.name
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(margin_method="FRACTION", island_margin=6 / resolution)
    bpy.ops.object.mode_set(mode="OBJECT")
    return uv_name


def principled(material, *, allow_transmission=False):
    if not material.use_nodes or material.node_tree is None:
        raise ValueError(f"{material.name}: an opaque Principled BSDF material is required")
    tree = material.node_tree
    output = next((node for node in tree.nodes if node.type == "OUTPUT_MATERIAL" and
                   node.is_active_output), None)
    if output is None:
        raise ValueError(f"{material.name}: material output is missing")
    surface = output.inputs["Surface"]
    if not surface.is_linked or surface.links[0].from_node.type != "BSDF_PRINCIPLED":
        raise ValueError(f"{material.name}: connect the Principled BSDF directly to the active output")
    shader = surface.links[0].from_node
    for name, value in (("Alpha", 1), ("Transmission Weight", 0), ("Coat Weight", 0),
                        ("Sheen Weight", 0), ("Subsurface Weight", 0), ("Anisotropic IOR Level", 0)):
        if allow_transmission and name == "Transmission Weight":
            continue
        socket = shader.inputs.get(name)
        if socket and (socket.is_linked or abs(socket.default_value - value) > 1e-5):
            raise ValueError(f"{material.name}: unsupported portable atlas input {name}")
    return tree, output, shader


def needs_emission(shaders):
    for _, _, shader in shaders:
        strength = shader.inputs["Emission Strength"]
        color = shader.inputs["Emission Color"]
        if (strength.is_linked or strength.default_value > 0) and (
            color.is_linked or any(color.default_value[:3])
        ):
            return True
    return False


def wire_input(tree, source, target, grayscale=False):
    if source.is_linked:
        tree.links.new(source.links[0].from_socket, target)
    elif grayscale:
        target.default_value = (source.default_value,) * 3 + (1,)
    else:
        target.default_value = source.default_value


def bake_channel(shaders, channel, image, margin, uv_name):
    edits = []
    try:
        for tree, output, shader in shaders:
            target = tree.nodes.new("ShaderNodeTexImage")
            target.image = image
            tree.nodes.active = target
            origin = output.inputs["Surface"].links[0].from_socket
            emissive = None
            if channel != "normal":
                emissive = tree.nodes.new("ShaderNodeEmission")
                source = shader.inputs[PBR_INPUTS[channel]]
                wire_input(tree, source, emissive.inputs["Color"], channel in ("roughness", "metallic"))
                if channel == "emission":
                    wire_input(tree, shader.inputs["Emission Strength"], emissive.inputs["Strength"])
                tree.links.new(emissive.outputs[0], output.inputs["Surface"])
            edits.append((tree, output, origin, target, emissive))
        status = bpy.ops.object.bake(type="NORMAL" if channel == "normal" else "EMIT",
                                     margin=margin, margin_type="EXTEND", uv_layer=uv_name,
                                     use_clear=True, normal_space="TANGENT")
        if "FINISHED" not in status:
            raise RuntimeError(f"Cycles failed baking {channel}")
    finally:
        for tree, output, origin, target, emissive in edits:
            if emissive is not None:
                tree.nodes.remove(emissive)
                tree.links.new(origin, output.inputs["Surface"])
            tree.nodes.remove(target)


def bake_material(obj, asset_name, folder, resolution, uv_name):
    directory = folder / f"{asset_name}_pbr"
    directory.mkdir()
    source_slots = list(obj.data.materials)
    glass = list(dict.fromkeys(material for material in source_slots if material.get("foundry_glazing")))
    render_slots = {material: index for index, material in enumerate(glass, start=1)}
    shaders = [principled(material, allow_transmission=material in render_slots)
               for material in dict.fromkeys(source_slots)]
    channels = ["base_color", "roughness", "metallic"]
    if needs_emission(shaders):
        channels.append("emission")
    if any(shader.inputs["Normal"].is_linked for _, _, shader in shaders):
        channels.append("normal")

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    select([obj], obj)
    images = {}
    for channel in channels:
        image = bpy.data.images.new(f"{asset_name}_{channel}", width=resolution, height=resolution, alpha=False)
        image.colorspace_settings.name = "sRGB" if channel in ("base_color", "emission") else "Non-Color"
        bake_channel(shaders, channel, image, 4, uv_name)
        image.filepath_raw = str(directory / f"{channel}.png")
        image.file_format = "PNG"
        image.save()
        images[channel] = image
    index = {channel: f"{channel}.png" for channel in channels}
    (directory / "materials.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")

    material = bpy.data.materials.new(f"{asset_name}_PBR")
    material.use_nodes = True
    tree = material.node_tree
    shader = tree.nodes.get("Principled BSDF")
    uv = tree.nodes.new("ShaderNodeUVMap")
    uv.uv_map = uv_name
    for channel, image in images.items():
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = image
        tree.links.new(uv.outputs["UV"], node.inputs["Vector"])
        signal = node.outputs["Color"]
        if channel == "normal":
            normal = tree.nodes.new("ShaderNodeNormalMap")
            normal.uv_map = uv_name
            tree.links.new(signal, normal.inputs["Color"])
            signal = normal.outputs["Normal"]
        elif channel == "emission":
            shader.inputs["Emission Strength"].default_value = 1
        tree.links.new(signal, shader.inputs[PBR_INPUTS[channel]])

    face_slots = [render_slots.get(source_slots[face.material_index], 0) for face in obj.data.polygons]
    obj.data.materials.clear()
    obj.data.materials.append(material)
    for pane in glass:
        obj.data.materials.append(pane)
    for face, slot in zip(obj.data.polygons, face_slots):
        face.material_index = slot
    # FBX and glTF consumers use the first exported UV set for the atlas.
    for layer in list(obj.data.uv_layers):
        if layer.name != uv_name:
            obj.data.uv_layers.remove(layer)
    return directory


def triangles(obj):
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)


def make_lods(base, asset_name, count):
    lods = [base]
    for index, ratio in enumerate(RATIOS[1:count], start=1):
        obj = base.copy()
        obj.data = base.data.copy()
        obj.name = f"{asset_name}_LOD{index}"
        bpy.context.scene.collection.objects.link(obj)
        select([obj], obj)
        decimate = obj.modifiers.new("Triangle reduction", "DECIMATE")
        decimate.ratio = ratio
        decimate.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=decimate.name)
        lods.append(obj)
    return lods


def convex_mesh(points):
    bm = bmesh.new()
    for point in points:
        bm.verts.new(point)
    result = bmesh.ops.convex_hull(bm, input=list(bm.verts), use_existing_faces=False)
    unused = set(result["geom_unused"]) | set(result["geom_interior"])
    vertices = [item for item in unused if isinstance(item, bmesh.types.BMVert) and item.is_valid]
    if vertices:
        bmesh.ops.delete(bm, geom=vertices, context="VERTS")
    return bm


def make_collision(base, asset_name):
    points = [vertex.co.copy() for vertex in base.data.vertices]
    directions = [Vector(values) for values in product((-1, 0, 1), repeat=3) if any(values)]
    support = {tuple(max(points, key=direction.dot)) for direction in directions}
    hull = convex_mesh(sorted(support))
    if len(hull.faces) < 4 or abs(hull.calc_volume()) < 1e-10:
        hull.free()
        bounds = [(min(p[axis] for p in points), max(p[axis] for p in points)) for axis in range(3)]
        extents = [(low, max(high, low + 0.005)) for low, high in bounds]
        hull = convex_mesh(product(*extents))
    bmesh.ops.triangulate(hull, faces=list(hull.faces))
    mesh = bpy.data.meshes.new(f"{asset_name}_Collision")
    hull.to_mesh(mesh)
    hull.free()
    obj = bpy.data.objects.new(f"UCX_{base.name}_00", mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def export(output, lods, collision):
    objects = lods + ([collision] if collision else [])
    if output.suffix.lower() == ".fbx":
        if len(lods) > 1:
            group = bpy.data.objects.new(f"{lods[0].name[:-5]}_LODs", None)
            bpy.context.scene.collection.objects.link(group)
            group["fbx_type"] = "LodGroup"
            for lod in lods:
                lod.parent = group
            objects.append(group)
        select(objects, lods[0])
        result = bpy.ops.export_scene.fbx(
            filepath=str(output), use_selection=True, object_types={"EMPTY", "MESH"},
            apply_scale_options="FBX_SCALE_UNITS", axis_forward="-Y", axis_up="Z",
            mesh_smooth_type="FACE", use_triangles=True, use_custom_props=True,
            path_mode="RELATIVE", bake_anim=False,
        )
    else:
        select(objects, lods[0])
        result = bpy.ops.export_scene.gltf(filepath=str(output), export_format="GLB",
                                           use_selection=True, export_yup=True,
                                           export_extras=True, export_animations=False)
    if "FINISHED" not in result or not output.is_file() or not output.stat().st_size:
        raise RuntimeError(f"export failed for {output.name}")


def main():
    args = arguments()
    started = time.perf_counter()
    previous_res = os.environ.get("FOUNDRY_TEXTURE_RES")
    if args.tex_res:
        args.texture_size = {"1k": 1024, "2k": 2048, "4k": 4096}[args.tex_res]
        os.environ["FOUNDRY_TEXTURE_RES"] = args.tex_res
    try:
        obj, dimensions = build_source(args.script, args.asset_name,
                                       keep_glazing=args.out.suffix.lower() == ".glb")
    finally:
        if args.tex_res:
            if previous_res is None:
                os.environ.pop("FOUNDRY_TEXTURE_RES", None)
            else:
                os.environ["FOUNDRY_TEXTURE_RES"] = previous_res
    base_count = triangles(obj)
    if args.tri_budget is not None and base_count > args.tri_budget:
        raise ValueError(f"LOD0 has {base_count} triangles, budget is {args.tri_budget}")
    if args.dimensions:
        for axis, actual, expected in zip("XYZ", dimensions, args.dimensions):
            if abs(actual - expected) > max(0.002, 0.02 * expected):
                raise ValueError(f"{axis} size {actual:.4f} m differs from manifest {expected:.4f} m")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".factory-", dir=args.out.parent) as temporary:
        folder = Path(temporary)
        uv_name = unwrap(obj, args.texture_size)
        material_directory = bake_material(obj, args.asset_name, folder, args.texture_size, uv_name)
        lods = make_lods(obj, args.asset_name, args.lods)
        collision = make_collision(obj, args.asset_name) if args.collision == "convex" else None
        for index, lod in enumerate(lods):
            lod["foundry_lod"] = index
        if collision:
            collision["foundry_collision"] = True
        staged = folder / args.out.name
        export(staged, lods, collision)
        if args.out.suffix.lower() == ".fbx":
            shutil.copytree(material_directory, args.out.parent / material_directory.name, dirs_exist_ok=True)
        staged.replace(args.out)

    counts = {f"LOD{index}": triangles(lod) for index, lod in enumerate(lods)}
    summary = {"asset": args.asset_name, "output": str(args.out), "triangles": counts,
               "dimensions_m": [round(value, 6) for value in dimensions],
               "collision": collision.name if collision else None,
               "collision_triangles": triangles(collision) if collision else 0,
               "texture_size": args.texture_size, "seconds": round(time.perf_counter() - started, 3)}
    print("[FACTORY_OK]", json.dumps(summary, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
