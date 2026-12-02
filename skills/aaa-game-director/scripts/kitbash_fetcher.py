"""Search, download, and import CC0 photoscanned 3D models from Poly Haven."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


API = "https://api.polyhaven.com"
USER_AGENT = "AAAGameFoundry/1.0"
RESOLUTIONS = ("1k", "2k", "4k")
ALLOWED_HOSTS = ("dl.polyhaven.org", "cdn.polyhaven.com", "dl.polyhaven.com")


def cache_root(cache=None):
    return Path(cache if cache is not None else os.environ.get("FOUNDRY_MODEL_CACHE", ".cache/models")).resolve()


def identifier(asset_id):
    if not isinstance(asset_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,127}", asset_id):
        raise ValueError("use a valid Poly Haven model asset ID")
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


def catalog(cache=None, refresh=False):
    """Return the cached Poly Haven CC0 3D models catalog."""
    return cached_json("/assets?t=models", cache_root(cache) / "models.json", refresh)


def metadata(asset_id, cache=None, refresh=False):
    """Return the cached /files/<asset_id> manifest for a Poly Haven model."""
    asset_id = identifier(asset_id)
    return cached_json(f"/files/{asset_id}", cache_root(cache) / asset_id / "files.json", refresh)


def safe_relative_path(raw_path):
    """Validate an included relative path from the API against traversal."""
    posix = PurePosixPath(str(raw_path).replace("\\", "/"))
    if posix.is_absolute() or not posix.parts or any(part in ("", ".", "..") for part in posix.parts):
        raise ValueError(f"unsafe relative asset path: {raw_path}")
    return Path(*posix.parts)


def download(file_info, target):
    url = file_info["url"]
    source = urlsplit(url)
    if source.scheme != "https" or source.hostname not in ALLOWED_HOSTS:
        raise ValueError(f"unexpected Poly Haven download host in {url}")
    size = int(file_info["size"])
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
            if destination.tell() != size or (file_info.get("md5") and checksum.hexdigest() != file_info["md5"]):
                raise ValueError(f"size or checksum mismatch for {target.name}")
            destination.close()
            temporary.replace(target)
        finally:
            destination.close()
            temporary.unlink(missing_ok=True)
    return target


def search_models(query="", limit=5, cache=None, refresh=False):
    """Search CC0 Poly Haven 3D models by keyword across ID, name, categories, and tags."""
    assets = catalog(cache=cache, refresh=refresh)
    tokens = [tok for tok in re.split(r"[\s,_-]+", query.casefold().strip()) if tok]
    scored = []
    for asset_id, item in assets.items():
        name = str(item.get("name", asset_id))
        categories = [str(c) for c in item.get("categories", ())]
        tags = [str(t) for t in item.get("tags", ())]
        id_name = f"{asset_id} {name}".casefold()
        haystack = " ".join([id_name, *categories, *tags]).casefold()
        if not tokens:
            score = (0, asset_id)
        else:
            if not all(tok in haystack for tok in tokens):
                continue
            phrase = query.casefold().strip()
            exact_phrase = 0 if phrase in id_name else 1
            all_in_title = 0 if all(tok in id_name for tok in tokens) else 1
            title_hits = -sum(1 for tok in tokens if tok in id_name)
            downloads = -int(item.get("download_count", 0) or 0)
            score = (exact_phrase, all_in_title, title_hits, downloads, asset_id)
        raw_dims = item.get("dimensions")
        dims_m = ([round(float(v) / 1000.0, 3) for v in raw_dims]
                  if isinstance(raw_dims, (list, tuple)) and len(raw_dims) == 3 else None)
        scored.append((score, {
            "id": asset_id,
            "name": name,
            "categories": categories,
            "tags": tags[:8],
            "dimensions_m": dims_m,
        }))
    scored.sort(key=lambda pair: pair[0])
    return [entry for _, entry in scored[:limit]]


def _resolve_gltf_entry(files, res):
    gltf_root = files.get("gltf")
    if not isinstance(gltf_root, dict) or not gltf_root:
        raise ValueError("asset does not provide glTF/GLB downloads")
    order = [res] + [candidate for candidate in ("2k", "4k", "1k") if candidate != res]
    chosen_res = next((candidate for candidate in order if candidate in gltf_root), None)
    if chosen_res is None:
        raise ValueError(f"no supported glTF resolution found (requested {res})")
    formats = gltf_root[chosen_res]
    for fmt in ("glb", "gltf"):
        if fmt in formats and isinstance(formats[fmt], dict) and "url" in formats[fmt]:
            return chosen_res, fmt, formats[fmt]
    raise ValueError(f"no glb or gltf file entry found at resolution {chosen_res}")


def fetch_model(asset_id, res="2k", cache=None, refresh=False):
    """Download a Poly Haven CC0 model (.gltf/.glb + bin + textures) into .cache/models/<asset_id>/."""
    asset_id = identifier(asset_id)
    if res not in RESOLUTIONS:
        raise ValueError(f"resolution must be one of {', '.join(RESOLUTIONS)}")
    files = metadata(asset_id, cache=cache, refresh=refresh)
    chosen_res, fmt, entry = _resolve_gltf_entry(files, res)
    folder = cache_root(cache) / asset_id / chosen_res
    filename = Path(urlsplit(entry["url"]).path).name or f"{asset_id}_{chosen_res}.{fmt}"
    primary_target = folder / filename
    downloaded = {"model": download(entry, primary_target), "includes": []}
    for rel_path, inc_info in sorted((entry.get("include") or {}).items()):
        target = folder / safe_relative_path(rel_path)
        downloaded["includes"].append(download(inc_info, target))
    return {
        "id": asset_id,
        "resolution": chosen_res,
        "format": fmt,
        "cache_dir": str(folder),
        "model_path": str(downloaded["model"]),
        "include_paths": [str(path) for path in downloaded["includes"]],
        "file_count": 1 + len(downloaded["includes"]),
    }


def _normalize_vec3(value, default):
    if value is None:
        return default
    if isinstance(value, (int, float)):
        v = float(value)
        return (v, v, v)
    seq = tuple(float(v) for v in value)
    if len(seq) != 3 or any(not math.isfinite(v) for v in seq):
        raise ValueError("expected a finite 3-component vector")
    return seq


def _clean_imported_material(material, uv_name=None):
    """Ensure imported glTF materials stay compatible with blender_factory.py baking."""
    if not material or not material.use_nodes or material.node_tree is None:
        return
    tree = material.node_tree
    shader = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if shader is None:
        return
    for name, default in (("Coat Weight", 0.0), ("Sheen Weight", 0.0),
                          ("Subsurface Weight", 0.0), ("Anisotropic IOR Level", 0.0)):
        socket = shader.inputs.get(name)
        if socket and not socket.is_linked:
            socket.default_value = default
    # Pin image textures and normal maps explicitly to the imported glTF UV layer so
    # blender_factory.py's FoundryAtlas UV layer does not hijack texture sampling during baking.
    if uv_name:
        uv_node = next((n for n in tree.nodes if n.type == "UVMAP" and n.uv_map == uv_name), None)
        for node in list(tree.nodes):
            if node.type == "TEX_IMAGE" and not node.inputs["Vector"].is_linked:
                if uv_node is None:
                    uv_node = tree.nodes.new("ShaderNodeUVMap")
                    uv_node.uv_map = uv_name
                    uv_node.location = (node.location.x - 240, node.location.y)
                tree.links.new(uv_node.outputs["UV"], node.inputs["Vector"])
            elif node.type == "NORMAL_MAP" and not node.uv_map:
                node.uv_map = uv_name


def import_kitbash_asset(asset_id, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0),
                         scale=(1.0, 1.0, 1.0), *, res="2k", cache=None, collection=None,
                         ground=True, degrees=True, apply_weathering=False, weathering_preset=None):
    """Fetch and import a photoscanned CC0 Poly Haven 3D prop into Blender.

    location: (x, y, z) world-space meters.
    rotation: (rx, ry, rz) XYZ Euler degrees (set degrees=False for radians).
    scale: scalar or (sx, sy, sz) positive scale factors.
    Returns the list of imported mesh objects.
    """
    import bpy
    from mathutils import Euler, Matrix, Vector

    loc = Vector(_normalize_vec3(location, (0.0, 0.0, 0.0)))
    rot_raw = _normalize_vec3(rotation, (0.0, 0.0, 0.0))
    rot = Euler(tuple(math.radians(a) for a in rot_raw) if degrees else rot_raw, "XYZ")
    scl = Vector(_normalize_vec3(scale, (1.0, 1.0, 1.0)))
    if any(axis <= 0 for axis in scl):
        raise ValueError("scale components must be positive")

    effective_res = os.environ.get("FOUNDRY_TEXTURE_RES", res)
    if effective_res not in RESOLUTIONS:
        effective_res = res
    bundle = fetch_model(asset_id, res=effective_res, cache=cache)
    model_path = Path(bundle["model_path"])

    before = set(bpy.data.objects)
    result = bpy.ops.import_scene.gltf(filepath=str(model_path))
    if "FINISHED" not in result:
        raise RuntimeError(f"Blender failed to import {model_path}")
    imported = [obj for obj in bpy.data.objects if obj not in before]
    meshes = [obj for obj in imported if obj.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"imported kitbash asset {asset_id} contained no mesh objects")

    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    corners = [obj.matrix_world @ Vector(corner) for obj in meshes for corner in obj.bound_box]
    low = Vector(tuple(min(point[axis] for point in corners) for axis in range(3)))
    high = Vector(tuple(max(point[axis] for point in corners) for axis in range(3)))
    pivot_offset = Vector(((low.x + high.x) / 2.0, (low.y + high.y) / 2.0, low.z)) if ground else Vector((0, 0, 0))

    place_matrix = (
        Matrix.Translation(loc)
        @ rot.to_matrix().to_4x4()
        @ Matrix.Diagonal((scl.x, scl.y, scl.z, 1.0))
        @ Matrix.Translation(-pivot_offset)
    )

    target_collection = collection or bpy.context.scene.collection
    baked_meshes = []
    for index, obj in enumerate(meshes):
        evaluated = obj.evaluated_get(depsgraph)
        mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=depsgraph)
        mesh.transform(evaluated.matrix_world)
        baked = bpy.data.objects.new(f"Kitbash_{asset_id}_{index}" if len(meshes) > 1 else f"Kitbash_{asset_id}", mesh)
        baked.matrix_world = place_matrix
        baked["foundry_beveled"] = True
        baked["foundry_kitbash"] = asset_id
        baked["foundry_kitbash_res"] = bundle["resolution"]
        target_collection.objects.link(baked)
        uv_name = baked.data.uv_layers[0].name if baked.data.uv_layers else None
        for mat in baked.data.materials:
            _clean_imported_material(mat, uv_name=uv_name)
        baked_meshes.append(baked)

    for obj in imported:
        if obj.name in bpy.data.objects:
            bpy.data.objects.remove(obj, do_unlink=True)

    if apply_weathering:
        lib_dir = str(Path(__file__).resolve().parents[1] / "lib")
        if lib_dir not in sys.path:
            sys.path.insert(0, lib_dir)
        from weathering_shader import apply_weathering as inject_weathering

        seen = set()
        for obj in baked_meshes:
            for mat in obj.data.materials:
                if mat and mat not in seen:
                    seen.add(mat)
                    inject_weathering(mat, preset=weathering_preset or "concrete")

    bpy.context.view_layer.update()
    return baked_meshes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="model cache root (default: .cache/models)")
    parser.add_argument("--refresh", action="store_true", help="refresh cached Poly Haven API metadata")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--search", metavar="QUERY", help="search CC0 3D models by keyword")
    action.add_argument("--fetch", metavar="ASSET_ID", help="download a Poly Haven 3D model and textures")
    parser.add_argument("--limit", type=int, choices=range(1, 51), default=5, metavar="1-50",
                        help="maximum search results (default: 5)")
    parser.add_argument("--res", choices=RESOLUTIONS, default="2k", help="texture resolution for --fetch")
    args = parser.parse_args()
    try:
        if args.search is not None:
            result = search_models(args.search, limit=args.limit, cache=args.cache, refresh=args.refresh)
        else:
            result = fetch_model(args.fetch, res=args.res, cache=args.cache, refresh=args.refresh)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"[KITBASH_ERROR] {error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
