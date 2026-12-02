"""Render a 72-frame 360-degree dark-studio AgX turntable showcase video (.mp4)."""

import argparse
import json
import math
from pathlib import Path
import re
import runpy
import sys
import time

import bpy
from mathutils import Vector


FBX_CHANNELS = {
    "base_color": "Base Color",
    "roughness": "Roughness",
    "metallic": "Metallic",
    "normal": "Normal",
    "emission": "Emission Color",
}


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="input .glb, .fbx, or .blend asset")
    parser.add_argument("--out", required=True, type=Path, help="output .mp4 showcase video")
    parser.add_argument("--frames", type=int, default=72, help="frames per 360-degree loop (default: 72)")
    parser.add_argument("--fps", type=int, default=24, help="output frame rate (default: 24)")
    parser.add_argument("--width", type=int, default=1080, help="video width in pixels (default: 1080)")
    parser.add_argument("--height", type=int, default=1080, help="video height in pixels (default: 1080)")
    parser.add_argument("--engine", choices=("eevee", "cycles"),
                        help="render engine (defaults to Cycles for transmissive assets, else EEVEE)")
    parser.add_argument("--samples", type=int, default=32, help="Cycles/EEVEE sample count (default: 32)")
    parser.add_argument("--hdri", type=Path, help="optional cached Poly Haven HDR/EXR environment")
    parser.add_argument("--hdri-strength", type=float, default=0.35)
    parser.add_argument("--elevation", type=float, default=22.0, help="camera elevation in degrees (default: 22)")
    parser.add_argument("--lens", type=float, default=50.0, help="camera focal length in mm (default: 50)")
    parser.add_argument("--start-angle", type=float, default=-35.0,
                        help="starting azimuth angle in degrees (default: -35)")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    args.input = args.input.resolve()
    args.out = args.out.resolve()
    if not args.input.is_file() or args.input.suffix.lower() not in (".glb", ".gltf", ".fbx", ".blend"):
        parser.error("--input must point to an existing .glb, .gltf, .fbx, or .blend file")
    if args.out.suffix.lower() != ".mp4":
        parser.error("--out must end in .mp4")
    if args.frames < 1 or args.fps < 1:
        parser.error("--frames and --fps must be positive")
    if not (256 <= args.width <= 3840 and 256 <= args.height <= 2160):
        parser.error("resolution must be between 256x256 and 3840x2160")
    if args.width % 2 != 0 or args.height % 2 != 0:
        parser.error("H.264 MP4 output requires even --width and --height")
    if args.samples < 1:
        parser.error("--samples must be positive")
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
        return
    channels = json.loads(index.read_text(encoding="utf-8"))
    if not {"base_color", "roughness", "metallic"}.issubset(channels):
        return
    material = bpy.data.materials.new("Turntable Factory Atlas")
    material.use_nodes = True
    tree = material.node_tree
    shader = tree.nodes.get("Principled BSDF")
    for channel, filename in channels.items():
        if channel not in FBX_CHANNELS or filename != f"{channel}.png":
            continue
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(str(directory / filename), check_existing=False)
        node.image.colorspace_settings.name = "sRGB" if channel in ("base_color", "emission") else "Non-Color"
        signal = node.outputs["Color"]
        if channel == "normal":
            normal = tree.nodes.new("ShaderNodeNormalMap")
            tree.links.new(signal, normal.inputs["Color"])
            signal = normal.outputs["Normal"]
        elif channel == "emission":
            shader.inputs["Emission Strength"].default_value = 1.0
        tree.links.new(signal, shader.inputs[FBX_CHANNELS[channel]])
    for obj in objects:
        obj.data.materials.clear()
        obj.data.materials.append(material)
        for polygon in obj.data.polygons:
            polygon.material_index = 0


def load_asset(input_path):
    suffix = input_path.suffix.lower()
    if suffix == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(input_path))
        # Remove any existing cameras or lights from the source .blend so studio lighting is clean
        for obj in list(bpy.context.scene.objects):
            if obj.type in ("CAMERA", "LIGHT"):
                bpy.data.objects.remove(obj, do_unlink=True)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.scene.unit_settings.system = "METRIC"
        if suffix == ".fbx":
            result = bpy.ops.import_scene.fbx(filepath=str(input_path), use_custom_props=True)
        else:
            result = bpy.ops.import_scene.gltf(filepath=str(input_path))
        if "FINISHED" not in result:
            raise RuntimeError(f"failed to import {input_path}")

    objects = [obj for obj in bpy.context.scene.objects if obj.type == "MESH" and not obj.get("foundry_helper")]
    collisions = [obj for obj in objects if obj.name.startswith("UCX_") or obj.get("foundry_collision")]
    lods = {}
    for obj in objects:
        if obj not in collisions:
            lods.setdefault(imported_lod(obj), []).append(obj)
    visible = lods.get(0, lods.get(None, []))
    if not visible:
        raise ValueError("no visible LOD0 mesh found in asset")
    if suffix == ".fbx":
        apply_fbx_atlas(input_path, visible)
    for obj in bpy.context.scene.objects:
        if obj.type == "MESH":
            obj.hide_render = obj not in visible
            obj.hide_viewport = obj not in visible

    bpy.context.view_layer.update()
    corners = [obj.matrix_world @ Vector(corner) for obj in visible for corner in obj.bound_box]
    low = Vector(tuple(min(point[axis] for point in corners) for axis in range(3)))
    high = Vector(tuple(max(point[axis] for point in corners) for axis in range(3)))
    if any(not math.isfinite(value) for value in (*low, *high)) or (high - low).length < 0.001:
        raise ValueError("asset has empty or nonfinite bounds")
    return visible, low, high


