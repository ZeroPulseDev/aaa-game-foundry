"""Provider-agnostic 3D diffusion bridge (Hunyuan3D-2 / TRELLIS 2) into Blender Factory."""

import argparse
import base64
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen


USER_AGENT = "AAAGameFoundry/3.0"
DEFAULT_ENDPOINTS = {
    "hunyuan3d": "http://localhost:8080",
    "trellis2": "http://localhost:7860",
}


def _validate_endpoint(url):
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"invalid --endpoint URL: {url}")
    return url.rstrip("/")


def _encode_image_b64(image_path):
    path = Path(image_path).resolve()
    if not path.is_file():
        raise ValueError(f"reference image not found: {path}")
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _http_post_json(url, payload, timeout=300, headers=None):
    body = json.dumps(payload).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = Request(url, data=body, headers=req_headers, method="POST")
    try:
        with urlopen(req, timeout=timeout) as resp:
            content_type = resp.headers.get("Content-Type", "")
            return resp.status, content_type, resp.read()
    except HTTPError as err:
        detail = err.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"HTTP {err.code} from {url}: {detail}") from err
    except URLError as err:
        raise RuntimeError(f"could not reach 3D diffusion server at {url}: {err.reason}") from err


def _http_get_bytes(url, timeout=120):
    req = Request(url, headers={"User-Agent": USER_AGENT}, method="GET")
    try:
        with urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read()
    except (HTTPError, URLError) as err:
        raise RuntimeError(f"failed to fetch artifact from {url}: {err}") from err


def _extract_glb_bytes(endpoint, content_type, data, timeout=120):
    """Extract binary GLB payload from direct binary, base64 JSON, or download URL JSON."""
    if data[:4] == b"glTF":
        return data
    if "application/json" in content_type or data.lstrip()[:1] == b"{":
        parsed = json.loads(data.decode("utf-8"))
        for key in ("glb_base64", "mesh_base64", "model_base64", "glb", "data"):
            val = parsed.get(key)
            if isinstance(val, str) and len(val) > 64:
                if val.startswith(("http://", "https://", "/")):
                    target = urljoin(endpoint + "/", val)
                    _, _, raw = _http_get_bytes(target, timeout=timeout)
                    if raw[:4] == b"glTF":
                        return raw
                else:
                    if "," in val[:80]:
                        val = val.split(",", 1)[1]
                    decoded = base64.b64decode(val)
                    if decoded[:4] == b"glTF":
                        return decoded
        for key in ("glb_url", "model_url", "mesh_url", "download_url", "url", "file"):
            val = parsed.get(key)
            if isinstance(val, str) and val:
                candidate_path = Path(val)
                if candidate_path.is_file() and candidate_path.suffix.lower() == ".glb":
                    return candidate_path.read_bytes()
                target = urljoin(endpoint + "/", val)
                _, _, raw = _http_get_bytes(target, timeout=timeout)
                if raw[:4] == b"glTF":
                    return raw
        raise RuntimeError(f"server JSON response did not include a recognizable GLB payload: {list(parsed.keys())}")
    raise RuntimeError(f"unexpected non-GLB response (Content-Type: {content_type!r}, {len(data)} bytes)")


class DiffusionProvider:
    """Abstract provider interface for self-hosted / local open-source 3D diffusion servers."""

    name = "base"

    def __init__(self, endpoint, timeout=300):
        self.endpoint = _validate_endpoint(endpoint)
        self.timeout = timeout

    def generate(self, output_glb, *, prompt=None, image_path=None, seed=42, texture=True, extra=None):
        raise NotImplementedError


