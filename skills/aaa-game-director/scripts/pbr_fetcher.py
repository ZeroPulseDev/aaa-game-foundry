"""Resolve and cache CC0 textures and HDRIs from Poly Haven."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


API = "https://api.polyhaven.com"
USER_AGENT = "AAAGameFoundry/1.0"
RESOLUTIONS = ("1k", "2k", "4k")
BOX_UV = "FoundryMetricBox"
TEXTURES = {"diffuse": "diff", "roughness": "rough", "normal_gl": "nor_gl",
            "normal_dx": "nor_dx", "displacement": "disp", "metallic": "metal"}


def cache_root(cache=None):
    return Path(cache if cache is not None else os.environ.get("FOUNDRY_PBR_CACHE", ".cache/pbr")).resolve()


def identifier(asset_id):
    if not isinstance(asset_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,127}", asset_id):
        raise ValueError("use a valid Poly Haven asset ID")
    return asset_id


def request(url):
    return urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=30)


def cached_json(endpoint, path, refresh=False):
    if path.is_file() and not refresh and time.time() - path.stat().st_mtime < 86400:
        return json.loads(path.read_text(encoding="utf-8"))
    try:
        with request(API + endpoint) as response:
            result = json.load(response)
    except OSError:
        if path.is_file() and not refresh:
            return json.loads(path.read_text(encoding="utf-8"))
        raise
    if not isinstance(result, dict) or not result:
        raise ValueError(f"unexpected response for {endpoint}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(result, stream, sort_keys=True)
            stream.close()
            temporary.replace(path)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)
    return result


def catalog(kind="textures", cache=None, refresh=False):
    if kind not in ("textures", "hdris"):
        raise ValueError("kind must be textures or hdris")
    return cached_json("/assets?" + urlencode({"type": kind}), cache_root(cache) / f"{kind}.json", refresh)


def metadata(asset_id, cache=None, refresh=False):
    asset_id = identifier(asset_id)
    return cached_json(f"/files/{asset_id}", cache_root(cache) / asset_id / "files.json", refresh)


def download(file, target):
    url = file["url"]
    source = urlsplit(url)
    if source.scheme != "https" or source.hostname not in ("dl.polyhaven.org", "cdn.polyhaven.com", "dl.polyhaven.com"):
        raise ValueError(f"unexpected Poly Haven download host in {url}")
    size = int(file["size"])
    if target.is_file() and target.stat().st_size == size:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as destination:
        temporary = Path(destination.name)
        try:
            checksum = hashlib.md5(usedforsecurity=False)
            with request(url) as response:
                while chunk := response.read(1024 * 1024):
                    checksum.update(chunk)
                    destination.write(chunk)
                    if destination.tell() > size:
                        raise ValueError(f"download exceeds declared size for {target.name}")
            if destination.tell() != size or (file.get("md5") and checksum.hexdigest() != file["md5"]):
                raise ValueError(f"size or checksum mismatch for {target.name}")
            destination.close()
            temporary.replace(target)
        finally:
            destination.close()
            temporary.unlink(missing_ok=True)
    return target


def fetch(asset_id, res="2k", kind="textures", cache=None):
    if res not in RESOLUTIONS:
        raise ValueError(f"resolution must be one of {', '.join(RESOLUTIONS)}")
    if kind not in ("textures", "hdris"):
        raise ValueError("kind must be textures or hdris")
    files = {name.casefold(): value for name, value in metadata(asset_id, cache).items()}
    for alias, short in (("diffuse", "diff"), ("displacement", "disp"), ("metallic", "metal")):
        if alias in files:
            files.setdefault(short, files[alias])
    folder = cache_root(cache) / asset_id / res
    channels = TEXTURES if kind == "textures" else {"hdri": "hdri"}
    matched = {}
    for name, key in channels.items():
        variants = files.get(key, {}).get(res, {})
        if name == "hdri":
            formats = ("hdr", "exr")
        elif name == "diffuse":
            formats = ("jpg", "png", "exr")
        else:
            formats = ("exr", "png", "jpg")
        for extension in formats:
            if extension in variants:
                matched[name] = (variants[extension], folder / f"{name}.{extension}")
                break
    if kind == "hdris" and "hdri" not in matched:
        raise ValueError(f"{asset_id} has no {res} HDRI")
    if kind == "textures" and not ({"diffuse", "roughness"} <= matched.keys()
                                    and {"normal_gl", "normal_dx"} & matched.keys()):
        raise ValueError(f"{asset_id} has no complete {res} PBR set")
    return {name: download(file, target) for name, (file, target) in matched.items()}


def prepare_box_uv(obj, repeat_m):
    """Project faces onto their dominant axis with a consistent outward tangent basis."""
    import bpy

    bpy.context.view_layer.update()
    mesh = obj.data
    uv = mesh.uv_layers.get(BOX_UV) or mesh.uv_layers.new(name=BOX_UV)
    matrix = obj.matrix_world
    normals = matrix.to_3x3().inverted_safe().transposed()
    for face in mesh.polygons:
        normal = normals @ face.normal
        axis = max(range(3), key=lambda index: abs(normal[index]))
        sign = 1 if normal[axis] >= 0 else -1
        for index in face.loop_indices:
            x, y, z = matrix @ mesh.vertices[mesh.loops[index].vertex_index].co
            if axis == 0:
                u, v = sign * y, z
            elif axis == 1:
                u, v = -sign * x, z
            else:
                u, v = x, sign * y
            uv.uv[index].vector = u / repeat_m, v / repeat_m
    return uv.name


def apply_pbr_material(obj, asset_id, res="2k", real_world_scale_m=2.0, *,
                       mapping="BOX", normal_strength=1.0, displacement_m=0.0, uv_repeat=None):
    """Assign an opaque Principled PBR material. Displacement adds shader relief in meters."""
    import bpy

    if obj.type != "MESH" or mapping not in ("BOX", "UV"):
        raise ValueError("expected a mesh and BOX or UV mapping")
    if not all(math.isfinite(v) for v in (real_world_scale_m, normal_strength, displacement_m)):
        raise ValueError("material settings must be finite")
    if real_world_scale_m <= 0 or normal_strength < 0 or displacement_m < 0:
        raise ValueError("scale must be positive and strengths must be nonnegative")
    bpy.context.view_layer.update()
    if mapping == "UV":
        if not obj.data.uv_layers:
            raise ValueError("UV mapping requires a UV layer")
        repeats = uv_repeat if uv_repeat is not None else (max(obj.dimensions) / real_world_scale_m,) * 2
        if len(repeats) != 2 or any(not math.isfinite(v) or v <= 0 for v in repeats):
            raise ValueError("uv_repeat requires two positive repeat counts")
    res = os.environ.get("FOUNDRY_TEXTURE_RES", res)
    files = fetch(asset_id, res)
    if obj.data.users > 1:
        obj.data = obj.data.copy()
    material = bpy.data.materials.new(f"{asset_id}_{res}")
    material.use_nodes = True
    nodes = material.node_tree.nodes
    connect = material.node_tree.links.new
    shader = nodes.get("Principled BSDF")
    output = nodes.get("Material Output")
    scale = nodes.new("ShaderNodeVectorMath")
    uv = nodes.new("ShaderNodeUVMap")
    if mapping == "BOX":
        uv.uv_map = prepare_box_uv(obj, real_world_scale_m)
        repeats = (1, 1)
    else:
        uv.uv_map = obj.data.uv_layers.active.name
    scale.operation = "MULTIPLY"
    scale.inputs[1].default_value = (*repeats, 1)
    connect(uv.outputs["UV"], scale.inputs[0])

    def texture(channel):
        node = nodes.new("ShaderNodeTexImage")
        node.label = channel
        node.image = bpy.data.images.load(str(files[channel]), check_existing=True)
        node.image.colorspace_settings.name = "sRGB" if channel == "diffuse" else "Non-Color"
        connect(scale.outputs["Vector"], node.inputs["Vector"])
        return node.outputs["Color"]

    connect(texture("diffuse"), shader.inputs["Base Color"])
    connect(texture("roughness"), shader.inputs["Roughness"])
    if "metallic" in files:
        connect(texture("metallic"), shader.inputs["Metallic"])
    normal_channel = "normal_gl" if "normal_gl" in files else "normal_dx"
    signal = texture(normal_channel)
    if normal_channel == "normal_dx":
        separate = nodes.new("ShaderNodeSeparateColor")
        combine = nodes.new("ShaderNodeCombineColor")
        inverse = nodes.new("ShaderNodeMath")
        inverse.operation = "SUBTRACT"
        inverse.inputs[0].default_value = 1
        connect(signal, separate.inputs["Color"])
        connect(separate.outputs["Green"], inverse.inputs[1])
        connect(inverse.outputs[0], combine.inputs["Green"])
        for component in ("Red", "Blue"):
            connect(separate.outputs[component], combine.inputs[component])
        signal = combine.outputs["Color"]
    normal = nodes.new("ShaderNodeNormalMap")
    normal.inputs["Strength"].default_value = normal_strength
    normal.uv_map = uv.uv_map
    connect(signal, normal.inputs["Color"])
    connect(normal.outputs["Normal"], shader.inputs["Normal"])
    if displacement_m and "displacement" in files:
        height = texture("displacement")
        displacement = nodes.new("ShaderNodeDisplacement")
        displacement.inputs["Scale"].default_value = displacement_m
        connect(height, displacement.inputs["Height"])
        connect(displacement.outputs["Displacement"], output.inputs["Displacement"])
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Distance"].default_value = displacement_m
        connect(height, bump.inputs["Height"])
        connect(normal.outputs["Normal"], bump.inputs["Normal"])
        connect(bump.outputs[0], shader.inputs["Normal"])
    material["polyhaven_asset"] = asset_id
    material["polyhaven_resolution"] = res
    obj.data.materials.clear()
    obj.data.materials.append(material)
    for face in obj.data.polygons:
        face.material_index = 0
    return material


def apply_hdri(filepath, strength=1.0):
    """Set the Blender scene environment from a cached HDR/EXR file."""
    import bpy

    if not math.isfinite(strength) or strength < 0:
        raise ValueError("HDRI strength must be finite and nonnegative")
    world = bpy.data.worlds.new("Foundry HDRI")
    world.use_nodes = True
    tree = world.node_tree
    environment = tree.nodes.new("ShaderNodeTexEnvironment")
    environment.image = bpy.data.images.load(str(Path(filepath).resolve()), check_existing=True)
    background = tree.nodes.get("Background")
    tree.links.new(environment.outputs["Color"], background.inputs["Color"])
    background.inputs["Strength"].default_value = strength
    bpy.context.scene.world = world
    return world


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    listing = sub.add_parser("list")
    listing.add_argument("--kind", choices=("textures", "hdris"), default="textures")
    listing.add_argument("--query", default="")
    listing.add_argument("--limit", type=int, choices=range(1, 51), default=8, metavar="1-50")
    listing.add_argument("--refresh", action="store_true")
    info = sub.add_parser("metadata")
    info.add_argument("asset_id")
    info.add_argument("--refresh", action="store_true")
    get = sub.add_parser("fetch")
    get.add_argument("asset_id")
    get.add_argument("--res", choices=RESOLUTIONS, default="2k")
    get.add_argument("--kind", choices=("textures", "hdris"), default="textures")
    args = parser.parse_args()
    try:
        if args.action == "metadata":
            result = metadata(args.asset_id, args.cache, args.refresh)
        elif args.action == "fetch":
            result = fetch(args.asset_id, args.res, args.kind, args.cache)
        else:
            assets = catalog(args.kind, args.cache, args.refresh)
            matches = ({"id": key, "name": item.get("name", key)} for key, item in sorted(assets.items())
                       if args.query.casefold() in f"{key} {item.get('name', '')}".casefold())
            from itertools import islice
            result = list(islice(matches, args.limit))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"[PBR_ERROR] {error}\n")
    print(json.dumps(result, default=str, sort_keys=True))


if __name__ == "__main__":
    main()