def has_transmissive_materials(objects):
    materials = {mat for obj in objects for mat in obj.data.materials if mat and mat.node_tree}
    return any(
        node.type == "BSDF_PRINCIPLED" and (
            node.inputs["Transmission Weight"].is_linked or node.inputs["Transmission Weight"].default_value > 0
        )
        for mat in materials for node in mat.node_tree.nodes
    )


def add_studio_light(name, kind, offset, energy, color, size, center, span):
    data = bpy.data.lights.new(name, kind)
    data.energy = energy
    data.color = color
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


def build_reflective_floor(center, low_z, span):
    bpy.ops.mesh.primitive_plane_add(size=120 * span, location=(center.x, center.y, low_z))
    floor = bpy.context.object
    floor.name = "Turntable Dark Studio Floor"
    mat = bpy.data.materials.new("Dark Studio Reflective Floor")
    mat.use_nodes = True
    tree = mat.node_tree
    nodes = tree.nodes
    link = tree.links.new
    shader = nodes.get("Principled BSDF")

    # Dark charcoal cyclorama with subtle glossy floor reflections and AO contact darkening
    ao = nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 16
    ao.inputs["Distance"].default_value = span * 0.12
    shade = nodes.new("ShaderNodeMixRGB")
    shade.inputs[1].default_value = (0.0025, 0.0032, 0.0045, 1.0)
    shade.inputs[2].default_value = (0.010, 0.013, 0.018, 1.0)
    link(ao.outputs["AO"], shade.inputs[0])
    link(shade.outputs["Color"], shader.inputs["Base Color"])

    geom = nodes.new("ShaderNodeNewGeometry")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = max(0.3, 2.2 / max(span, 0.2))
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.65
    link(geom.outputs["Position"], noise.inputs["Vector"])

    # Subtle polished concrete/studio-slate reflection range (0.20..0.34 roughness)
    rough_map = nodes.new("ShaderNodeMapRange")
    rough_map.clamp = True
    rough_map.inputs["From Min"].default_value = 0.25
    rough_map.inputs["From Max"].default_value = 0.78
    rough_map.inputs["To Min"].default_value = 0.20
    rough_map.inputs["To Max"].default_value = 0.36
    link(noise.outputs["Fac"], rough_map.inputs["Value"])
    link(rough_map.outputs["Result"], shader.inputs["Roughness"])

    if "Specular IOR Level" in shader.inputs:
        shader.inputs["Specular IOR Level"].default_value = 0.58
    if "Coat Weight" in shader.inputs:
        shader.inputs["Coat Weight"].default_value = 0.18
        shader.inputs["Coat Roughness"].default_value = 0.22

    floor.data.materials.append(mat)
    return floor


