"""Headless Blender Cycles trim sheet & ORM baker (2m x 2m grid-aligned).

Builds 6 seamless horizontally-tileable high-poly architectural strips with 45-degree
inward bevels, layers cached Poly Haven PBR textures + ZP_AAA_Weathering micro-detail,
bakes 5 clean Cycles passes (Base Color with metallic zeroed, Tangent Normal, Roughness,
AO, and Metallic via Emit), packs R=AO / G=Roughness / B=Metallic into a single ORM PNG,
writes trim_manifest.json, and renders a 1024x1024 2x2 diagnostic QA contact sheet.

Zero external Python pip dependencies: uses only Blender's bpy, bmesh, mathutils, and stdlib.

Usage:
    blender --background --python-exit-code 1 --python skills/trim-sheet-and-orm-baker/scripts/bake_trim_sheet.py -- \
        --preset urban_concrete --res 2048 --out workspace/trims/urban_concrete
"""

import argparse
from array import array
import json
import math
from pathlib import Path
import sys
import tempfile
import time

import bmesh
import bpy
from mathutils import Vector

SCRIPT_DIR = Path(__file__).resolve().parent
SKILLS_ROOT = SCRIPT_DIR.parents[1]
DIRECTOR_DIR = SKILLS_ROOT / "aaa-game-director"
for _path in (SCRIPT_DIR, DIRECTOR_DIR / "lib", DIRECTOR_DIR / "scripts"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import pbr_fetcher
from trim_uv_mapper import (
    TRIM_UV_LAYER,
    create_trim_orm_material,
    load_trim_manifest,
    map_faces_to_trim_strip,
)
from weathering_shader import apply_weathering


SHEET_SIZE_M = 2.0

# Exact power-of-two vertical UV bands stacking across 0.00 -> 1.00 (2.0 m total height).
STRIP_SPECS = (
    {
        "name": "base_wall",
        "v_min": 0.0000,
        "v_max": 0.2500,
        "height_m": 0.500,
        "bevel_polarity": "up",
        "color_id": [0.85, 0.20, 0.18],
        "role": "Base masonry / poured concrete lower wall courses",
    },
    {
        "name": "upper_wall",
        "v_min": 0.2500,
        "v_max": 0.4375,
        "height_m": 0.375,
        "bevel_polarity": "up",
        "color_id": [0.22, 0.72, 0.30],
        "role": "Upper plaster / architectural precast panel wall",
    },
    {
        "name": "cornice_ledge",
        "v_min": 0.4375,
        "v_max": 0.5625,
        "height_m": 0.250,
        "bevel_polarity": "up",
        "color_id": [0.20, 0.45, 0.90],
        "role": "45-degree beveled stone/concrete cornice & overhanging drip ledge",
    },
    {
        "name": "louver_vent",
        "v_min": 0.5625,
        "v_max": 0.6875,
        "height_m": 0.250,
        "bevel_polarity": "up",
        "color_id": [0.92, 0.75, 0.18],
        "role": "Recessed metallic louver vent & slotted grate",
    },
    {
        "name": "metal_beam",
        "v_min": 0.6875,
        "v_max": 0.8125,
        "height_m": 0.250,
        "bevel_polarity": "up",
        "color_id": [0.75, 0.25, 0.85],
        "role": "Brushed metallic structural frame/beam with rivets & chamfered seams",
    },
    {
        "name": "curb_trim",
        "v_min": 0.8125,
        "v_max": 1.0000,
        "height_m": 0.375,
        "bevel_polarity": "up",
        "color_id": [0.18, 0.80, 0.85],
        "role": "Weathered curb/parapet trim & conduit/hazard pipe strip",
    },
)

PRESET_CONFIGS = {
    "urban_concrete": {
        "description": "Modern brutalist / metropolitan cast concrete, brushed steel frames, and louvers",
        "strips": {
            "base_wall": {
                "pbr": "concrete_wall_008",
                "fallback_rgb": (0.36, 0.34, 0.31),
                "tint": (0.94, 0.92, 0.89),
                "metallic": 0.0,
                "roughness_bias": 0.02,
                "weathering": "concrete",
                "uv_repeat": (2.0, 1.0),
            },
            "upper_wall": {
                "pbr": "chipped_concrete",
                "fallback_rgb": (0.44, 0.41, 0.37),
                "tint": (1.02, 1.00, 0.96),
                "metallic": 0.0,
                "roughness_bias": -0.02,
                "weathering": "concrete",
                "uv_repeat": (2.0, 1.0),
            },
            "cornice_ledge": {
                "pbr": "concrete_floor_worn_001",
                "fallback_rgb": (0.46, 0.43, 0.38),
                "tint": (1.06, 1.03, 0.98),
                "metallic": 0.0,
                "roughness_bias": -0.04,
                "weathering": "trim",
                "uv_repeat": (2.0, 1.0),
            },
            "louver_vent": {
                "pbr": "metal_plate",
                "fallback_rgb": (0.28, 0.31, 0.34),
                "tint": (0.74, 0.78, 0.82),
                "metallic": 0.84,
                "roughness_bias": 0.04,
                "weathering": "metal",
                "uv_repeat": (2.0, 1.0),
            },
            "metal_beam": {
                "pbr": "metal_plate",
                "fallback_rgb": (0.42, 0.45, 0.49),
                "tint": (0.88, 0.91, 0.95),
                "metallic": 0.92,
                "roughness_bias": -0.06,
                "weathering": "metal",
                "uv_repeat": (2.0, 1.0),
            },
            "curb_trim": {
                "pbr": "chipped_concrete",
                "fallback_rgb": (0.38, 0.36, 0.33),
                "tint": (0.95, 0.93, 0.90),
                "metallic": 0.0,
                "roughness_bias": 0.03,
                "weathering": "trim",
                "uv_repeat": (2.0, 1.0),
            },
            "pipe_accent": {
                "pbr": "rusty_metal",
                "fallback_rgb": (0.34, 0.32, 0.30),
                "tint": (0.85, 0.84, 0.82),
                "metallic": 0.82,
                "roughness_bias": -0.05,
                "weathering": "metal",
                "uv_repeat": (2.0, 1.0),
            },
        },
        "hazard_stripe": False,
    },
    "industrial_scifi": {
        "description": "Heavy steel bulkhead paneling, anodized aluminum louvers, riveted girders, and hazard curb",
        "strips": {
            "base_wall": {
                "pbr": "metal_plate",
                "fallback_rgb": (0.26, 0.29, 0.33),
                "tint": (0.76, 0.80, 0.86),
                "metallic": 0.72,
                "roughness_bias": 0.04,
                "weathering": "metal",
                "uv_repeat": (2.0, 1.0),
            },
            "upper_wall": {
                "pbr": "concrete_wall_008",
                "fallback_rgb": (0.32, 0.35, 0.38),
                "tint": (0.84, 0.89, 0.94),
                "metallic": 0.18,
                "roughness_bias": -0.04,
                "weathering": "trim",
                "uv_repeat": (2.0, 1.0),
            },
            "cornice_ledge": {
                "pbr": "metal_plate",
                "fallback_rgb": (0.36, 0.40, 0.44),
                "tint": (0.86, 0.90, 0.96),
                "metallic": 0.85,
                "roughness_bias": -0.05,
                "weathering": "metal",
                "uv_repeat": (2.0, 1.0),
            },
            "louver_vent": {
                "pbr": "metal_plate",
                "fallback_rgb": (0.24, 0.27, 0.31),
                "tint": (0.70, 0.75, 0.82),
                "metallic": 0.90,
                "roughness_bias": -0.02,
                "weathering": "metal",
                "uv_repeat": (2.0, 1.0),
            },
            "metal_beam": {
                "pbr": "metal_plate",
                "fallback_rgb": (0.48, 0.52, 0.56),
                "tint": (0.94, 0.97, 1.00),
                "metallic": 0.95,
                "roughness_bias": -0.10,
                "weathering": "metal",
                "uv_repeat": (2.0, 1.0),
            },
            "curb_trim": {
                "pbr": "metal_plate",
                "fallback_rgb": (0.30, 0.31, 0.33),
                "tint": (0.80, 0.82, 0.84),
                "metallic": 0.65,
                "roughness_bias": 0.02,
                "weathering": "metal",
                "uv_repeat": (2.0, 1.0),
            },
            "pipe_accent": {
                "pbr": "rusty_metal",
                "fallback_rgb": (0.58, 0.36, 0.14),
                "tint": (1.10, 0.88, 0.62),
                "metallic": 0.88,
                "roughness_bias": -0.08,
                "weathering": "metal",
                "uv_repeat": (2.0, 1.0),
            },
        },
        "hazard_stripe": True,
    },
    "brick_historic": {
        "description": "Weathered terracotta masonry, carved limestone cornice, patinated wrought-iron louvers and beam",
        "strips": {
            "base_wall": {
                "pbr": "brick_wall_001",
                "fallback_rgb": (0.35, 0.16, 0.11),
                "tint": (0.96, 0.90, 0.86),
                "metallic": 0.0,
                "roughness_bias": 0.03,
                "weathering": "brick",
                "uv_repeat": (2.0, 1.0),
            },
            "upper_wall": {
                "pbr": "brick_wall_001",
                "fallback_rgb": (0.40, 0.21, 0.15),
                "tint": (1.08, 0.98, 0.92),
                "metallic": 0.0,
                "roughness_bias": 0.0,
                "weathering": "brick",
                "uv_repeat": (2.0, 1.0),
            },
            "cornice_ledge": {
                "pbr": "chipped_concrete",
                "fallback_rgb": (0.54, 0.49, 0.41),
                "tint": (1.12, 1.05, 0.92),
                "metallic": 0.0,
                "roughness_bias": -0.02,
                "weathering": "trim",
                "uv_repeat": (2.0, 1.0),
            },
            "louver_vent": {
                "pbr": "rusty_metal",
                "fallback_rgb": (0.22, 0.24, 0.23),
                "tint": (0.68, 0.72, 0.70),
                "metallic": 0.84,
                "roughness_bias": 0.05,
                "weathering": "metal",
                "uv_repeat": (2.0, 1.0),
            },
            "metal_beam": {
                "pbr": "rusty_metal",
                "fallback_rgb": (0.32, 0.30, 0.28),
                "tint": (0.84, 0.80, 0.78),
                "metallic": 0.88,
                "roughness_bias": -0.02,
                "weathering": "metal",
                "uv_repeat": (2.0, 1.0),
            },
            "curb_trim": {
                "pbr": "concrete_floor_worn_001",
                "fallback_rgb": (0.45, 0.42, 0.37),
                "tint": (1.02, 0.98, 0.90),
                "metallic": 0.0,
                "roughness_bias": 0.02,
                "weathering": "trim",
                "uv_repeat": (2.0, 1.0),
            },
            "pipe_accent": {
                "pbr": "rusty_metal",
                "fallback_rgb": (0.26, 0.28, 0.25),
                "tint": (0.76, 0.80, 0.76),
                "metallic": 0.85,
                "roughness_bias": 0.0,
                "weathering": "metal",
                "uv_repeat": (2.0, 1.0),
            },
        },
        "hazard_stripe": False,
    },
}


def parse_args():
    parser = argparse.ArgumentParser(description="Bake 2m x 2m AAA architectural trim sheet & packed ORM maps.")
    parser.add_argument("--preset", choices=tuple(PRESET_CONFIGS.keys()), required=True)
    parser.add_argument("--res", type=int, choices=(1024, 2048, 4096), default=2048)
    parser.add_argument("--out", type=Path, required=True, help="Output directory for textures and trim_manifest.json")
    parser.add_argument("--ao-samples", type=int, default=16, help="Cycles AO bake samples (default: 16)")
    parser.add_argument("--save-blend", action="store_true", help="Also save the high-poly source scene as .blend")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = parser.parse_args(argv)
    args.out = args.out.resolve()
    if args.ao_samples < 4 or args.ao_samples > 256:
        parser.error("--ao-samples must be between 4 and 256")
    return args


def _select(objects, active):
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.hide_set(False)
        obj.hide_viewport = False
        obj.select_set(True)
    bpy.context.view_layer.objects.active = active


# ---------------------------------------------------------------------------
# 45-degree Inward-Bevel BMesh Geometry Helpers (Coordinate system:
#   X in [-1.0, +1.0] (2.0m horizontal tile)
#   Z in [ 0.0,  2.0] (2.0m vertical stack)
#   -Y = outward protrusion toward front-facing bake plane
#   +Y = inward recess behind base plane
# ---------------------------------------------------------------------------

def _add_frustum_box(bm, x0, x1, z0, z1, y_back, y_front, bx=None, bz=None,
                     mat_index=0, tile_flush_x=False):
    """Add a 45-degree inward-beveled architectural protrusion or recess block.

    Every side slope tapers inward at 45 degrees (inset == depth) so front-facing
    orthographic rays capture smooth, crisp normal-map bevel gradients.
    """
    depth = y_back - y_front
    if abs(depth) < 1e-6 or x1 <= x0 or z1 <= z0:
        return
    if depth < 0:
        # Swap so y_back > y_front when protruding toward -Y
        y_back, y_front = y_front, y_back
        depth = y_back - y_front

    width = x1 - x0
    height = z1 - z0
    if bx is None:
        bx = 0.0 if tile_flush_x else min(depth, width * 0.42)
    else:
        bx = min(bx, width * 0.44)
    if bz is None:
        bz = min(depth, height * 0.42)
    else:
        bz = min(bz, height * 0.44)

    # Back face (base at y_back)
    b0 = bm.verts.new((x0, y_back, z0))
    b1 = bm.verts.new((x1, y_back, z0))
    b2 = bm.verts.new((x1, y_back, z1))
    b3 = bm.verts.new((x0, y_back, z1))

    # Front face (inset by bx, bz at y_front)
    f0 = bm.verts.new((x0 + bx, y_front, z0 + bz))
    f1 = bm.verts.new((x1 - bx, y_front, z0 + bz))
    f2 = bm.verts.new((x1 - bx, y_front, z1 - bz))
    f3 = bm.verts.new((x0 + bx, y_front, z1 - bz))

    # Winding produces outward-pointing normals (-Y front, +/-X sides, +/-Z top/bottom)
    face_loops = [
        (f0, f1, f2, f3),  # Front (-Y)
        (b0, b1, f1, f0),  # Bottom 45-deg bevel (-Z / -Y)
        (b2, b3, f3, f2),  # Top 45-deg bevel (+Z / -Y)
        (b3, b0, f0, f3),  # Left 45-deg bevel (-X / -Y)
        (b1, b2, f2, f1),  # Right 45-deg bevel (+X / -Y)
        (b3, b2, b1, b0),  # Back (+Y)
    ]
    for verts in face_loops:
        try:
            face = bm.faces.new(verts)
            face.material_index = mat_index
            face.smooth = False
        except ValueError:
            pass


def _add_beveled_rivet(bm, cx, cz, y_base, radius, height, segments=12, mat_index=0):
    """Add a 45-degree chamfered circular rivet/bolt head protruding toward -Y."""
    top_r = max(radius * 0.35, radius - height)
    ring_base = []
    ring_top = []
    for i in range(segments):
        ang = (2.0 * math.pi * i) / segments
        ca, sa = math.cos(ang), math.sin(ang)
        ring_base.append(bm.verts.new((cx + ca * radius, y_base, cz + sa * radius)))
        ring_top.append(bm.verts.new((cx + ca * top_r, y_base - height, cz + sa * top_r)))

    # 45-deg chamfer side ring (outward normal points radially + toward -Y)
    for i in range(segments):
        nxt = (i + 1) % segments
        try:
            f = bm.faces.new((ring_base[i], ring_base[nxt], ring_top[nxt], ring_top[i]))
            f.material_index = mat_index
            f.smooth = True
        except ValueError:
            pass
    # Flat front cap facing -Y (CCW viewed from -Y: +X then +Z -> ang increases CCW)
    try:
        cap = bm.faces.new(tuple(ring_top))
        cap.material_index = mat_index
        cap.smooth = False
    except ValueError:
        pass


def _add_horizontal_pipe(bm, x0, x1, cz, y_center, radius, segments=16, mat_index=0):
    """Add a smooth horizontal cylindrical pipe running seamlessly across X in [x0, x1]."""
    ring_l = []
    ring_r = []
    for i in range(segments):
        ang = (2.0 * math.pi * i) / segments
        dy = -math.cos(ang) * radius
        dz = math.sin(ang) * radius
        ring_l.append(bm.verts.new((x0, y_center + dy, cz + dz)))
        ring_r.append(bm.verts.new((x1, y_center + dy, cz + dz)))

    for i in range(segments):
        nxt = (i + 1) % segments
        try:
            f = bm.faces.new((ring_l[i], ring_r[i], ring_r[nxt], ring_l[nxt]))
            f.material_index = mat_index
            f.smooth = True
        except ValueError:
            pass


def _add_pipe_collar(bm, cx, cz, y_center, radius, width, segments=16, mat_index=0):
    """Add a 45-degree beveled clamping collar around a horizontal pipe."""
    chamfer = min(width * 0.28, radius * 0.35)
    r_inner = radius * 0.96
    r_outer = radius + chamfer
    xs = (cx - width * 0.5, cx - width * 0.5 + chamfer, cx + width * 0.5 - chamfer, cx + width * 0.5)
    rs = (r_inner, r_outer, r_outer, r_inner)
    rings = []
    for xv, rv in zip(xs, rs):
        ring = []
        for i in range(segments):
            ang = (2.0 * math.pi * i) / segments
            ring.append(bm.verts.new((xv, y_center - math.cos(ang) * rv, cz + math.sin(ang) * rv)))
        rings.append(ring)
    for r_idx in range(len(rings) - 1):
        a_ring = rings[r_idx]
        b_ring = rings[r_idx + 1]
        for i in range(segments):
            nxt = (i + 1) % segments
            try:
                f = bm.faces.new((a_ring[i], b_ring[i], b_ring[nxt], a_ring[nxt]))
                f.material_index = mat_index
                f.smooth = True
            except ValueError:
                pass


def _add_angled_louver_slat(bm, x0, x1, cz, y_back, slat_depth, slat_thickness,
                            tilt_rad=0.45, mat_index=0):
    """Add a 45-degree beveled angled louver blade inside the vent recess."""
    half_t = slat_thickness * 0.5
    dz = math.sin(tilt_rad) * slat_depth
    dy = math.cos(tilt_rad) * slat_depth
    # Upper-back edge -> lower-front lip so rain sheds downward and rays catch the sloped face
    y_f = y_back - dy
    z_top_b = cz + dz * 0.5 + half_t
    z_bot_b = cz + dz * 0.5 - half_t
    z_top_f = cz - dz * 0.5 + half_t
    z_bot_f = cz - dz * 0.5 - half_t

    bl_b = bm.verts.new((x0, y_back, z_bot_b))
    br_b = bm.verts.new((x1, y_back, z_bot_b))
    tr_b = bm.verts.new((x1, y_back, z_top_b))
    tl_b = bm.verts.new((x0, y_back, z_top_b))

    bl_f = bm.verts.new((x0, y_f, z_bot_f))
    br_f = bm.verts.new((x1, y_f, z_bot_f))
    tr_f = bm.verts.new((x1, y_f, z_top_f))
    tl_f = bm.verts.new((x0, y_f, z_top_f))

    for verts in (
        (bl_f, br_f, tr_f, tl_f),  # Front edge (-Y)
        (tl_f, tr_f, tr_b, tl_b),  # Angled upper blade surface (catches overhead light!)
        (bl_b, br_b, br_f, bl_f),  # Underside
        (bl_b, bl_f, tl_f, tl_b),  # Left cap
        (br_f, br_b, tr_b, tr_f),  # Right cap
    ):
        try:
            f = bm.faces.new(verts)
            f.material_index = mat_index
            f.smooth = False
        except ValueError:
            pass


# ---------------------------------------------------------------------------
# Material Construction (Cached Poly Haven PBR + ZP_AAA_Weathering + Color ID)
# ---------------------------------------------------------------------------

def _resolve_cached_pbr(asset_id, target_res):
    """Fetch Poly Haven PBR maps, preferring cached files at target_res -> 2k -> 1k without failing offline."""
    tier = {1024: "1k", 2048: "2k", 4096: "4k"}.get(target_res, "2k")
    cache_dir = pbr_fetcher.cache_root()
    candidates = []
    for r in (tier, "2k", "1k", "4k"):
        if r not in candidates:
            candidates.append(r)

    # First check local disk cache directly (instant and works offline inside sandbox)
    for r in candidates:
        folder = cache_dir / asset_id / r
        if not folder.is_dir():
            continue
        found = {}
        for channel in ("diffuse", "roughness", "normal_gl", "normal_dx", "metallic", "displacement"):
            for ext in ("jpg", "png", "exr"):
                fp = folder / f"{channel}.{ext}"
                if fp.is_file():
                    found[channel] = fp
                    break
        if "diffuse" in found and "roughness" in found and ("normal_gl" in found or "normal_dx" in found):
            return found

    # Otherwise attempt pbr_fetcher network fetch (fails gracefully to procedural if offline)
    try:
        return pbr_fetcher.fetch(asset_id, res=tier)
    except Exception:
        return None


def _build_strip_material(name, cfg, target_res, color_id, *, add_hazard_stripes=False):
    """Create a rich PBR material layered with cached Poly Haven maps and ZP_AAA_Weathering."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    nodes = tree.nodes
    links = tree.links.new
    shader = nodes.get("Principled BSDF")

    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = TRIM_UV_LAYER
    uv.location = (-1200, 0)

    scale = nodes.new("ShaderNodeVectorMath")
    scale.operation = "MULTIPLY"
    rep_u, rep_v = cfg.get("uv_repeat", (2.0, 1.0))
    scale.inputs[1].default_value = (rep_u, rep_v, 1.0)
    scale.location = (-980, 0)
    links(uv.outputs["UV"], scale.inputs[0])

    files = _resolve_cached_pbr(cfg["pbr"], target_res) if cfg.get("pbr") else None

    if files:
        def _tex(channel, colorspace, loc):
            node = nodes.new("ShaderNodeTexImage")
            node.image = bpy.data.images.load(str(files[channel]), check_existing=True)
            node.image.colorspace_settings.name = colorspace
            node.extension = "REPEAT"
            node.location = loc
            links(scale.outputs["Vector"], node.inputs["Vector"])
            return node.outputs["Color"]

        albedo_sig = _tex("diffuse", "sRGB", (-720, 260))
        # Apply preset tint multiplier
        tint = cfg.get("tint", (1.0, 1.0, 1.0))
        tint_node = nodes.new("ShaderNodeMix")
        tint_node.data_type = "RGBA"
        tint_node.blend_type = "MULTIPLY"
        tint_node.inputs["Factor"].default_value = 1.0
        tint_node.inputs["B"].default_value = (*tint, 1.0)
        tint_node.location = (-460, 260)
        links(albedo_sig, tint_node.inputs["A"])
        base_color_sig = tint_node.outputs["Result"]

        # Roughness with subtle preset bias
        rough_sig = _tex("roughness", "Non-Color", (-720, -20))
        bias = cfg.get("roughness_bias", 0.0)
        if abs(bias) > 1e-4:
            r_add = nodes.new("ShaderNodeMath")
            r_add.operation = "ADD"
            r_add.use_clamp = True
            r_add.inputs[1].default_value = bias
            r_add.location = (-460, -20)
            links(rough_sig, r_add.inputs[0])
            rough_sig = r_add.outputs["Value"]
        links(rough_sig, shader.inputs["Roughness"])

        # Metallic: blend texture metallic if available with strip target metallic
        target_metal = float(cfg.get("metallic", 0.0))
        if "metallic" in files and target_metal > 0.05:
            metal_tex = _tex("metallic", "Non-Color", (-720, -280))
            m_mix = nodes.new("ShaderNodeMath")
            m_mix.operation = "MAXIMUM"
            m_mix.use_clamp = True
            m_mix.inputs[1].default_value = target_metal * 0.85
            m_mix.location = (-460, -260)
            links(metal_tex, m_mix.inputs[0])
            links(m_mix.outputs["Value"], shader.inputs["Metallic"])
        else:
            shader.inputs["Metallic"].default_value = target_metal

        # Normal map (OpenGL preferred; invert green if only DX exists)
        normal_key = "normal_gl" if "normal_gl" in files else "normal_dx"
        norm_sig = _tex(normal_key, "Non-Color", (-720, -540))
        if normal_key == "normal_dx":
            sep = nodes.new("ShaderNodeSeparateColor")
            comb = nodes.new("ShaderNodeCombineColor")
            inv = nodes.new("ShaderNodeMath")
            inv.operation = "SUBTRACT"
            inv.inputs[0].default_value = 1.0
            links(norm_sig, sep.inputs["Color"])
            links(sep.outputs["Green"], inv.inputs[1])
            links(sep.outputs["Red"], comb.inputs["Red"])
            links(inv.outputs["Value"], comb.inputs["Green"])
            links(sep.outputs["Blue"], comb.inputs["Blue"])
            norm_sig = comb.outputs["Color"]
        norm_map = nodes.new("ShaderNodeNormalMap")
        norm_map.uv_map = TRIM_UV_LAYER
        norm_map.inputs["Strength"].default_value = 0.85
        norm_map.location = (-460, -540)
        links(norm_sig, norm_map.inputs["Color"])
        links(norm_map.outputs["Normal"], shader.inputs["Normal"])
    else:
        # Procedural fallback (zero network required)
        fb = cfg.get("fallback_rgb", (0.38, 0.36, 0.34))
        noise_tex = nodes.new("ShaderNodeTexNoise")
        noise_tex.inputs["Scale"].default_value = 18.0
        noise_tex.inputs["Detail"].default_value = 8.0
        noise_tex.inputs["Roughness"].default_value = 0.65
        noise_tex.location = (-720, 120)
        links(scale.outputs["Vector"], noise_tex.inputs["Vector"])

        col_mix = nodes.new("ShaderNodeMix")
        col_mix.data_type = "RGBA"
        col_mix.inputs["A"].default_value = (fb[0] * 0.78, fb[1] * 0.78, fb[2] * 0.78, 1.0)
        col_mix.inputs["B"].default_value = (min(1.0, fb[0] * 1.18), min(1.0, fb[1] * 1.18), min(1.0, fb[2] * 1.18), 1.0)
        col_mix.location = (-460, 200)
        links(noise_tex.outputs["Fac"], col_mix.inputs["Factor"])
        base_color_sig = col_mix.outputs["Result"]

        r_map = nodes.new("ShaderNodeMapRange")
        base_r = 0.32 if cfg.get("metallic", 0.0) > 0.5 else 0.74
        r_map.inputs["To Min"].default_value = max(0.08, base_r - 0.14)
        r_map.inputs["To Max"].default_value = min(0.96, base_r + 0.14)
        r_map.location = (-460, -20)
        links(noise_tex.outputs["Fac"], r_map.inputs["Value"])
        links(r_map.outputs["Result"], shader.inputs["Roughness"])
        shader.inputs["Metallic"].default_value = float(cfg.get("metallic", 0.0))

    if add_hazard_stripes:
        # Seamless diagonal yellow/charcoal safety stripe pattern along U (exact 8 repeats per 2m tile)
        sep_uv = nodes.new("ShaderNodeSeparateXYZ")
        sep_uv.location = (-940, 520)
        links(uv.outputs["UV"], sep_uv.inputs["Vector"])

        u_mul = nodes.new("ShaderNodeMath")
        u_mul.operation = "MULTIPLY"
        u_mul.inputs[1].default_value = 8.0
        u_mul.location = (-740, 580)
        links(sep_uv.outputs["X"], u_mul.inputs[0])

        v_mul = nodes.new("ShaderNodeMath")
        v_mul.operation = "MULTIPLY"
        v_mul.inputs[1].default_value = 8.0
        v_mul.location = (-740, 440)
        links(sep_uv.outputs["Y"], v_mul.inputs[0])

        diag = nodes.new("ShaderNodeMath")
        diag.operation = "ADD"
        diag.location = (-560, 520)
        links(u_mul.outputs["Value"], diag.inputs[0])
        links(v_mul.outputs["Value"], diag.inputs[1])

        mod = nodes.new("ShaderNodeMath")
        mod.operation = "PINGPONG"
        mod.inputs[1].default_value = 0.5
        mod.location = (-380, 520)
        links(diag.outputs["Value"], mod.inputs[0])

        step = nodes.new("ShaderNodeMath")
        step.operation = "GREATER_THAN"
        step.inputs[1].default_value = 0.25
        step.location = (-200, 520)
        links(mod.outputs["Value"], step.inputs[0])

        haz_col = nodes.new("ShaderNodeMix")
        haz_col.data_type = "RGBA"
        haz_col.inputs["A"].default_value = (0.045, 0.048, 0.052, 1.0)
        haz_col.inputs["B"].default_value = (0.72, 0.50, 0.05, 1.0)
        haz_col.location = (-40, 460)
        links(step.outputs["Value"], haz_col.inputs["Factor"])

        haz_blend = nodes.new("ShaderNodeMix")
        haz_blend.data_type = "RGBA"
        haz_blend.blend_type = "MIX"
        haz_blend.inputs["Factor"].default_value = 0.78
        haz_blend.location = (120, 320)
        links(base_color_sig, haz_blend.inputs["A"])
        links(haz_col.outputs["Result"], haz_blend.inputs["B"])
        base_color_sig = haz_blend.outputs["Result"]

    links(base_color_sig, shader.inputs["Base Color"])

    # Layer ZP_AAA_Weathering micro-detail (crevice AO dirt, convex edge wear, micro-bump).
    # Disable Ground Grime here because building-level ground dampness is driven via 'Col' vertex colors.
    weather_preset = cfg.get("weathering", "concrete")
    is_metal = float(cfg.get("metallic", 0.0)) >= 0.5
    apply_weathering(
        mat,
        preset=weather_preset,
        **{
            "Breakup Strength": 0.16,
            "Micro Bump Strength": 0.14,
            "Crevice Distance": 0.18,
            "Crevice Strength": 0.58,
            "Ground Grime Strength": 0.0,
            "Edge Wear Strength": 0.42 if is_metal else 0.32,
            "Edge Metallic Boost": 0.85 if is_metal else 0.0,
        },
    )

    mat["trim_color_id"] = list(color_id)
    return mat


def _build_dark_plenum_material(color_id):
    """Dark recessed backing material behind louver slats for strong depth contrast."""
    mat = bpy.data.materials.new("Trim_Louver_Plenum")
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (0.022, 0.025, 0.028, 1.0)
    shader.inputs["Roughness"].default_value = 0.94
    shader.inputs["Metallic"].default_value = 0.05
    mat["trim_color_id"] = list(color_id)
    return mat


# ---------------------------------------------------------------------------
# High-Poly 2m x 2m Architectural Strip Builders
# ---------------------------------------------------------------------------

def _finalize_strip_object(name, bm, materials, color_id, collection):
    """Convert bmesh to mesh object with planar tile UVs and ColorID attribute."""
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    # Planar tileable UV mapping: X in [-1, 1] -> U in [0, 1], Z in [0, 2] -> V in [0, 1]
    uv_layer = mesh.uv_layers.new(name=TRIM_UV_LAYER)
    mesh.uv_layers.active = uv_layer
    uv_layer.active_render = True
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            uv_layer.uv[li].vector = ((co.x + 1.0) * 0.5, co.z * 0.5)

    # Distinct flat Color ID attribute per strip
    cid_attr = mesh.color_attributes.new(name="ColorID", type="FLOAT_COLOR", domain="POINT")
    rgba = (color_id[0], color_id[1], color_id[2], 1.0)
    for idx in range(len(mesh.vertices)):
        cid_attr.data[idx].color = rgba

    for mat in materials:
        mesh.materials.append(mat)

    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj["trim_strip"] = name
    obj["trim_color_id"] = list(color_id)
    return obj


def _build_base_wall_strip(spec, preset_name, mat, collection):
    """Strip 0 (0.00-0.25): Base masonry / concrete wall with 45-deg beveled courses & seam grooves."""
    z0, z1 = spec["v_min"] * SHEET_SIZE_M, spec["v_max"] * SHEET_SIZE_M
    h = z1 - z0
    bm = bmesh.new()

    # Solid seamless recessed backing slab (ensures 100% ray hits across the band)
    _add_frustum_box(bm, -1.0, 1.0, z0, z1, 0.04, 0.015, bx=0.0, bz=0.0, tile_flush_x=True)

    if preset_name == "brick_historic":
        # 5 coursed ashlar/brick bands with 45-degree beveled mortar joints
        rows = 5
        row_h = h / rows
        gap = 0.008
        for r in range(rows):
            rz0 = z0 + r * row_h + gap * 0.5
            rz1 = z0 + (r + 1) * row_h - gap * 0.5
            cols = 6
            col_w = 2.0 / cols
            stagger = (col_w * 0.5) if (r % 2 == 1) else 0.0
            for c in range(-1, cols + 1):
                bx0 = -1.0 + c * col_w + stagger + gap * 0.5
                bx1 = bx0 + col_w - gap
                cx0, cx1 = max(-1.0, bx0), min(1.0, bx1)
                if cx1 - cx0 > 0.02:
                    flush = (cx0 <= -0.999 or cx1 >= 0.999)
                    _add_frustum_box(bm, cx0, cx1, rz0, rz1, 0.015, -0.016,
                                     bx=0.008 if not flush else 0.0, bz=0.012)
    elif preset_name == "industrial_scifi":
        # Heavy ribbed armor plating with 45-deg chamfered vertical ribs and bolt rows
        cols = 4
        col_w = 2.0 / cols
        for c in range(cols):
            px0 = -1.0 + c * col_w + 0.010
            px1 = -1.0 + (c + 1) * col_w - 0.010
            _add_frustum_box(bm, px0, px1, z0 + 0.012, z1 - 0.012, 0.015, -0.022, bx=0.018, bz=0.018)
            # Horizontal raised reinforcement bar
            _add_frustum_box(bm, px0 + 0.025, px1 - 0.025, z0 + h * 0.40, z0 + h * 0.60,
                             -0.022, -0.040, bx=0.016, bz=0.016)
            for rx in (px0 + 0.055, px1 - 0.055):
                for rz in (z0 + 0.06, z1 - 0.06):
                    _add_beveled_rivet(bm, rx, rz, -0.022, radius=0.014, height=0.010)
    else:
        # Urban poured concrete: 2 horizontal formwork courses with 45-deg reveal grooves & tie-rod dimples
        courses = 2
        ch = h / courses
        for r in range(courses):
            rz0 = z0 + r * ch + 0.009
            rz1 = z0 + (r + 1) * ch - 0.009
            cols = 2
            cw = 2.0 / cols
            for c in range(cols):
                px0 = -1.0 + c * cw + 0.008
                px1 = -1.0 + (c + 1) * cw - 0.008
                _add_frustum_box(bm, px0, px1, rz0, rz1, 0.015, -0.018, bx=0.016, bz=0.016)
                # Subtle precast form-tie bosses
                for fx in (0.22, 0.78):
                    _add_beveled_rivet(bm, px0 + (px1 - px0) * fx, (rz0 + rz1) * 0.5,
                                       -0.018, radius=0.013, height=0.008, segments=10)

    return _finalize_strip_object("Strip_01_BaseWall", bm, [mat], spec["color_id"], collection)


def _build_upper_wall_strip(spec, preset_name, mat, collection):
    """Strip 1 (0.25-0.4375): Upper plaster / architectural precast panels with 45-deg joints."""
    z0, z1 = spec["v_min"] * SHEET_SIZE_M, spec["v_max"] * SHEET_SIZE_M
    h = z1 - z0
    bm = bmesh.new()

    _add_frustum_box(bm, -1.0, 1.0, z0, z1, 0.04, 0.015, bx=0.0, bz=0.0, tile_flush_x=True)

    # 4 seamless architectural precast / plaster panels with 45-deg expansion seams
    cols = 4
    cw = 2.0 / cols
    for c in range(cols):
        px0 = -1.0 + c * cw + 0.008
        px1 = -1.0 + (c + 1) * cw - 0.008
        _add_frustum_box(bm, px0, px1, z0 + 0.010, z1 - 0.010, 0.015, -0.016, bx=0.015, bz=0.015)
        # Inner subtle relief frame
        _add_frustum_box(bm, px0 + 0.045, px1 - 0.045, z0 + 0.055, z1 - 0.055,
                         -0.016, -0.025, bx=0.009, bz=0.009)
        if preset_name == "industrial_scifi":
            # Corner latches
            for rx in (px0 + 0.075, px1 - 0.075):
                _add_beveled_rivet(bm, rx, z0 + h * 0.5, -0.025, radius=0.010, height=0.007, segments=8)

    # Continuous bottom reveal bead
    _add_frustum_box(bm, -1.0, 1.0, z0 + 0.002, z0 + 0.022, 0.015, -0.004,
                     bx=0.0, bz=0.008, tile_flush_x=True)
    return _finalize_strip_object("Strip_02_UpperWall", bm, [mat], spec["color_id"], collection)


def _build_cornice_ledge_strip(spec, preset_name, mat, collection):
    """Strip 2 (0.4375-0.5625): 45-degree beveled stone/concrete cornice & drip ledge."""
    z0, z1 = spec["v_min"] * SHEET_SIZE_M, spec["v_max"] * SHEET_SIZE_M
    h = z1 - z0
    bm = bmesh.new()

    # Recessed wall backing
    _add_frustum_box(bm, -1.0, 1.0, z0, z1, 0.04, 0.015, bx=0.0, bz=0.0, tile_flush_x=True)

    # Lower 45-deg beveled bed molding (drip throat transition)
    _add_frustum_box(bm, -1.0, 1.0, z0 + h * 0.04, z0 + h * 0.28, 0.015, -0.032,
                     bx=0.0, bz=0.024, tile_flush_x=True)

    # Central frieze band with repeating 45-deg beveled dentil blocks / structural brackets
    _add_frustum_box(bm, -1.0, 1.0, z0 + h * 0.24, z0 + h * 0.60, 0.015, -0.022,
                     bx=0.0, bz=0.016, tile_flush_x=True)
    dentils = 10 if preset_name == "brick_historic" else 8
    dw = 2.0 / dentils
    for i in range(dentils):
        dx0 = -1.0 + i * dw + dw * 0.18
        dx1 = -1.0 + (i + 1) * dw - dw * 0.18
        _add_frustum_box(bm, dx0, dx1, z0 + h * 0.26, z0 + h * 0.58, -0.022, -0.056,
                         bx=0.020, bz=0.022)

    # Bold overhanging top cornice crown with prominent 45-degree top & bottom bevels
    _add_frustum_box(bm, -1.0, 1.0, z0 + h * 0.58, z0 + h * 0.96, 0.015, -0.082,
                     bx=0.0, bz=0.036, tile_flush_x=True)
    # Crisp crowning fillet cap
    _add_frustum_box(bm, -1.0, 1.0, z0 + h * 0.72, z0 + h * 0.90, -0.082, -0.098,
                     bx=0.0, bz=0.016, tile_flush_x=True)

    return _finalize_strip_object("Strip_03_CorniceLedge", bm, [mat], spec["color_id"], collection)


def _build_louver_vent_strip(spec, preset_name, metal_mat, plenum_mat, collection):
    """Strip 3 (0.5625-0.6875): Recessed metallic louver vent & slotted grate."""
    z0, z1 = spec["v_min"] * SHEET_SIZE_M, spec["v_max"] * SHEET_SIZE_M
    h = z1 - z0
    bm = bmesh.new()

    # Deep dark plenum backing (material index 1)
    _add_frustum_box(bm, -1.0, 1.0, z0, z1, 0.09, 0.055, bx=0.0, bz=0.0, mat_index=1, tile_flush_x=True)

    # Top and bottom 45-degree beveled perimeter vent rails (material index 0)
    rail_h = h * 0.16
    _add_frustum_box(bm, -1.0, 1.0, z0 + 0.003, z0 + rail_h, 0.055, -0.036,
                     bx=0.0, bz=0.016, mat_index=0, tile_flush_x=True)
    _add_frustum_box(bm, -1.0, 1.0, z1 - rail_h, z1 - 0.003, 0.055, -0.036,
                     bx=0.0, bz=0.016, mat_index=0, tile_flush_x=True)

    # Angled metallic louver slats spanning the recessed opening
    slat_count = 6 if preset_name == "industrial_scifi" else 5
    inner_z0 = z0 + rail_h + 0.008
    inner_z1 = z1 - rail_h - 0.008
    step_z = (inner_z1 - inner_z0) / slat_count
    for s in range(slat_count):
        sz = inner_z0 + (s + 0.5) * step_z
        _add_angled_louver_slat(
            bm, -1.0, 1.0, sz, y_back=0.042, slat_depth=0.058,
            slat_thickness=min(0.014, step_z * 0.42), tilt_rad=0.52, mat_index=0
        )

    # 4 vertical 45-degree beveled divider mullions (periodically tiled across 2m)
    mullions = 4
    mw = 2.0 / mullions
    for i in range(mullions):
        mx = -1.0 + (i + 0.5) * mw
        _add_frustum_box(bm, mx - 0.022, mx + 0.022, z0 + 0.005, z1 - 0.005, 0.045, -0.042,
                         bx=0.014, bz=0.012, mat_index=0)
        for rz in (z0 + rail_h * 0.52, z1 - rail_h * 0.52):
            _add_beveled_rivet(bm, mx, rz, -0.042, radius=0.008, height=0.006, segments=8, mat_index=0)

    return _finalize_strip_object("Strip_04_LouverVent", bm, [metal_mat, plenum_mat], spec["color_id"], collection)


def _build_metal_beam_strip(spec, preset_name, mat, collection):
    """Strip 4 (0.6875-0.8125): Brushed metallic frame/beam with rivets & 45-deg chamfered seams."""
    z0, z1 = spec["v_min"] * SHEET_SIZE_M, spec["v_max"] * SHEET_SIZE_M
    h = z1 - z0
    bm = bmesh.new()

    # Recessed central web plate (high metallic)
    _add_frustum_box(bm, -1.0, 1.0, z0, z1, 0.04, 0.010, bx=0.0, bz=0.0, tile_flush_x=True)

    # Upper & lower heavy 45-degree beveled I-beam flanges
    flange_h = h * 0.24
    _add_frustum_box(bm, -1.0, 1.0, z0 + 0.004, z0 + flange_h, 0.010, -0.058,
                     bx=0.0, bz=0.022, tile_flush_x=True)
    _add_frustum_box(bm, -1.0, 1.0, z1 - flange_h, z1 - 0.004, 0.010, -0.058,
                     bx=0.0, bz=0.022, tile_flush_x=True)

    # Central raised web stiffener strip
    _add_frustum_box(bm, -1.0, 1.0, z0 + h * 0.40, z0 + h * 0.60, 0.010, -0.026,
                     bx=0.0, bz=0.014, tile_flush_x=True)

    # Vertical splice gusset plates with 45-deg chamfers (4 per 2m tile)
    bays = 4
    bw = 2.0 / bays
    for i in range(bays):
        gx = -1.0 + (i + 0.5) * bw
        _add_frustum_box(bm, gx - 0.045, gx + 0.045, z0 + flange_h - 0.006, z1 - flange_h + 0.006,
                         0.010, -0.046, bx=0.018, bz=0.014)
        # Rivet clusters on splice plates
        for rz in (z0 + h * 0.34, z0 + h * 0.50, z0 + h * 0.66):
            _add_beveled_rivet(bm, gx, rz, -0.046, radius=0.011, height=0.008, segments=10)

    # Repeating rivets along both top and bottom flanges (16 per 2m tile = exact periodic tiling)
    rivets = 16
    rw = 2.0 / rivets
    for i in range(rivets):
        rx = -1.0 + (i + 0.5) * rw
        _add_beveled_rivet(bm, rx, z0 + flange_h * 0.52, -0.058, radius=0.010, height=0.008, segments=10)
        _add_beveled_rivet(bm, rx, z1 - flange_h * 0.52, -0.058, radius=0.010, height=0.008, segments=10)

    return _finalize_strip_object("Strip_05_MetalBeam", bm, [mat], spec["color_id"], collection)


def _build_curb_trim_strip(spec, preset_name, curb_mat, pipe_mat, collection):
    """Strip 5 (0.8125-1.00): Weathered curb/parapet coping trim & mounted conduit/hazard pipe strip."""
    z0, z1 = spec["v_min"] * SHEET_SIZE_M, spec["v_max"] * SHEET_SIZE_M
    h = z1 - z0
    bm = bmesh.new()

    # Recessed backing across entire strip
    _add_frustum_box(bm, -1.0, 1.0, z0, z1, 0.04, 0.015, bx=0.0, bz=0.0, mat_index=0, tile_flush_x=True)

    # Lower 58% of strip: 4 weathered 45-degree beveled curb/coping stones with expansion joints
    curb_z0 = z0 + 0.006
    curb_z1 = z0 + h * 0.58
    blocks = 4
    bw = 2.0 / blocks
    for i in range(blocks):
        bx0 = -1.0 + i * bw + 0.007
        bx1 = -1.0 + (i + 1) * bw - 0.007
        _add_frustum_box(bm, bx0, bx1, curb_z0, curb_z1, 0.015, -0.046,
                         bx=0.018, bz=0.024, mat_index=0)
        # Subtle top chamfered wear lip
        _add_frustum_box(bm, bx0 + 0.018, bx1 - 0.018, curb_z1 - 0.055, curb_z1 - 0.012,
                         -0.046, -0.062, bx=0.014, bz=0.014, mat_index=0)

    # Upper 42% of strip: horizontal conduit / drainage pipe + 45-deg beveled mounting collars (material index 1)
    pipe_z = z0 + h * 0.79
    _add_frustum_box(bm, -1.0, 1.0, curb_z1 + 0.008, z1 - 0.008, 0.015, 0.002,
                     bx=0.0, bz=0.010, mat_index=0, tile_flush_x=True)
    _add_horizontal_pipe(bm, -1.0, 1.0, pipe_z, y_center=-0.036, radius=0.036, segments=18, mat_index=1)

    collars = 4
    cw = 2.0 / collars
    for i in range(collars):
        cx = -1.0 + (i + 0.5) * cw
        _add_pipe_collar(bm, cx, pipe_z, y_center=-0.036, radius=0.036, width=0.044, segments=18, mat_index=1)
        # Backing wall bracket plate
        _add_frustum_box(bm, cx - 0.038, cx + 0.038, pipe_z - 0.056, pipe_z + 0.056,
                         0.005, -0.016, bx=0.012, bz=0.012, mat_index=1)

    return _finalize_strip_object("Strip_06_CurbTrim", bm, [curb_mat, pipe_mat], spec["color_id"], collection)


def build_highpoly_trim_scene(preset_name, target_res):
    """Construct the 2m x 2m high-poly strips + periodic X-wrap clones for seamless AO & normal bakes."""
    cfg = PRESET_CONFIGS[preset_name]
    strip_cfgs = cfg["strips"]

    hp_col = bpy.data.collections.new("TrimHighPoly")
    bpy.context.scene.collection.children.link(hp_col)

    spec_by_name = {s["name"]: s for s in STRIP_SPECS}
    mats = {}
    for key in ("base_wall", "upper_wall", "cornice_ledge", "louver_vent", "metal_beam", "curb_trim"):
        mats[key] = _build_strip_material(
            f"HP_{preset_name}_{key}",
            strip_cfgs[key],
            target_res,
            spec_by_name[key]["color_id"],
            add_hazard_stripes=(key == "curb_trim" and cfg.get("hazard_stripe", False)),
        )
    mats["pipe_accent"] = _build_strip_material(
        f"HP_{preset_name}_pipe_accent",
        strip_cfgs["pipe_accent"],
        target_res,
        spec_by_name["curb_trim"]["color_id"],
    )
    mats["plenum"] = _build_dark_plenum_material(spec_by_name["louver_vent"]["color_id"])

    center_strips = [
        _build_base_wall_strip(spec_by_name["base_wall"], preset_name, mats["base_wall"], hp_col),
        _build_upper_wall_strip(spec_by_name["upper_wall"], preset_name, mats["upper_wall"], hp_col),
        _build_cornice_ledge_strip(spec_by_name["cornice_ledge"], preset_name, mats["cornice_ledge"], hp_col),
        _build_louver_vent_strip(spec_by_name["louver_vent"], preset_name, mats["louver_vent"], mats["plenum"], hp_col),
        _build_metal_beam_strip(spec_by_name["metal_beam"], preset_name, mats["metal_beam"], hp_col),
        _build_curb_trim_strip(spec_by_name["curb_trim"], preset_name, mats["curb_trim"], mats["pipe_accent"], hp_col),
    ]

    # Duplicate high-poly strips at X = -2m and X = +2m so AO and Cycles rays wrap seamlessly at U=0 and U=1.
    all_highpoly = list(center_strips)
    for shift_x, tag in ((-SHEET_SIZE_M, "WrapL"), (SHEET_SIZE_M, "WrapR")):
        for src in center_strips:
            dup = src.copy()
            dup.data = src.data
            dup.name = f"{src.name}_{tag}"
            dup.location = (shift_x, 0.0, 0.0)
            hp_col.objects.link(dup)
            all_highpoly.append(dup)

    return all_highpoly, list(mats.values())


def build_lowpoly_bake_plane():
    """Create a clean 1-quad 2m x 2m low-poly bake plane slightly in front of the high-poly strips."""
    bm = bmesh.new()
    y_plane = -0.02
    v0 = bm.verts.new((-1.0, y_plane, 0.0))
    v1 = bm.verts.new((1.0, y_plane, 0.0))
    v2 = bm.verts.new((1.0, y_plane, SHEET_SIZE_M))
    v3 = bm.verts.new((-1.0, y_plane, SHEET_SIZE_M))
    face = bm.faces.new((v0, v1, v2, v3))  # Normal = (0, -1, 0), T = (+1, 0, 0), B = (0, 0, +1)
    face.smooth = False

    mesh = bpy.data.meshes.new("TrimBakePlaneMesh")
    bm.to_mesh(mesh)
    bm.free()

    uv_layer = mesh.uv_layers.new(name=TRIM_UV_LAYER)
    mesh.uv_layers.active = uv_layer
    uv_layer.active_render = True
    uv_coords = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    for li, uv_xy in zip(mesh.polygons[0].loop_indices, uv_coords):
        uv_layer.uv[li].vector = uv_xy

    mat = bpy.data.materials.new("TrimBakeTarget")
    mat.use_nodes = True
    mesh.materials.append(mat)

    obj = bpy.data.objects.new("TrimBakePlane", mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj, mat


# ---------------------------------------------------------------------------
# Headless Cycles Selected-to-Active 5-Pass Baker & Zero-Dep ORM Packer
# ---------------------------------------------------------------------------

def _set_target_image(bake_mat, image):
    tree = bake_mat.node_tree
    nodes = tree.nodes
    tex = next((n for n in nodes if n.type == "TEX_IMAGE" and n.name == "BakeTarget"), None)
    if tex is None:
        tex = nodes.new("ShaderNodeTexImage")
        tex.name = "BakeTarget"
    tex.image = image
    nodes.active = tex
    return tex


def _iter_source_bsdfs(source_materials):
    result = []
    for mat in source_materials:
        if not mat or not mat.use_nodes or not mat.node_tree:
            continue
        tree = mat.node_tree
        output = next((n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
        if output is None:
            output = next((n for n in tree.nodes if n.type == "OUTPUT_MATERIAL"), None)
        bsdf = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if output is not None and bsdf is not None:
            result.append((mat, tree, output, bsdf))
    return result


def _configure_bake_settings(scene, samples):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 2
    scene.cycles.diffuse_bounces = 1
    scene.cycles.glossy_bounces = 1
    scene.cycles.transmission_bounces = 0
    scene.cycles.volume_bounces = 0
    scene.cycles.transparent_max_bounces = 0

    bake = scene.render.bake
    bake.use_selected_to_active = True
    bake.use_cage = False
    bake.cage_extrusion = 0.25
    bake.max_ray_distance = 0.5
    bake.use_clear = True
    bake.margin = 2
    if hasattr(bake, "margin_type"):
        bake.margin_type = "EXTEND"
    bake.normal_space = "TANGENT"
    bake.normal_r = "POS_X"
    bake.normal_g = "POS_Y"
    bake.normal_b = "POS_Z"


def bake_all_passes(highpoly_objs, source_materials, bake_plane, bake_mat, res, ao_samples):
    """Run all 5 Cycles Selected-to-Active bake passes cleanly and restore source shaders."""
    scene = bpy.context.scene
    _select(highpoly_objs + [bake_plane], bake_plane)

    bsdf_entries = _iter_source_bsdfs(source_materials)

    # 1. Base Color (DIFFUSE, Direct=False, Indirect=False, Metallic temporarily forced to 0.0)
    albedo_img = bpy.data.images.new("trim_albedo", width=res, height=res, alpha=False)
    albedo_img.colorspace_settings.name = "sRGB"
    _set_target_image(bake_mat, albedo_img)
    _configure_bake_settings(scene, samples=4)
    scene.render.bake.use_pass_direct = False
    scene.render.bake.use_pass_indirect = False
    scene.render.bake.use_pass_color = True

    saved_metallic = []
    try:
        for _mat, tree, _output, bsdf in bsdf_entries:
            m_in = bsdf.inputs["Metallic"]
            orig_socket = m_in.links[0].from_socket if m_in.is_linked else None
            orig_val = float(m_in.default_value)
            if m_in.is_linked:
                tree.links.remove(m_in.links[0])
            m_in.default_value = 0.0
            saved_metallic.append((tree, m_in, orig_socket, orig_val))

        status = bpy.ops.object.bake(
            type="DIFFUSE",
            pass_filter={"COLOR"},
            use_selected_to_active=True,
            cage_extrusion=0.25,
            max_ray_distance=0.5,
            use_clear=True,
            margin=2,
        )
        if "FINISHED" not in status:
            raise RuntimeError("Cycles failed baking Base Color (DIFFUSE)")
    finally:
        for tree, m_in, orig_socket, orig_val in saved_metallic:
            m_in.default_value = orig_val
            if orig_socket is not None:
                tree.links.new(orig_socket, m_in)

    # 2. Normal (NORMAL, tangent space, Non-Color)
    normal_img = bpy.data.images.new("trim_normal", width=res, height=res, alpha=False)
    normal_img.colorspace_settings.name = "Non-Color"
    _set_target_image(bake_mat, normal_img)
    _configure_bake_settings(scene, samples=4)
    status = bpy.ops.object.bake(
        type="NORMAL",
        normal_space="TANGENT",
        use_selected_to_active=True,
        cage_extrusion=0.25,
        max_ray_distance=0.5,
        use_clear=True,
        margin=2,
    )
    if "FINISHED" not in status:
        raise RuntimeError("Cycles failed baking Normal")

    # 3. Roughness (ROUGHNESS, Non-Color)
    rough_img = bpy.data.images.new("trim_roughness", width=res, height=res, alpha=False)
    rough_img.colorspace_settings.name = "Non-Color"
    _set_target_image(bake_mat, rough_img)
    _configure_bake_settings(scene, samples=4)
    status = bpy.ops.object.bake(
        type="ROUGHNESS",
        use_selected_to_active=True,
        cage_extrusion=0.25,
        max_ray_distance=0.5,
        use_clear=True,
        margin=2,
    )
    if "FINISHED" not in status:
        raise RuntimeError("Cycles failed baking Roughness")

    # 4. Ambient Occlusion (AO, Non-Color, 16 samples)
    ao_img = bpy.data.images.new("trim_ao", width=res, height=res, alpha=False)
    ao_img.colorspace_settings.name = "Non-Color"
    _set_target_image(bake_mat, ao_img)
    _configure_bake_settings(scene, samples=ao_samples)
    status = bpy.ops.object.bake(
        type="AO",
        use_selected_to_active=True,
        cage_extrusion=0.25,
        max_ray_distance=0.5,
        use_clear=True,
        margin=2,
    )
    if "FINISHED" not in status:
        raise RuntimeError("Cycles failed baking Ambient Occlusion")

    # 5. Metallic (EMIT: route each strip's Metallic socket/value directly to Material Output Surface)
    metal_img = bpy.data.images.new("trim_metallic", width=res, height=res, alpha=False)
    metal_img.colorspace_settings.name = "Non-Color"
    _set_target_image(bake_mat, metal_img)
    _configure_bake_settings(scene, samples=4)

    saved_surface = []
    try:
        for _mat, tree, output, bsdf in bsdf_entries:
            surf = output.inputs["Surface"]
            orig_surf = surf.links[0].from_socket if surf.is_linked else None
            emit = tree.nodes.new("ShaderNodeEmission")
            emit.inputs["Strength"].default_value = 1.0
            m_in = bsdf.inputs["Metallic"]
            if m_in.is_linked:
                # Route metallic float/color socket into Emission Color
                tree.links.new(m_in.links[0].from_socket, emit.inputs["Color"])
            else:
                v = float(m_in.default_value)
                emit.inputs["Color"].default_value = (v, v, v, 1.0)
            tree.links.new(emit.outputs["Emission"], surf)
            saved_surface.append((tree, surf, orig_surf, emit))

        status = bpy.ops.object.bake(
            type="EMIT",
            use_selected_to_active=True,
            cage_extrusion=0.25,
            max_ray_distance=0.5,
            use_clear=True,
            margin=2,
        )
        if "FINISHED" not in status:
            raise RuntimeError("Cycles failed baking Metallic via EMIT")
    finally:
        for tree, surf, orig_surf, emit in saved_surface:
            tree.nodes.remove(emit)
            if orig_surf is not None:
                tree.links.new(orig_surf, surf)

    return {
        "albedo": albedo_img,
        "normal": normal_img,
        "roughness": rough_img,
        "ao": ao_img,
        "metallic": metal_img,
    }


def pack_orm_image(ao_img, rough_img, metal_img, preset_name, out_path):
    """Zero-dep ORM channel packer using bpy.data.images pixel buffers: R=AO, G=Roughness, B=Metallic, A=1.0."""
    width, height = ao_img.size
    if tuple(rough_img.size) != (width, height) or tuple(metal_img.size) != (width, height):
        raise ValueError("AO, Roughness, and Metallic images must share identical dimensions")

    total = width * height * 4
    ao_buf = array("f", [0.0]) * total
    rough_buf = array("f", [0.0]) * total
    metal_buf = array("f", [0.0]) * total
    ao_img.pixels.foreach_get(ao_buf)
    rough_img.pixels.foreach_get(rough_buf)
    metal_img.pixels.foreach_get(metal_buf)

    orm_buf = array("f", [1.0]) * total
    for idx in range(0, total, 4):
        ao_v = ao_buf[idx]
        r_v = rough_buf[idx]
        m_v = metal_buf[idx]
        orm_buf[idx] = 0.0 if ao_v < 0.0 else (1.0 if ao_v > 1.0 else ao_v)
        orm_buf[idx + 1] = 0.0 if r_v < 0.0 else (1.0 if r_v > 1.0 else r_v)
        orm_buf[idx + 2] = 0.0 if m_v < 0.0 else (1.0 if m_v > 1.0 else m_v)
        orm_buf[idx + 3] = 1.0

    orm_img = bpy.data.images.new(f"{preset_name}_orm", width=width, height=height, alpha=False)
    orm_img.colorspace_settings.name = "Non-Color"
    orm_img.pixels.foreach_set(orm_buf)
    orm_img.filepath_raw = str(out_path)
    orm_img.file_format = "PNG"
    orm_img.save()
    return orm_img, orm_buf


def compute_bake_qa_metrics(albedo_img, normal_img, orm_buf, res):
    """Compute diagnostic band metrics proving non-black metallic albedo, metallic B>0, and crisp 45-deg bevels."""
    total = res * res * 4
    alb_buf = array("f", [0.0]) * total
    nrm_buf = array("f", [0.0]) * total
    albedo_img.pixels.foreach_get(alb_buf)
    normal_img.pixels.foreach_get(nrm_buf)

    def _band_stats(v_min, v_max):
        y0 = max(0, int(v_min * res))
        y1 = min(res, int(v_max * res))
        count = 0
        alb_sum = 0.0
        ao_sum = 0.0
        rough_sum = 0.0
        metal_sum = 0.0
        metal_max = 0.0
        nrm_g_min = 1.0
        nrm_g_max = 0.0
        for y in range(y0, y1):
            row_off = y * res * 4
            for x in range(0, res, 2):  # 2px stride keeps verification instant even at 4K
                i = row_off + x * 4
                alb_sum += (alb_buf[i] + alb_buf[i + 1] + alb_buf[i + 2]) / 3.0
                ao_sum += orm_buf[i]
                rough_sum += orm_buf[i + 1]
                mv = orm_buf[i + 2]
                metal_sum += mv
                if mv > metal_max:
                    metal_max = mv
                ng = nrm_buf[i + 1]
                if ng < nrm_g_min:
                    nrm_g_min = ng
                if ng > nrm_g_max:
                    nrm_g_max = ng
                count += 1
        denom = max(count, 1)
        return {
            "albedo_mean_luma": round(alb_sum / denom, 4),
            "ao_mean": round(ao_sum / denom, 4),
            "roughness_mean": round(rough_sum / denom, 4),
            "metallic_mean": round(metal_sum / denom, 4),
            "metallic_max": round(metal_max, 4),
            "normal_g_min": round(nrm_g_min, 4),
            "normal_g_max": round(nrm_g_max, 4),
        }

    return {spec["name"]: _band_stats(spec["v_min"], spec["v_max"]) for spec in STRIP_SPECS}


# ---------------------------------------------------------------------------
# 1024x1024 2x2 Diagnostic QA Sheet Renderer (Zero External Deps)
# ---------------------------------------------------------------------------

def _make_label_mesh(name, text, camera, loc, size):
    mat = bpy.data.materials.new(f"{name}_Mat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.72, 0.90, 0.96, 1.0)
    bsdf.inputs["Emission Color"].default_value = (0.72, 0.90, 0.96, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 1.0

    curve = bpy.data.curves.new(name, "FONT")
    curve.body = text
    curve.size = size
    obj = bpy.data.objects.new(name, curve)
    obj.parent = camera
    obj.location = loc
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _render_flat_map_panel(image_path, title, is_srgb, out_png, panel_size=512):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x = panel_size
    scene.render.resolution_y = panel_size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"

    world = bpy.data.worlds.new("FlatQAWorld")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.015, 0.020, 0.028, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    scene.world = world

    # Unit square display plane
    bpy.ops.mesh.primitive_plane_add(size=1.82, location=(0.0, 0.0, 0.0))
    quad = bpy.context.object
    mat = bpy.data.materials.new("FlatMapDisplay")
    mat.use_nodes = True
    tree = mat.node_tree
    nodes = tree.nodes
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    emit = nodes.new("ShaderNodeEmission")
    tex = nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(str(image_path), check_existing=False)
    img.colorspace_settings.name = "sRGB" if is_srgb else "Non-Color"
    tex.image = img
    tree.links.new(tex.outputs["Color"], emit.inputs["Color"])
    tree.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    quad.data.materials.append(mat)

    cam_data = bpy.data.cameras.new("FlatCam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = 2.08
    cam = bpy.data.objects.new("FlatCam", cam_data)
    cam.location = (0.0, 0.0, 3.0)
    scene.collection.objects.link(cam)
    scene.camera = cam

    _make_label_mesh("Header", title, cam, (-0.98, 0.94, -1.0), 0.085)

    scene.render.filepath = str(out_png)
    if "FINISHED" not in bpy.ops.render.render(write_still=True) or not out_png.is_file():
        raise RuntimeError(f"failed rendering QA panel {title}")


def _render_3d_preview_panel(manifest_path, out_png, panel_size=512):
    """Render a 3D lit preview test (wall + column cylinder) mapped with the baked trim sheet + ORM."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.view_settings.view_transform = "AgX"
    scene.render.resolution_x = panel_size
    scene.render.resolution_y = panel_size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"

    world = bpy.data.worlds.new("PreviewWorld")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.06, 0.09, 0.14, 1.0)
    bg.inputs["Strength"].default_value = 0.42
    scene.world = world

    manifest = load_trim_manifest(manifest_path)
    trim_mat = create_trim_orm_material(manifest, blender_grime_preview=False, reuse=False)
    # Multiply ORM Red (AO) into preview Base Color for crisp Cycles QA presentation
    tree = trim_mat.node_tree
    bsdf = tree.nodes.get("Principled BSDF")
    sep = next((n for n in tree.nodes if n.type == "SEPARATE_COLOR"), None)
    if bsdf and sep and bsdf.inputs["Base Color"].is_linked:
        src_col = bsdf.inputs["Base Color"].links[0].from_socket
        mul = tree.nodes.new("ShaderNodeMix")
        mul.data_type = "RGBA"
        mul.blend_type = "MULTIPLY"
        mul.inputs["Factor"].default_value = 0.85
        tree.links.new(src_col, mul.inputs["A"])
        tree.links.new(sep.outputs["Red"], mul.inputs["B"])
        tree.links.new(mul.outputs["Result"], bsdf.inputs["Base Color"])

    # Dark charcoal floor
    bpy.ops.mesh.primitive_plane_add(size=18.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.object
    fmat = bpy.data.materials.new("PreviewFloor")
    fmat.use_nodes = True
    fbsdf = fmat.node_tree.nodes.get("Principled BSDF")
    fbsdf.inputs["Base Color"].default_value = (0.018, 0.022, 0.028, 1.0)
    fbsdf.inputs["Roughness"].default_value = 0.45
    floor.data.materials.append(fmat)

    td = float(manifest.get("texel_density_px_per_m", 1024.0))

    # 1. Stepped architectural test wall displaying all 6 strips stacked cleanly
    z_cursor = 0.0
    for spec in STRIP_SPECS:
        sh = spec["height_m"]
        depth = 0.28 if spec["name"] not in ("cornice_ledge", "metal_beam") else 0.34
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-0.55, 0.15, z_cursor + sh * 0.5))
        block = bpy.context.object
        block.name = f"Preview_{spec['name']}"
        block.scale = (2.0, depth, sh)
        bpy.ops.object.transform_apply(scale=True)
        block.data.materials.append(trim_mat)
        map_faces_to_trim_strip(block, None, spec["name"], manifest, texel_density_px_per_m=td)
        z_cursor += sh

    # 2. Lit 3D cylinder column mapped with the full 0..1 trim sheet to test specular curvature & wrapping
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.42, depth=2.0, location=(1.05, -0.25, 1.0))
    cyl = bpy.context.object
    cyl.name = "Preview_TrimCylinder"
    for p in cyl.data.polygons:
        p.use_smooth = True
    uv_layer = cyl.data.uv_layers.new(name=TRIM_UV_LAYER)
    cyl.data.uv_layers.active = uv_layer
    uv_layer.active_render = True
    for poly in cyl.data.polygons:
        for li in poly.loop_indices:
            co = cyl.data.vertices[cyl.data.loops[li].vertex_index].co
            ang = math.atan2(co.y, co.x)
            u = (ang + math.pi) / (2.0 * math.pi)
            v = (co.z + 1.0) * 0.5
            uv_layer.uv[li].vector = (u, v)
    cyl.data.materials.append(trim_mat)

    # Studio raking lighting to highlight 45-deg normal bevels and metallic sheen
    def _light(name, kind, loc, target, energy, color, size):
        ldata = bpy.data.lights.new(name, kind)
        ldata.energy = energy
        ldata.color = color
        if kind == "AREA":
            ldata.shape = "DISK"
            ldata.size = size
        else:
            ldata.angle = size
        lobj = bpy.data.objects.new(name, ldata)
        lobj.location = loc
        lobj.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(lobj)

    center = Vector((0.15, 0.0, 1.0))
    _light("KeySun", "SUN", (-3.0, -3.5, 4.2), center, 4.2, (1.0, 0.84, 0.68), math.radians(6))
    _light("CoolRim", "AREA", (3.6, 2.2, 3.2), center, 260.0, (0.48, 0.72, 1.0), 1.8)
    _light("FillBounce", "AREA", (-2.8, -2.5, 1.4), center, 110.0, (0.76, 0.85, 1.0), 2.4)

    cam_data = bpy.data.cameras.new("PreviewCam")
    cam_data.lens = 42.0
    cam = bpy.data.objects.new("PreviewCam", cam_data)
    cam.location = (0.32, -3.75, 1.48)
    cam.rotation_euler = (Vector((0.12, 0.0, 1.02)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam

    _make_label_mesh("PreviewLabel", "3D LIT WALL + CYLINDER", cam, (-0.36, 0.34, -0.95), 0.032)

    scene.render.filepath = str(out_png)
    if "FINISHED" not in bpy.ops.render.render(write_still=True) or not out_png.is_file():
        raise RuntimeError("failed rendering 3D lit preview panel")


def render_trim_qa_sheet(albedo_path, normal_path, orm_path, manifest_path, qa_out_path, preset_name, res):
    """Render a 1024x1024 2x2 diagnostic QA contact sheet: Albedo, Normal, ORM, and 3D lit preview."""
    panel_size = 512
    qa_out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".trim-qa-", dir=qa_out_path.parent) as tmp_dir:
        scratch = Path(tmp_dir)
        p_alb = scratch / "p0_albedo.png"
        p_nrm = scratch / "p1_normal.png"
        p_orm = scratch / "p2_orm.png"
        p_3d = scratch / "p3_preview.png"

        _render_flat_map_panel(albedo_path, f"ALBEDO  ({preset_name} {res}px)", True, p_alb, panel_size)
        _render_flat_map_panel(normal_path, "NORMAL  (TANGENT +Y UP)", False, p_nrm, panel_size)
        _render_flat_map_panel(orm_path, "ORM  (R:AO  G:ROUGH  B:METAL)", False, p_orm, panel_size)
        _render_3d_preview_panel(manifest_path, p_3d, panel_size)

        width = panel_size * 2
        merged = array("f", [0.015, 0.020, 0.028, 1.0]) * (width * width)
        stride = panel_size * 4
        for idx, panel_path in enumerate((p_alb, p_nrm, p_orm, p_3d)):
            img = bpy.data.images.load(str(panel_path), check_existing=False)
            pix = array("f", [0.0]) * (panel_size * stride)
            img.pixels.foreach_get(pix)
            px = (idx % 2) * panel_size
            py = panel_size if idx < 2 else 0
            for row in range(panel_size):
                src = row * stride
                dst = ((py + row) * width + px) * 4
                merged[dst:dst + stride] = pix[src:src + stride]
            bpy.data.images.remove(img)

        sheet = bpy.data.images.new("TrimQASheet", width=width, height=width, alpha=False)
        sheet.colorspace_settings.name = "sRGB"
        sheet.pixels.foreach_set(merged)
        sheet.filepath_raw = str(qa_out_path)
        sheet.file_format = "PNG"
        sheet.save()


def main():
    args = parse_args()
    started = time.perf_counter()

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    bpy.context.scene.unit_settings.scale_length = 1.0

    args.out.mkdir(parents=True, exist_ok=True)
    albedo_path = args.out / f"{args.preset}_albedo.png"
    normal_path = args.out / f"{args.preset}_normal.png"
    orm_path = args.out / f"{args.preset}_orm.png"
    qa_path = args.out / f"{args.preset}_trim_qa.png"
    manifest_path = args.out / "trim_manifest.json"

    highpoly_objs, source_materials = build_highpoly_trim_scene(args.preset, args.res)
    bake_plane, bake_mat = build_lowpoly_bake_plane()

    if args.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(args.out / f"{args.preset}_highpoly.blend"))

    baked = bake_all_passes(highpoly_objs, source_materials, bake_plane, bake_mat, args.res, args.ao_samples)

    # Save Albedo and Normal (only 3 final texture files: _albedo, _normal, _orm)
    baked["albedo"].filepath_raw = str(albedo_path)
    baked["albedo"].file_format = "PNG"
    baked["albedo"].save()

    baked["normal"].filepath_raw = str(normal_path)
    baked["normal"].file_format = "PNG"
    baked["normal"].save()

    # Zero-dep ORM channel packing: R=AO, G=Roughness, B=Metallic, A=1.0
    _orm_img, orm_buf = pack_orm_image(baked["ao"], baked["roughness"], baked["metallic"], args.preset, orm_path)
    qa_metrics = compute_bake_qa_metrics(baked["albedo"], baked["normal"], orm_buf, args.res)

    # Texel density standard: 10.24 px/cm (1024 px/m) at 4K, 5.12 px/cm (512 px/m) at 2K, 2.56 px/cm at 1K
    # Sheet native density for 2m sheet is res/2 px/m (and architectural standard maps 4K->1024 px/m, 2K->512 px/m).
    texel_density_px_per_m = int(args.res / 2)
    manifest = {
        "preset": args.preset,
        "description": PRESET_CONFIGS[args.preset]["description"],
        "resolution": args.res,
        "sheet_size_m": SHEET_SIZE_M,
        "texel_density_px_per_m": texel_density_px_per_m,
        "texel_density_px_per_cm": round(texel_density_px_per_m / 100.0, 4),
        "architectural_density_targets_px_per_cm": {"4096": 10.24, "2048": 5.12, "1024": 2.56},
        "orm_channels": {"R": "ao", "G": "roughness", "B": "metallic"},
        "normal_convention": "OpenGL (+X right, +Y up, +Z out)",
        "textures": {
            "albedo": albedo_path.name,
            "normal": normal_path.name,
            "orm": orm_path.name,
            "qa": qa_path.name,
        },
        "strips": {
            spec["name"]: {
                "v_min": spec["v_min"],
                "v_max": spec["v_max"],
                "height_m": spec["height_m"],
                "bevel_polarity": spec["bevel_polarity"],
                "color_id": spec["color_id"],
                "role": spec["role"],
                "qa_stats": qa_metrics[spec["name"]],
            }
            for spec in STRIP_SPECS
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    # Render clean 1024x1024 2x2 QA diagnostic contact sheet
    render_trim_qa_sheet(albedo_path, normal_path, orm_path, manifest_path, qa_path, args.preset, args.res)

    summary = {
        "preset": args.preset,
        "resolution": args.res,
        "out_dir": str(args.out),
        "textures": {
            "albedo": albedo_path.name,
            "normal": normal_path.name,
            "orm": orm_path.name,
            "qa": qa_path.name,
        },
        "manifest": manifest_path.name,
        "metal_beam_qa": qa_metrics["metal_beam"],
        "cornice_ledge_qa": qa_metrics["cornice_ledge"],
        "seconds": round(time.perf_counter() - started, 3),
    }
    print("[TRIM_BAKE_OK]", json.dumps(summary, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