class Hunyuan3DAdapter(DiffusionProvider):
    """Adapter for local/self-hosted Hunyuan3D-2 API server (api_server.py)."""

    name = "hunyuan3d"

    def generate(self, output_glb, *, prompt=None, image_path=None, seed=42, texture=True, extra=None):
        if not prompt and not image_path:
            raise ValueError("Hunyuan3D-2 requires --prompt, --image, or both")
        payload = {
            "seed": int(seed),
            "texture": bool(texture),
            "type": "glb",
            "octree_resolution": 256,
            "num_inference_steps": 30,
            "guidance_scale": 5.5,
        }
        if prompt:
            payload["text"] = prompt
        if image_path:
            payload["image"] = _encode_image_b64(image_path)
        if extra:
            payload.update(extra)

        status, content_type, data = _http_post_json(
            f"{self.endpoint}/generate", payload, timeout=self.timeout
        )
        # Support async uid/status servers if returned
        if "application/json" in content_type and data.lstrip()[:1] == b"{":
            meta = json.loads(data.decode("utf-8"))
            if "uid" in meta and "glb" not in meta and "url" not in meta:
                uid = meta["uid"]
                deadline = time.monotonic() + self.timeout
                while time.monotonic() < deadline:
                    _, ctype, poll = _http_get_bytes(f"{self.endpoint}/status/{uid}", timeout=30)
                    if poll[:4] == b"glTF":
                        data, content_type = poll, ctype
                        break
                    info = json.loads(poll.decode("utf-8"))
                    if info.get("status") in ("completed", "done", "succeeded"):
                        data, content_type = poll, ctype
                        break
                    if info.get("status") in ("failed", "error"):
                        raise RuntimeError(f"Hunyuan3D job {uid} failed: {info}")
                    time.sleep(2.0)
                else:
                    raise TimeoutError(f"Hunyuan3D job {uid} timed out after {self.timeout}s")

        glb_bytes = _extract_glb_bytes(self.endpoint, content_type, data, timeout=self.timeout)
        output_glb = Path(output_glb).resolve()
        output_glb.parent.mkdir(parents=True, exist_ok=True)
        output_glb.write_bytes(glb_bytes)
        return output_glb


class Trellis2Adapter(DiffusionProvider):
    """Adapter for local/self-hosted TRELLIS 2 HTTP API server."""

    name = "trellis2"

    def generate(self, output_glb, *, prompt=None, image_path=None, seed=42, texture=True, extra=None):
        if not prompt and not image_path:
            raise ValueError("TRELLIS 2 requires --prompt, --image, or both")
        payload = {
            "seed": int(seed),
            "format": "glb",
            "texture": bool(texture),
            "texture_size": 2048,
            "simplify": 0.95,
        }
        if prompt:
            payload["prompt"] = prompt
        if image_path:
            payload["image"] = _encode_image_b64(image_path)
        if extra:
            payload.update(extra)

        last_error = None
        for route in ("/generate", "/api/generate", "/v1/generate"):
            try:
                _, content_type, data = _http_post_json(
                    f"{self.endpoint}{route}", payload, timeout=self.timeout
                )
                glb_bytes = _extract_glb_bytes(self.endpoint, content_type, data, timeout=self.timeout)
                output_glb = Path(output_glb).resolve()
                output_glb.parent.mkdir(parents=True, exist_ok=True)
                output_glb.write_bytes(glb_bytes)
                return output_glb
            except RuntimeError as err:
                last_error = err
                if "HTTP 404" in str(err) or "HTTP 405" in str(err):
                    continue
                raise
        raise RuntimeError(f"TRELLIS 2 endpoint {self.endpoint} failed: {last_error}")


PROVIDERS = {
    "hunyuan3d": Hunyuan3DAdapter,
    "trellis2": Trellis2Adapter,
}


def resolve_blender(explicit=None):
    if explicit:
        path = Path(explicit)
        if path.is_file():
            return str(path.resolve())
        found = shutil.which(str(explicit))
        if found:
            return found
        raise FileNotFoundError(f"Blender executable not found: {explicit}")
    env = os.environ.get("FOUNDRY_BLENDER")
    if env and Path(env).is_file():
        return env
    found = shutil.which("blender")
    if found:
        return found
    for candidate in (
        Path("C:/Program Files/Blender Foundation/Blender 5.3/blender.exe"),
        Path("C:/Program Files/Blender Foundation/Blender 4.5/blender.exe"),
    ):
        if candidate.is_file():
            return str(candidate)
    raise FileNotFoundError("Blender executable not found; pass --blender or add blender to PATH")