def setup_dark_studio(center, low, high, args, engine):
    scene = bpy.context.scene
    size = high - low
    span = max(size)

    if args.hdri:
        pbr_mod = runpy.run_path(str(Path(__file__).with_name("pbr_fetcher.py")))
        world = pbr_mod["apply_hdri"](args.hdri, args.hdri_strength)
    else:
        world = bpy.data.worlds.new("Turntable Dark Studio")
        world.use_nodes = True
        bg = world.node_tree.nodes.get("Background")
        bg.inputs["Color"].default_value = (0.014, 0.018, 0.026, 1.0)
        bg.inputs["Strength"].default_value = 0.28
        scene.world = world

    build_reflective_floor(center, low.z, span)

    # Dramatic raking key light (warm 32-degree angle to carve relief & weathering normal maps)
    key_horiz = Vector((-0.68, -0.73, 0.0)).normalized()
    key_elev = math.radians(32.0)
    key_dir = key_horiz * math.cos(key_elev) + Vector((0.0, 0.0, math.sin(key_elev)))
    add_studio_light("Warm Raking Key", "SUN", key_dir, 4.2, (1.0, 0.78, 0.56), math.radians(5.5), center, span)

    # Cool rim light to separate dark silhouettes against the charcoal studio backdrop
    add_studio_light("Cool Rim", "AREA", (1.65, 1.45, 1.75), 195 * span * span, (0.38, 0.62, 1.0), 1.25, center, span)
    # Soft front-side specular reflection card
    add_studio_light("Studio Reflection Strip", "AREA", (-1.45, -1.75, 0.85), 42 * span * span,
                     (0.86, 0.91, 1.0), 1.65, center, span)
    # Subtle cool bounce fill so deep crevices stay readable without washing out AO
    add_studio_light("Cool Bounce Fill", "AREA", (1.95, -0.95, 0.65), 34 * span * span,
                     (0.48, 0.66, 0.96), 2.20, center, span)

    # Camera + 360-degree turntable orbit rig
    target = Vector((center.x, center.y, low.z + size.z * 0.48))
    rig = bpy.data.objects.new("Turntable Orbit Rig", None)
    rig.location = target
    scene.collection.objects.link(rig)

    cam_data = bpy.data.cameras.new("Turntable Showcase Camera")
    cam_data.type = "PERSP"
    cam_data.lens = args.lens
    cam_data.sensor_width = 36.0
    cam_data.clip_start = max(0.01, span * 0.005)
    cam_data.clip_end = max(100.0, span * 100.0)
    cam = bpy.data.objects.new("Turntable Showcase Camera", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam

    # Frame bounding sphere comfortably within camera FOV (vertical and horizontal)
    radius = (high - low).length * 0.5
    aspect = args.width / args.height
    sensor_h = cam_data.sensor_width / max(aspect, 1e-3)
    min_fov = 2.0 * math.atan(min(cam_data.sensor_width, sensor_h) / (2.0 * cam_data.lens))
    distance = (radius / math.sin(min_fov * 0.5)) * 1.18

    elev_rad = math.radians(args.elevation)
    cam_local = Vector((0.0, -distance * math.cos(elev_rad), distance * math.sin(elev_rad)))
    cam.parent = rig
    cam.location = cam_local
    cam.rotation_euler = (-cam_local).to_track_quat("-Z", "Y").to_euler()

    # Keyframe exact per-frame 360-degree linear loop (frames 1..N cover 0..360*(N-1)/N degrees)
    start_rad = math.radians(args.start_angle)
    scene.frame_start = 1
    scene.frame_end = args.frames
    for frame in range(1, args.frames + 1):
        angle = start_rad + math.tau * (frame - 1) / args.frames
        rig.rotation_euler = (0.0, 0.0, angle)
        rig.keyframe_insert(data_path="rotation_euler", index=2, frame=frame)

    # Render engine, AgX tone mapping, denoising, and built-in FFmpeg MP4 output
    scene.render.engine = "BLENDER_EEVEE" if engine == "eevee" else "CYCLES"
    if engine == "cycles":
        scene.cycles.device = "CPU"
        scene.cycles.samples = args.samples
        scene.cycles.use_denoising = True
    else:
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = args.samples
        if hasattr(scene.eevee, "use_raytracing"):
            scene.eevee.use_raytracing = True
        if hasattr(scene.eevee, "use_fast_gi"):
            scene.eevee.use_fast_gi = True
        if hasattr(scene.eevee, "fast_gi_method"):
            scene.eevee.fast_gi_method = "AMBIENT_OCCLUSION_ONLY"
        if hasattr(scene.eevee, "fast_gi_distance"):
            scene.eevee.fast_gi_distance = span * 0.09
        if hasattr(scene.eevee, "ray_tracing_options") and hasattr(scene.eevee.ray_tracing_options, "use_denoise"):
            scene.eevee.ray_tracing_options.use_denoise = True

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.fps = args.fps
    scene.render.fps_base = 1.0

    img = scene.render.image_settings
    if hasattr(img, "media_type"):
        img.media_type = "VIDEO"
    img.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.ffmpeg.ffmpeg_preset = "GOOD"
    scene.render.ffmpeg.gopsize = max(12, args.fps // 2)
    scene.render.ffmpeg.audio_codec = "NONE"
    scene.render.use_file_extension = False
    scene.render.filepath = str(args.out)


def main():
    args = arguments()
    started = time.perf_counter()
    visible, low, high = load_asset(args.input)
    engine = args.engine or ("cycles" if has_transmissive_materials(visible) else "eevee")
    center = (low + high) / 2.0
    size = high - low

    args.out.parent.mkdir(parents=True, exist_ok=True)
    setup_dark_studio(center, low, high, args, engine)
    status = bpy.ops.render.render(animation=True)
    if "FINISHED" not in status or not args.out.is_file() or not args.out.stat().st_size:
        raise RuntimeError(f"turntable render failed for {args.out}")

    summary = {
        "input": str(args.input),
        "output": str(args.out),
        "frames": args.frames,
        "fps": args.fps,
        "resolution": [args.width, args.height],
        "engine": engine,
        "samples": args.samples,
        "dimensions_m": [round(v, 4) for v in size],
        "bytes": args.out.stat().st_size,
        "seconds": round(time.perf_counter() - started, 3),
    }
    print("[TURNTABLE_OK]", json.dumps(summary, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
