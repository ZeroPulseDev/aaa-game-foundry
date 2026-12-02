"""Render the exported asset itself into an AgX diagnostic contact sheet."""

import argparse
from array import array
from itertools import product
import json
import math
from pathlib import Path
import re
import runpy
import sys
import tempfile
import time

import bmesh
import bpy
from mathutils import Vector


VIEWS = (
    ("HERO  /  PBR", (5, -7, 4.1)),
    ("SIDE  /  Z = 0", (0, -1, 0)),
    ("TOP  /  FOOTPRINT", (0, 0, 1)),
    ("WIREFRAME  /  LOD0", (5, -7, 4.1)),
)
FBX_CHANNELS = {
    "base_color": "Base Color", "roughness": "Roughness", "metallic": "Metallic",
    "normal": "Normal", "emission": "Emission Color",
}


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="single FBX or GLB asset for a 4-view diagnostic sheet")
    source.add_argument(
        "--batch",
        nargs="+",
        type=Path,
        help="1-4 FBX or GLB props stitched into a single 2x2 low-token QA sheet (default 1024x1024)",
    )
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--size", type=int, default=None, help="pixels per square panel (default 640 single, 512 batch)")
    parser.add_argument("--engine", choices=("eevee", "cycles"), help="defaults to Cycles for transmissive assets")
    parser.add_argument("--hdri", type=Path, help="optional cached Poly Haven HDR or EXR environment")
    parser.add_argument("--hdri-strength", type=float, default=0.4)
    parser.add_argument("--expected-lods", type=int, choices=(1, 2, 3))
    parser.add_argument("--require-collision", action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    args.out = args.out.resolve()
    if args.batch:
        args.batch = [path.resolve() for path in args.batch]
        if not 1 <= len(args.batch) <= 4:
            parser.error("--batch accepts between 1 and 4 FBX or GLB files")
        for path in args.batch:
            if not path.is_file() or path.suffix.lower() not in (".fbx", ".glb"):
                parser.error(f"--batch item must be a readable FBX or GLB file: {path}")
        if args.size is None:
            args.size = 512
    else:
        args.input = args.input.resolve()
        if not args.input.is_file() or args.input.suffix.lower() not in (".fbx", ".glb"):
            parser.error("--input must be a readable FBX or GLB file")
        if args.size is None:
            args.size = 640
    if args.out.suffix.lower() != ".png" or not 256 <= args.size <= 1600:
        parser.error("use a PNG output and a panel size between 256 and 1600")
    if args.hdri and (not args.hdri.is_file() or args.hdri.suffix.lower() not in (".hdr", ".exr")):
        parser.error("--hdri must point to an HDR or EXR file")
    if not math.isfinite(args.hdri_strength) or args.hdri_strength < 0:
        parser.error("--hdri-strength must be finite and nonnegative")
    return args


def imported_lod(obj):
    if "foundry_lod" in obj:
        return int(obj["foundry_lod"])
    match = re.search(r"_LOD(\d+)(?:\.\d+)?$", obj.name, re.IGNORECASE)
    return int(match.group(1)) if match else None


def apply_fbx_atlas(input_path, objects):
    name = re.sub(r"_LOD0(?:\.\d+)?$", "", objects[0].name, flags=re.IGNORECASE)
    directory = input_path.parent / f"{name}_pbr"
    index = directory / "materials.json"
    if not index.is_file():
        if any("foundry_lod" in obj for obj in objects) or directory.exists():
            raise ValueError(f"missing factory material atlas {index}")
        return
    channels = json.loads(index.read_text(encoding="utf-8"))
    if not {"base_color", "roughness", "metallic"}.issubset(channels):
        raise ValueError(f"incomplete atlas {index}")
    material = bpy.data.materials.new("Factory atlas")
    material.use_nodes = True
    tree = material.node_tree
    shader = tree.nodes.get("Principled BSDF")
    for channel, filename in channels.items():
        if channel not in FBX_CHANNELS or filename != f"{channel}.png":
            raise ValueError(f"invalid channel in {index}: {channel}")
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(str(directory / filename), check_existing=False)
        node.image.colorspace_settings.name = "sRGB" if channel in ("base_color", "emission") else "Non-Color"
        signal = node.outputs["Color"]
        if channel == "normal":
            normal = tree.nodes.new("ShaderNodeNormalMap")
            tree.links.new(signal, normal.inputs["Color"])
            signal = normal.outputs["Normal"]
        elif channel == "emission":
            shader.inputs["Emission Strength"].default_value = 1
        tree.links.new(signal, shader.inputs[FBX_CHANNELS[channel]])
    for obj in objects:
        obj.data.materials.clear()
        obj.data.materials.append(material)
        for polygon in obj.data.polygons:
            polygon.material_index = 0


def load_asset(input_path, expected_lods=None, require_collision=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    if input_path.suffix.lower() == ".fbx":
        result = bpy.ops.import_scene.fbx(filepath=str(input_path), use_custom_props=True)
    else:
        result = bpy.ops.import_scene.gltf(filepath=str(input_path))
    if "FINISHED" not in result:
        raise RuntimeError(f"import failed for {input_path}")
    objects = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    collisions = [obj for obj in objects if obj.name.startswith("UCX_") or obj.get("foundry_collision")]
    lods = {}
    for obj in objects:
        if obj not in collisions:
            lods.setdefault(imported_lod(obj), []).append(obj)
    visible = lods.get(0, lods.get(None, []))
    if not visible:
        raise ValueError(f"no visible LOD0 mesh found in {input_path.name}")
    if expected_lods is not None and set(lods) != set(range(expected_lods)):
        raise ValueError(f"expected LOD0–LOD{expected_lods - 1}, imported {list(lods)} in {input_path.name}")
    if require_collision and not collisions:
        raise ValueError(f"the convex collision mesh is missing in {input_path.name}")
    if input_path.suffix.lower() == ".fbx":
        apply_fbx_atlas(input_path, visible)
    for obj in objects:
        obj.hide_render = obj not in visible
    bpy.context.view_layer.update()
    coordinates = [obj.matrix_world @ Vector(corner) for obj in visible for corner in obj.bound_box]
    low = Vector(tuple(min(point[axis] for point in coordinates) for axis in range(3)))
    high = Vector(tuple(max(point[axis] for point in coordinates) for axis in range(3)))
    if any(not math.isfinite(value) for value in (*low, *high)) or (high - low).length < 0.001:
        raise ValueError("asset has empty or nonfinite bounds")
    counts = {}
    for index, meshes in lods.items():
        for obj in meshes:
            obj.data.calc_loop_triangles()
        counts["untagged" if index is None else f"LOD{index}"] = sum(
            len(obj.data.loop_triangles) for obj in meshes
        )
    return visible, low, high, counts, len(collisions), 0 in lods


def transmissive_materials(objects):
    materials = {mat for obj in objects for mat in obj.data.materials if mat and mat.node_tree}
    return [mat for mat in materials if any(
        node.type == "BSDF_PRINCIPLED" and (
            node.inputs["Transmission Weight"].is_linked or node.inputs["Transmission Weight"].default_value > 0
        ) for node in mat.node_tree.nodes
    )]


def material(name, color, emission=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    shader = tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = 0.8
    if emission:
        shader.inputs["Emission Color"].default_value = (*color, 1)
        shader.inputs["Emission Strength"].default_value = 0.65
    return mat


def line(name, start, end, width, mat):
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = width
    curve.bevel_resolution = 0
    spline = curve.splines.new("POLY")
    spline.points.add(1)
    for vertex, point in zip(spline.points, (start, end)):
        vertex.co = (*point, 1)
    obj = bpy.data.objects.new(name, curve)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def studio_light(name, kind, offset, energy, color, size, center, span):
    data = bpy.data.lights.new(name, kind)
    data.energy, data.color = energy, color
    if kind == "SUN":
        data.angle = size
    else:
        data.shape = "DISK"
        data.size = size * span
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = center + Vector(offset) * span
    obj.rotation_euler = (center - obj.location).to_track_quat("-Z", "Y").to_euler()
    return obj


def studio(center, span, size, engine):
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE" if engine == "eevee" else "CYCLES"
    if engine == "cycles":
        scene.cycles.device = "CPU"
        scene.cycles.samples = 16
        scene.cycles.use_denoising = True
    scene.view_settings.view_transform = "AgX"
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    diagnostic_world = bpy.data.worlds.new("Orthographic studio")
    diagnostic_world.use_nodes = True
    world = diagnostic_world.node_tree.nodes.get("Background")
    world.inputs["Color"].default_value = (0.20, 0.25, 0.33, 1)
    world.inputs["Strength"].default_value = 0.32

    bpy.ops.mesh.primitive_plane_add(size=200 * span, location=(center.x, center.y, 0))
    floor = bpy.context.object
    floor.name = "Z = 0 studio floor"
    diagnostic_floor = material("Diagnostic ground", (0.037, 0.051, 0.067))
    floor.data.materials.append(diagnostic_floor)
    diagnostic_lights = []
    for name, offset, power, color, extent in (
        ("Key", (3, -4, 6), 1550, (1.0, 0.86, 0.73), 3.4),
        ("Fill", (-4, -1, 3), 850, (0.66, 0.79, 1.0), 4.7),
        ("Rim", (1, 4, 5), 1800, (0.76, 0.86, 1.0), 3.0),
    ):
        diagnostic_lights.append(studio_light(name, "AREA", offset, power * span * span, color, extent, center, span))
    camera = bpy.data.objects.new("QA Camera", bpy.data.cameras.new("Orthographic QA"))
    scene.collection.objects.link(camera)
    camera.data.type = "ORTHO"
    camera.data.clip_start = max(0.0001, span * 0.001)
    camera.data.clip_end = 300 * span
    scene.camera = camera
    return floor, camera, diagnostic_world, diagnostic_floor, diagnostic_lights


def hero_studio(center, span, args):
    world = bpy.data.worlds.new("Hero dark studio")
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    background.inputs["Color"].default_value = (0.13, 0.18, 0.28, 1)
    background.inputs["Strength"].default_value = 0.15
    if args.hdri:
        load_pbr = runpy.run_path(str(Path(__file__).with_name("pbr_fetcher.py")))
        world = load_pbr["apply_hdri"](args.hdri, args.hdri_strength)

    floor = material("Hero charcoal cyclorama", (0.008, 0.011, 0.016))
    tree = floor.node_tree
    shader = tree.nodes.get("Principled BSDF")
    ao = tree.nodes.new("ShaderNodeAmbientOcclusion")
    ao.inputs["Distance"].default_value = span * 0.075
    ao.samples = 16
    shade = tree.nodes.new("ShaderNodeMixRGB")
    shade.inputs[1].default_value = (0.004, 0.005, 0.007, 1)
    shade.inputs[2].default_value = shader.inputs["Base Color"].default_value
    tree.links.new(ao.outputs["AO"], shade.inputs[0])
    tree.links.new(shade.outputs[0], shader.inputs["Base Color"])

    horizontal = Vector((-0.63, -0.77, 0)).normalized()
    elevation = math.radians(35)
    direction = horizontal * math.cos(elevation) + Vector((0, 0, math.sin(elevation)))
    lights = [studio_light("Warm raking key · 35°", "SUN", direction, 3.65, (1.0, 0.76, 0.52),
                           math.radians(7), center, span)]
    for name, offset, power, color, extent in (
        ("Cool rim", (1.7, 1.1, 2.0), 135, (0.36, 0.57, 1.0), 1.30),
        ("Soft glass reflection", (-1.2, -1.9, 0.65), 31, (0.85, 0.90, 1.0), 1.90),
        ("Blue bounce", (1.8, -0.85, 0.75), 43, (0.53, 0.70, 1.0), 2.30),
    ):
        lights.append(studio_light(name, "AREA", offset, power * span * span, color, extent, center, span))
    return world, floor, lights


def wire_models(objects, span):
    wire_material = material("Wire", (0.21, 0.68, 0.77), emission=True)
    surface_material = material("Wire backing", (0.02, 0.034, 0.047))
    models = []
    for source in objects:
        surface = source.copy()
        surface.data = source.data.copy()
        surface.data.materials.clear()
        surface.data.materials.append(surface_material)
        for face in surface.data.polygons:
            face.material_index = 0
        bpy.context.scene.collection.objects.link(surface)
        wire = surface.copy()
        wire.data = surface.data.copy()
        wire.data.materials.clear()
        wire.data.materials.append(wire_material)
        bpy.context.scene.collection.objects.link(wire)
        bm = bmesh.new()
        bm.from_mesh(wire.data)
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=span * 0.00001)
        bm.to_mesh(wire.data)
        bm.free()
        modifier = wire.modifiers.new("Visible edges", "WIREFRAME")
        modifier.thickness = span * 0.0011
        modifier.offset = 1
        modifier.use_boundary = True
        modifier.use_even_offset = False
        models.extend((surface, wire))
    return models


def title_objects(camera):
    text_material = material("Panel label", (0.60, 0.83, 0.91), emission=True)
    labels = []
    for name in ("Panel heading", "Panel metadata"):
        body = bpy.data.curves.new(name, "FONT")
        obj = bpy.data.objects.new(name, body)
        obj.parent = camera
        obj.data.materials.append(text_material)
        bpy.context.scene.collection.objects.link(obj)
        labels.append(obj)
    return labels


def frame(camera, angle, corners, center, span):
    direction = Vector(angle).normalized()
    # Preserve world +Y at the top of an exact top-down view.
    rotation = (-direction).to_track_quat("-Z", "Y") if direction.z < 0.99 else (0, 0, 0)
    if direction.z < 0.99:
        camera.rotation_euler = rotation.to_euler()
    else:
        camera.rotation_euler = rotation
    side = camera.rotation_euler.to_matrix() @ Vector((1, 0, 0))
    up = camera.rotation_euler.to_matrix() @ Vector((0, 1, 0))
    width = max(point.dot(side) for point in corners) - min(point.dot(side) for point in corners)
    height = max(point.dot(up) for point in corners) - min(point.dot(up) for point in corners)
    camera.data.ortho_scale = max(width, height, span * 0.2) * 1.34
    camera.location = center + direction * span * 6 + up * camera.data.ortho_scale * 0.025


def stitch(paths, output, panel_size):
    width = panel_size * 2
    components = 4
    sheet = bpy.data.images.new("2x2 visual QA", width=width, height=width, alpha=False)
    merged = array("f", [0.014, 0.018, 0.024, 1.0]) * (width * width)
    panel_stride = panel_size * components
    for index, path in enumerate(paths):
        if path is None:
            continue
        panel = bpy.data.images.load(str(path), check_existing=False)
        if tuple(panel.size) != (panel_size, panel_size):
            raise ValueError(f"unexpected panel dimensions in {path}")
        pixels = array("f", [0]) * (panel_stride * panel_size)
        panel.pixels.foreach_get(pixels)
        x = index % 2 * panel_size
        y = panel_size if index < 2 else 0
        for row in range(panel_size):
            source = row * panel_stride
            destination = ((y + row) * width + x) * components
            merged[destination:destination + panel_stride] = pixels[source:source + panel_stride]
        bpy.data.images.remove(panel)
    sheet.pixels.foreach_set(merged)
    sheet.file_format = "PNG"
    sheet.filepath_raw = str(output)
    sheet.save()


def render_batch(args):
    started = time.perf_counter()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    asset_summaries = []
    with tempfile.TemporaryDirectory(prefix=".qa-batch-", dir=args.out.parent) as temporary:
        scratch = Path(temporary)
        panels = []
        for index, prop_path in enumerate(args.batch):
            objects, low, high, counts, collisions, grounded = load_asset(
                prop_path, expected_lods=args.expected_lods, require_collision=args.require_collision
            )
            glass = transmissive_materials(objects)
            engine = args.engine or ("cycles" if glass else "eevee")
            if engine == "eevee":
                for mat in glass:
                    if hasattr(mat, "use_raytrace_refraction"):
                        mat.use_raytrace_refraction = True
            center = (low + high) / 2
            size = high - low
            span = max(size)
            if grounded and (abs(low.z) > 0.002 or abs(center.x) > 0.002 or abs(center.y) > 0.002):
                raise ValueError(
                    f"{prop_path.name}: exported pivot is outside ±0.002 m: bottom {low.z}, XY center {center.xy}"
                )

            floor, camera, _diag_world, _diag_floor, diagnostic_lights = studio(
                center, span, args.size, engine
            )
            hero_world, hero_floor, hero_lights = hero_studio(center, span, args)
            label, metadata = title_objects(camera)
            corners = [Vector(point) for point in product(*zip(low, high))]
            scene = bpy.context.scene
            scene.world = hero_world
            floor.data.materials[0] = hero_floor
            for light in hero_lights:
                light.hide_render = False
            for light in diagnostic_lights:
                light.hide_render = True
            if engine == "eevee":
                scene.eevee.use_raytracing = True
                scene.eevee.use_fast_gi = True
                scene.eevee.fast_gi_method = "AMBIENT_OCCLUSION_ONLY"
                scene.eevee.fast_gi_distance = span * 0.075
            else:
                scene.cycles.samples = 36

            frame(camera, VIEWS[0][1], corners, center, span)
            panel_extent = camera.data.ortho_scale
            extent = panel_extent * 0.45
            label.location = (-extent, extent * 0.93, -span * 0.16)
            label.data.size = panel_extent * 0.043
            label.data.body = prop_path.stem.upper()
            metadata.location = (-extent, -extent, -span * 0.16)
            metadata.data.size = panel_extent * 0.028
            lod0_tris = counts.get("LOD0", counts.get("untagged", 0))
            metadata.data.body = (
                f"{size.x:.2f}x{size.y:.2f}x{size.z:.2f} m   {lod0_tris:,} tris   Z={low.z:.3f}"
            )
            panel = scratch / f"batch_{index}.png"
            scene.render.filepath = str(panel)
            if "FINISHED" not in bpy.ops.render.render(write_still=True) or not panel.is_file():
                raise RuntimeError(f"batch render failed for {prop_path.name}")
            panels.append(panel)
            asset_summaries.append({
                "asset": prop_path.stem,
                "path": str(prop_path),
                "dimensions_m": [round(value, 6) for value in size],
                "ground_z_m": round(low.z, 6),
                "triangles": counts,
                "collision_objects": collisions,
                "engine": engine,
            })

        while len(panels) < 4:
            panels.append(None)
        stitched = scratch / "batch_contact.png"
        stitch(panels, stitched, args.size)
        stitched.replace(args.out)

    summary = {
        "output": str(args.out),
        "pixels": [args.size * 2] * 2,
        "count": len(asset_summaries),
        "assets": asset_summaries,
        "seconds": round(time.perf_counter() - started, 3),
    }
    print("[VISUAL_QA_BATCH_OK]", json.dumps(summary, sort_keys=True), flush=True)


def main():
    args = arguments()
    if args.batch:
        render_batch(args)
        return
    started = time.perf_counter()
    objects, low, high, counts, collisions, grounded = load_asset(
        args.input, expected_lods=args.expected_lods, require_collision=args.require_collision
    )
    glass = transmissive_materials(objects)
    engine = args.engine or ("cycles" if glass else "eevee")
    if engine == "eevee":
        for mat in glass:
            if hasattr(mat, "use_raytrace_refraction"):
                mat.use_raytrace_refraction = True
    center = (low + high) / 2
    size = high - low
    span = max(size)
    if grounded and (abs(low.z) > 0.002 or abs(center.x) > 0.002 or abs(center.y) > 0.002):
        raise ValueError(f"exported pivot is outside ±0.002 m: bottom {low.z}, XY center {center.xy}")

    floor, camera, diagnostic_world, diagnostic_floor, diagnostic_lights = studio(
        center, span, args.size, engine
    )
    hero_world, hero_floor, hero_lights = hero_studio(center, span, args)
    wire = wire_models(objects, span)
    label, metadata = title_objects(camera)
    guide = material("Measurement line", (0.12, 0.38, 0.46), emission=True)
    floor_line = line("Ground datum", (center.x - 1.5 * span, low.y - 0.08 * span, 0),
                      (center.x + 1.5 * span, low.y - 0.08 * span, 0), span * 0.002, guide)
    corners = [Vector(point) for point in product(*zip(low, high))]
    scene = bpy.context.scene
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".qa-", dir=args.out.parent) as temporary:
        scratch = Path(temporary)
        panels = []
        for index, (heading, direction) in enumerate(VIEWS):
            hero = index == 0
            scene.world = hero_world if hero else diagnostic_world
            floor.data.materials[0] = hero_floor if hero else diagnostic_floor
            for light in hero_lights:
                light.hide_render = not hero
            for light in diagnostic_lights:
                light.hide_render = hero
            if engine == "eevee":
                scene.eevee.use_raytracing = hero or bool(glass)
                scene.eevee.use_fast_gi = hero
                scene.eevee.fast_gi_method = "AMBIENT_OCCLUSION_ONLY"
                scene.eevee.fast_gi_distance = span * 0.075
            else:
                scene.cycles.samples = 48 if hero else 16
            frame(camera, direction, corners, center, span)
            panel_extent = camera.data.ortho_scale
            extent = panel_extent * 0.45
            label.location = (-extent, extent * 0.93, -span * 0.16)
            label.data.size = panel_extent * 0.043
            label.data.body = heading
            metadata.location = (-extent, -extent, -span * 0.16)
            metadata.data.size = panel_extent * 0.029
            metadata.data.body = (
                f"{args.input.stem}    {size.x:.3f} x {size.y:.3f} x {size.z:.3f} m"
                if index != 3 else f"{counts.get('LOD0', counts.get('untagged', 0)):,} triangles"
            )
            wireframe = index == 3
            for obj in objects:
                obj.hide_render = wireframe
            for obj in wire:
                obj.hide_render = not wireframe
            floor.hide_render = index == 1
            floor_line.hide_render = index != 1
            panel = scratch / f"panel_{index}.png"
            scene.render.filepath = str(panel)
            if "FINISHED" not in bpy.ops.render.render(write_still=True) or not panel.is_file():
                raise RuntimeError(f"render failed for view {heading}")
            panels.append(panel)
        stitched = scratch / "contact.png"
        stitch(panels, stitched, args.size)
        stitched.replace(args.out)

    summary = {"output": str(args.out), "pixels": [args.size * 2] * 2,
               "dimensions_m": [round(value, 6) for value in size],
               "ground_z_m": round(low.z, 6), "triangles": counts, "collision_objects": collisions,
               "engine": engine, "seconds": round(time.perf_counter() - started, 3)}
    print("[VISUAL_QA_OK]", json.dumps(summary, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