def _build_factory_wrapper(raw_glb, target_height=None, dimensions=None, weathering=None, stretch=False):
    lib_dir = (Path(__file__).resolve().parents[1] / "lib").resolve()
    config = {
        "raw_glb": str(Path(raw_glb).resolve()),
        "target_height": target_height,
        "dimensions": list(dimensions) if dimensions else None,
        "weathering": weathering,
        "stretch": bool(stretch),
        "lib_dir": str(lib_dir),
    }
    return f"""import json
import sys
import bpy
from mathutils import Matrix, Vector

CFG = json.loads({json.dumps(json.dumps(config))})

before = set(bpy.data.objects)
res = bpy.ops.import_scene.gltf(filepath=CFG["raw_glb"])
if "FINISHED" not in res:
    raise RuntimeError("failed to import diffusion GLB")

imported = [o for o in bpy.data.objects if o not in before]
meshes = [o for o in imported if o.type == "MESH"]
if not meshes:
    raise RuntimeError("diffusion GLB contained no mesh objects")

bpy.context.view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
corners = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
low = Vector(tuple(min(p[a] for p in corners) for a in range(3)))
high = Vector(tuple(max(p[a] for p in corners) for a in range(3)))
size = high - low

sx = sy = sz = 1.0
if CFG["dimensions"]:
    tx, ty, tz = CFG["dimensions"]
    if CFG["stretch"]:
        sx = tx / max(size.x, 1e-5)
        sy = ty / max(size.y, 1e-5)
        sz = tz / max(size.z, 1e-5)
    else:
        scale = min(tx / max(size.x, 1e-5), ty / max(size.y, 1e-5), tz / max(size.z, 1e-5))
        sx = sy = sz = scale
elif CFG["target_height"]:
    scale = float(CFG["target_height"]) / max(size.z, 1e-5)
    sx = sy = sz = scale

pivot = Vector(((low.x + high.x) / 2.0, (low.y + high.y) / 2.0, low.z))
xform = Matrix.Diagonal((sx, sy, sz, 1.0)) @ Matrix.Translation(-pivot)

for idx, obj in enumerate(meshes):
    ev = obj.evaluated_get(depsgraph)
    mesh = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=depsgraph)
    mesh.transform(xform @ ev.matrix_world)
    baked = bpy.data.objects.new(f"DiffusionMesh_{{idx}}", mesh)
    baked["foundry_beveled"] = True
    bpy.context.scene.collection.objects.link(baked)
    for mat in baked.data.materials:
        if mat and mat.use_nodes and mat.node_tree:
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf:
                for sock_name in ("Coat Weight", "Sheen Weight", "Subsurface Weight", "Anisotropic IOR Level"):
                    sock = bsdf.inputs.get(sock_name)
                    if sock and not sock.is_linked:
                        sock.default_value = 0.0
                alpha = bsdf.inputs.get("Alpha")
                if alpha and not alpha.is_linked:
                    alpha.default_value = 1.0
                trans = bsdf.inputs.get("Transmission Weight")
                if trans and not trans.is_linked:
                    trans.default_value = 0.0
    if CFG["weathering"]:
        if CFG["lib_dir"] not in sys.path:
            sys.path.insert(0, CFG["lib_dir"])
        from weathering_shader import apply_weathering
        for mat in baked.data.materials:
            apply_weathering(mat, preset=CFG["weathering"])

for obj in imported:
    if obj.name in bpy.data.objects:
        bpy.data.objects.remove(obj, do_unlink=True)
"""


def pipe_through_factory(raw_glb, output_path, *, blender_exe=None, asset_name=None,
                         lods=3, collision="convex", tri_budget=None, dimensions=None,
                         target_height=None, tex_res="2k", weathering=None, stretch=False):
    """Pipe a diffusion-generated .glb through blender_factory.py for metric scaling, Z=0, LODs, and UCX_."""
    blender = resolve_blender(blender_exe)
    factory_script = Path(__file__).resolve().with_name("blender_factory.py")
    if not factory_script.is_file():
        raise FileNotFoundError(f"missing blender_factory.py at {factory_script}")

    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ai3d-", dir=output_path.parent) as tmp_dir:
        wrapper = Path(tmp_dir) / "import_diffusion_glb.py"
        wrapper.write_text(
            _build_factory_wrapper(
                raw_glb, target_height=target_height, dimensions=dimensions,
                weathering=weathering, stretch=stretch,
            ),
            encoding="utf-8",
        )
        cmd = [
            blender, "--background", "--python-exit-code", "1",
            "--python", str(factory_script), "--",
            "--script", str(wrapper),
            "--out", str(output_path),
            "--lods", str(lods),
            "--collision", collision,
            "--tex-res", tex_res,
        ]
        if asset_name:
            cmd.extend(["--asset-name", asset_name])
        if tri_budget is not None:
            cmd.extend(["--tri-budget", str(tri_budget)])
        if dimensions and stretch:
            cmd.extend(["--dimensions", *(str(v) for v in dimensions)])

        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"blender_factory.py failed (exit {proc.returncode}):\n{proc.stdout[-1200:]}\n{proc.stderr[-1200:]}"
            )
        factory_meta = None
        for line in proc.stdout.splitlines():
            if line.startswith("[FACTORY_OK]"):
                factory_meta = json.loads(line.split("[FACTORY_OK]", 1)[1].strip())
        return factory_meta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=tuple(PROVIDERS),
                        help="3D diffusion backend (hunyuan3d or trellis2)")
    parser.add_argument("--endpoint", help="API base URL (e.g. http://localhost:8080)")
    parser.add_argument("--prompt", help="text prompt describing the hero sculpted/organic prop")
    parser.add_argument("--image", type=Path, help="optional reference image for image-to-3D")
    parser.add_argument("--input-glb", type=Path,
                        help="bypass remote generation and pipe an existing .glb directly through blender_factory.py")
    parser.add_argument("--out", required=True, type=Path, help="final factory output (.glb or .fbx)")
    parser.add_argument("--raw-out", type=Path, help="optional path to preserve the raw diffusion .glb")
    parser.add_argument("--asset-name", help="asset identifier for LOD/UCX naming")
    parser.add_argument("--target-height", type=float, help="uniformly scale mesh to this metric height (meters)")
    parser.add_argument("--dimensions", nargs=3, type=float, metavar=("X", "Y", "Z"),
                        help="target bounding box dimensions in meters")
    parser.add_argument("--stretch-to-bounds", action="store_true",
                        help="scale each axis independently to match --dimensions exactly")
    parser.add_argument("--lods", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--collision", choices=("convex", "none"), default="convex")
    parser.add_argument("--tri-budget", type=int)
    parser.add_argument("--tex-res", choices=("1k", "2k", "4k"), default="2k")
    parser.add_argument("--weathering", choices=("default", "concrete", "brick", "trim", "metal", "roof"),
                        help="optional ZP_AAA_Weathering preset to inject before baking")
    parser.add_argument("--blender", help="path to Blender executable")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--skip-factory", action="store_true",
                        help="only download the raw generated .glb without running blender_factory.py")
    args = parser.parse_args()

    if not args.input_glb and not args.provider:
        parser.error("specify --provider (hunyuan3d or trellis2) or --input-glb")
    if args.target_height is not None and (not math.isfinite(args.target_height) or args.target_height <= 0):
        parser.error("--target-height must be finite and positive")
    if args.dimensions and any(not math.isfinite(v) or v <= 0 for v in args.dimensions):
        parser.error("--dimensions must be finite and positive")
    if args.asset_name and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", args.asset_name):
        parser.error("--asset-name must contain at most 40 ASCII letters, digits or underscores")

    try:
        out_path = args.out.resolve()
        if args.input_glb:
            raw_glb = args.input_glb.resolve()
            if not raw_glb.is_file() or raw_glb.suffix.lower() != ".glb":
                raise ValueError(f"--input-glb must point to an existing .glb file: {raw_glb}")
            provider_name = "local_glb"
            endpoint = None
        else:
            endpoint = args.endpoint or DEFAULT_ENDPOINTS[args.provider]
            adapter = PROVIDERS[args.provider](endpoint, timeout=args.timeout)
            provider_name = adapter.name
            raw_target = (args.raw_out.resolve() if args.raw_out
                          else (out_path if args.skip_factory
                                else out_path.with_name(f"{out_path.stem}_raw.glb")))
            raw_glb = adapter.generate(
                raw_target, prompt=args.prompt, image_path=args.image, seed=args.seed,
            )

        factory_result = None
        if not args.skip_factory:
            factory_result = pipe_through_factory(
                raw_glb, out_path, blender_exe=args.blender, asset_name=args.asset_name,
                lods=args.lods, collision=args.collision, tri_budget=args.tri_budget,
                dimensions=args.dimensions, target_height=args.target_height,
                tex_res=args.tex_res, weathering=args.weathering, stretch=args.stretch_to_bounds,
            )
            if not args.input_glb and not args.raw_out and raw_glb != out_path:
                raw_glb.unlink(missing_ok=True)
    except (OSError, ValueError, RuntimeError, TimeoutError) as error:
        parser.exit(1, f"[AI_3D_BRIDGE_ERROR] {error}\n")

    summary = {
        "provider": provider_name,
        "endpoint": endpoint,
        "output": str(out_path),
        "factory": factory_result,
    }
    print("[AI_3D_BRIDGE_OK]", json.dumps(summary, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
