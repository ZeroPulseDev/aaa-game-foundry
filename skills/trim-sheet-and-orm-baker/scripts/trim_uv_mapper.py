"""Reusable Blender UV mapper, ORM material builder, and vertex-color blender for AAA trim sheets.

Zero external Python pip dependencies: uses only Blender's built-in bpy, bmesh,
mathutils, and Python standard library.
"""

import json
import math
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector, noise


TRIM_UV_LAYER = "TrimSheetUV"
VERTEX_COLOR_ATTR = "Col"
GLTF_OUTPUT_GROUP = "glTF Material Output"


def load_trim_manifest(trim_source):
    """Load and validate a trim_manifest.json from a directory, file path, or dict."""
    if isinstance(trim_source, dict):
        manifest = dict(trim_source)
        base_dir = Path(manifest.get("_base_dir", ".")).resolve()
    else:
        path = Path(trim_source).resolve()
        if path.is_dir():
            manifest_path = path / "trim_manifest.json"
        else:
            manifest_path = path
        if not manifest_path.is_file():
            raise FileNotFoundError(f"trim_manifest.json not found at {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        base_dir = manifest_path.parent

    if "strips" not in manifest or not isinstance(manifest["strips"], dict) or not manifest["strips"]:
        raise ValueError("trim_manifest.json must contain a non-empty 'strips' mapping")

    textures = manifest.get("textures", {})
    resolved_textures = {}
    for key in ("albedo", "normal", "orm", "qa"):
        rel = textures.get(key)
        if rel:
            tex_path = (base_dir / rel).resolve()
            resolved_textures[key] = str(tex_path)
    manifest["_base_dir"] = str(base_dir)
    manifest["resolved_textures"] = resolved_textures
    return manifest


def _ensure_gltf_material_output_group():
    """Ensure the standard Blender glTF 2.0 'glTF Material Output' group exists for ORM AO export."""
    group = bpy.data.node_groups.get(GLTF_OUTPUT_GROUP)
    if group is not None:
        return group
    group = bpy.data.node_groups.new(GLTF_OUTPUT_GROUP, "ShaderNodeTree")
    group.interface.new_socket(name="Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    group.nodes.new("NodeGroupInput")
    return group


def create_trim_orm_material(trim_manifest, name=None, *, blender_grime_preview=False,
                             grime_strength=0.72, wear_strength=0.28, reuse=True):
    """Build or reuse a single shared Principled BSDF material reading Albedo, Normal, and packed ORM.

    ORM channel contract:
        R -> Ambient Occlusion (wired to glTF Material Output Occlusion for single-texture GLB packing)
        G -> Roughness
        B -> Metallic

    When blender_grime_preview is False (default, recommended for glTF/FBX export), the Principled BSDF
    sockets connect directly to the textures so Blender's glTF 2.0 exporter packs Albedo, Normal, and
    the single shared ORM image cleanly while preserving the mesh's 'Col' vertex-color mask for UE5
    and Three.js runtime grime blending.
    """
    manifest = load_trim_manifest(trim_manifest)
    preset = manifest.get("preset", "trim")
    mat_name = name or f"TrimSheet_{preset}_ORM"
    if reuse:
        existing = bpy.data.materials.get(mat_name)
        if existing is not None:
            return existing

    resolved = manifest.get("resolved_textures", {})
    for required in ("albedo", "normal", "orm"):
        tex_file = resolved.get(required)
        if not tex_file or not Path(tex_file).is_file():
            raise FileNotFoundError(f"missing baked trim texture '{required}': {tex_file}")

    material = bpy.data.materials.new(mat_name)
    material.use_nodes = True
    tree = material.node_tree
    nodes = tree.nodes
    links = tree.links.new

    shader = nodes.get("Principled BSDF")
    if shader is None:
        shader = nodes.new("ShaderNodeBsdfPrincipled")
    output = next((n for n in nodes if n.type == "OUTPUT_MATERIAL"), None)
    if output is None:
        output = nodes.new("ShaderNodeOutputMaterial")
    links(shader.outputs["BSDF"], output.inputs["Surface"])

    uv_node = nodes.new("ShaderNodeUVMap")
    uv_node.uv_map = TRIM_UV_LAYER
    uv_node.location = (-900, 0)

    def _load_tex(key, colorspace, loc):
        img = bpy.data.images.load(resolved[key], check_existing=True)
        img.colorspace_settings.name = colorspace
        tex = nodes.new("ShaderNodeTexImage")
        tex.label = key.upper()
        tex.image = img
        tex.extension = "REPEAT"
        tex.location = loc
        links(uv_node.outputs["UV"], tex.inputs["Vector"])
        return tex

    albedo_tex = _load_tex("albedo", "sRGB", (-600, 260))
    orm_tex = _load_tex("orm", "Non-Color", (-600, -40))
    normal_tex = _load_tex("normal", "Non-Color", (-600, -340))

    sep_orm = nodes.new("ShaderNodeSeparateColor")
    sep_orm.label = "Split ORM (R=AO G=Rough B=Metal)"
    sep_orm.location = (-280, -40)
    links(orm_tex.outputs["Color"], sep_orm.inputs["Color"])

    # Standard glTF 2.0 Occlusion node so GLB shares the single ORM texture across AO/Roughness/Metallic.
    gltf_ao = nodes.new("ShaderNodeGroup")
    gltf_ao.node_tree = _ensure_gltf_material_output_group()
    gltf_ao.label = "glTF ORM Occlusion"
    gltf_ao.location = (20, -240)
    links(sep_orm.outputs["Red"], gltf_ao.inputs["Occlusion"])

    normal_map = nodes.new("ShaderNodeNormalMap")
    normal_map.uv_map = TRIM_UV_LAYER
    normal_map.inputs["Strength"].default_value = 1.0
    normal_map.location = (-260, -340)
    links(normal_tex.outputs["Color"], normal_map.inputs["Color"])
    links(normal_map.outputs["Normal"], shader.inputs["Normal"])

    if blender_grime_preview:
        # Optional in-Blender visual preview of ORM AO + vertex-color grime & wear masks.
        vcol = nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = VERTEX_COLOR_ATTR
        vcol.location = (-600, 540)

        sep_vcol = nodes.new("ShaderNodeSeparateColor")
        sep_vcol.location = (-360, 540)
        links(vcol.outputs["Color"], sep_vcol.inputs["Color"])

        # Multiply AO into base albedo for viewport/Cycles depth
        ao_mul = nodes.new("ShaderNodeMix")
        ao_mul.data_type = "RGBA"
        ao_mul.blend_type = "MULTIPLY"
        ao_mul.inputs["Factor"].default_value = 0.85
        ao_mul.location = (-240, 260)
        links(albedo_tex.outputs["Color"], ao_mul.inputs["A"])
        links(sep_orm.outputs["Red"], ao_mul.inputs["B"])

        # Wear modulation via Col.G
        wear_fac = nodes.new("ShaderNodeMath")
        wear_fac.operation = "MULTIPLY"
        wear_fac.use_clamp = True
        wear_fac.inputs[1].default_value = wear_strength
        wear_fac.location = (-160, 480)
        links(sep_vcol.outputs["Green"], wear_fac.inputs[0])

        wear_mix = nodes.new("ShaderNodeMix")
        wear_mix.data_type = "RGBA"
        wear_mix.blend_type = "MIX"
        wear_mix.inputs["B"].default_value = (0.34, 0.32, 0.29, 1.0)
        wear_mix.location = (-40, 320)
        links(wear_fac.outputs["Value"], wear_mix.inputs["Factor"])
        links(ao_mul.outputs["Result"], wear_mix.inputs["A"])

        # Bottom-up ground dampness & grime via Col.R
        grime_fac = nodes.new("ShaderNodeMath")
        grime_fac.operation = "MULTIPLY"
        grime_fac.use_clamp = True
        grime_fac.inputs[1].default_value = grime_strength
        grime_fac.location = (-160, 620)
        links(sep_vcol.outputs["Red"], grime_fac.inputs[0])

        grime_mix = nodes.new("ShaderNodeMix")
        grime_mix.data_type = "RGBA"
        grime_mix.blend_type = "MIX"
        grime_mix.inputs["B"].default_value = (0.045, 0.040, 0.035, 1.0)
        grime_mix.location = (120, 320)
        links(grime_fac.outputs["Value"], grime_mix.inputs["Factor"])
        links(wear_mix.outputs["Result"], grime_mix.inputs["A"])
        links(grime_mix.outputs["Result"], shader.inputs["Base Color"])

        # Damp ground splash lowers roughness smoothly near Z=0
        rough_mix = nodes.new("ShaderNodeMix")
        rough_mix.data_type = "FLOAT"
        rough_mix.inputs["B"].default_value = 0.32
        rough_mix.location = (80, 40)
        links(grime_fac.outputs["Value"], rough_mix.inputs["Factor"])
        links(sep_orm.outputs["Green"], rough_mix.inputs["A"])
        links(rough_mix.outputs["Result"], shader.inputs["Roughness"])
        links(sep_orm.outputs["Blue"], shader.inputs["Metallic"])
    else:
        links(albedo_tex.outputs["Color"], shader.inputs["Base Color"])
        links(sep_orm.outputs["Green"], shader.inputs["Roughness"])
        links(sep_orm.outputs["Blue"], shader.inputs["Metallic"])

    material["foundry_trim_sheet"] = True
    material["foundry_trim_preset"] = preset
    material["foundry_trim_manifest"] = str(Path(manifest["_base_dir"]) / "trim_manifest.json")
    return material


def _face_basis(normal_world, world_verts):
    """Return a right-handed (tangent_u, bitangent_v, is_vertical) basis for a face.

    Enforces bevel polarity: for vertical/sloped architectural faces, bitangent_v
    always aligns upward toward world +Z so 45-degree top/bottom bevels never invert.
    """
    n = normal_world.normalized()
    if abs(n.z) < 0.85:
        # Project world +Z onto face plane -> bitangent_v always points UP.
        up = Vector((0.0, 0.0, 1.0))
        b = up - n * n.dot(up)
        if b.length < 1e-6:
            b = Vector((0.0, 1.0, 0.0))
        b.normalize()
        # Right-handed basis: t x b == n (matches front-facing -Y bake plane where T=+X, B=+Z, N=-Y).
        t = b.cross(n).normalized()
        return t, b, True

    # Horizontal cap/ledge/coping face: align U along the longest face edge.
    best_edge = Vector((1.0, 0.0, 0.0))
    best_len_sq = -1.0
    count = len(world_verts)
    for i in range(count):
        delta = world_verts[(i + 1) % count] - world_verts[i]
        proj = delta - n * delta.dot(n)
        lsq = proj.length_squared
        if lsq > best_len_sq:
            best_len_sq = lsq
            best_edge = proj
    if best_len_sq < 1e-10:
        best_edge = Vector((1.0, 0.0, 0.0))
    t = best_edge.normalized()
    # Keep deterministic horizontal direction (+X / +Y preferred) so adjoining faces align.
    if abs(t.x) >= abs(t.y):
        if t.x < 0.0:
            t = -t
    elif t.y < 0.0:
        t = -t
    # Right-handed: t x b == n -> b = n x t
    b = n.cross(t).normalized()
    return t, b, False


def map_faces_to_trim_strip(obj, face_indices, strip_name, trim_manifest,
                            texel_density_px_per_m=1024, flip_v=False, padding_px=2.0):
    """Project selected faces cleanly onto a horizontal trim strip with locked texel density.

    Args:
        obj: Blender MESH object.
        face_indices: Iterable of polygon indices (or None for all polygons on obj).
        strip_name: Strip identifier defined in trim_manifest["strips"].
        trim_manifest: Loaded manifest dict or path to trim_manifest.json / trim directory.
        texel_density_px_per_m: Locked texel density in pixels per meter (e.g. 1024 = 10.24 px/cm,
            512 = 5.12 px/cm). Horizontal U scales proportionally to real-world metric face width.
        flip_v: Invert vertical V orientation inside the strip band (False preserves upward bevel polarity).
        padding_px: Vertical inset in pixels at top/bottom of strip to prevent mipmap bleeding (default 2px).

    Returns:
        Dict summarizing mapped face count, UV band, and effective texel density.
    """
    if obj is None or obj.type != "MESH":
        raise ValueError("map_faces_to_trim_strip requires a Blender MESH object")
    manifest = load_trim_manifest(trim_manifest)
    strips = manifest["strips"]
    if strip_name not in strips:
        available = ", ".join(sorted(strips.keys()))
        raise KeyError(f"unknown trim strip '{strip_name}'; available: {available}")

    strip = strips[strip_name]
    v_min = float(strip["v_min"])
    v_max = float(strip["v_max"])
    if not (0.0 <= v_min < v_max <= 1.0):
        raise ValueError(f"invalid V bounds [{v_min}, {v_max}] for strip '{strip_name}'")

    resolution = float(manifest.get("resolution", 2048))
    if texel_density_px_per_m is None:
        texel_density_px_per_m = float(manifest.get("texel_density_px_per_m", resolution / 2.0))
    if not math.isfinite(texel_density_px_per_m) or texel_density_px_per_m <= 0.0:
        raise ValueError("texel_density_px_per_m must be finite and positive")

    # 2px mipmap-safe vertical inset (clamped so thin strips remain non-degenerate)
    band_height = v_max - v_min
    pad_v = min(float(padding_px) / resolution, band_height * 0.2)
    v_lo = v_min + pad_v
    v_hi = v_max - pad_v
    v_span = v_hi - v_lo

    # Respect bevel polarity metadata from manifest unless explicitly overridden
    invert_v = bool(flip_v)
    if strip.get("bevel_polarity", "up") == "down":
        invert_v = not invert_v

    bpy.context.view_layer.update()
    mesh = obj.data
    uv_layer = mesh.uv_layers.get(TRIM_UV_LAYER)
    if uv_layer is None:
        uv_layer = mesh.uv_layers.new(name=TRIM_UV_LAYER)
    mesh.uv_layers.active = uv_layer
    uv_layer.active_render = True

    if face_indices is None:
        indices = list(range(len(mesh.polygons)))
    else:
        indices = [int(i) for i in face_indices if 0 <= int(i) < len(mesh.polygons)]
    if not indices:
        return {"mapped_faces": 0, "strip": strip_name, "v_band": [v_lo, v_hi],
                "texel_density_px_per_m": texel_density_px_per_m}

    world_mtx = obj.matrix_world
    normal_mtx = world_mtx.to_3x3().inverted_safe().transposed()
    u_scale = float(texel_density_px_per_m) / resolution

    # Group faces into vertical (world-Z aligned) vs horizontal caps so subdivided walls
    # span the vertical trim band continuously without repeating per sub-quad.
    face_records = []
    vert_v_min = math.inf
    vert_v_max = -math.inf

    for f_idx in indices:
        poly = mesh.polygons[f_idx]
        w_verts = [world_mtx @ mesh.vertices[mesh.loops[li].vertex_index].co for li in poly.loop_indices]
        w_normal = (normal_mtx @ poly.normal).normalized()
        t_axis, b_axis, is_vertical = _face_basis(w_normal, w_verts)
        proj = [(p.dot(t_axis), p.dot(b_axis)) for p in w_verts]
        face_records.append((poly, proj, is_vertical))
        if is_vertical:
            for _, v_m in proj:
                if v_m < vert_v_min:
                    vert_v_min = v_m
                if v_m > vert_v_max:
                    vert_v_max = v_m

    vert_span_m = max(vert_v_max - vert_v_min, 1e-5)

    for poly, proj, is_vertical in face_records:
        if is_vertical:
            v_origin = vert_v_min
            v_denom = vert_span_m
        else:
            local_vs = [v_m for _, v_m in proj]
            v_origin = min(local_vs)
            v_denom = max(max(local_vs) - v_origin, 1e-5)

        for loop_idx, (u_m, v_m) in zip(poly.loop_indices, proj):
            u_coord = u_m * u_scale
            t_norm = max(0.0, min(1.0, (v_m - v_origin) / v_denom))
            v_coord = (v_hi - t_norm * v_span) if invert_v else (v_lo + t_norm * v_span)
            uv_layer.uv[loop_idx].vector = (u_coord, v_coord)

    return {
        "mapped_faces": len(indices),
        "strip": strip_name,
        "v_band": [round(v_lo, 6), round(v_hi, 6)],
        "texel_density_px_per_m": texel_density_px_per_m,
        "texel_density_px_per_cm": round(texel_density_px_per_m / 100.0, 4),
        "uv_layer": uv_layer.name,
    }


def _smoothstep(edge0, edge1, x):
    if edge1 <= edge0:
        return 1.0 if x >= edge1 else 0.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def paint_vertex_blend_colors(obj, *, ground_z=0.0, damp_height=1.6, seed=17,
                              attr_name=VERTEX_COLOR_ATTR):
    """Write the 'Col' vertex-color attribute for UE5 and WebGL grime/wear blending.

    Channels:
        R -> Bottom-up ground dampness & splash grime near Z = ground_z (noise-modulated)
        G -> Procedural noise surface wear / horizontal tiling breakup
        B -> Subtle vertical/micro ambient variation (0.55..1.0)
        A -> 1.0
    """
    if obj is None or obj.type != "MESH":
        raise ValueError("paint_vertex_blend_colors requires a Blender MESH object")

    bpy.context.view_layer.update()
    mesh = obj.data
    color_attr = mesh.color_attributes.get(attr_name)
    if color_attr is None:
        color_attr = mesh.color_attributes.new(name=attr_name, type="FLOAT_COLOR", domain="POINT")
    mesh.color_attributes.active_color = color_attr
    for idx, attr in enumerate(mesh.color_attributes):
        if attr.name == attr_name:
            mesh.color_attributes.render_color_index = idx
            break

    world_mtx = obj.matrix_world
    seed_offset = Vector((seed * 1.37, seed * 2.91, seed * 0.73))
    domain = color_attr.domain

    def _compute_rgba(co_local):
        p = world_mtx @ co_local
        n_macro = noise.noise(p * 0.48 + seed_offset) * 0.5 + 0.5
        n_med = noise.noise(p * 1.65 + seed_offset * 1.7) * 0.5 + 0.5
        n_fine = noise.noise(p * 4.20 + seed_offset * 2.3) * 0.5 + 0.5

        # R: Ground dampness / grime rising organically from Z = ground_z
        z_jitter = ((n_macro * 0.65 + n_med * 0.35) - 0.5) * damp_height * 0.65
        rel_z = (p.z - ground_z) + z_jitter
        grime_r = (1.0 - _smoothstep(0.0, max(damp_height, 0.05), rel_z)) ** 1.15
        # Keep slight residual splash streaks near lower stories
        grime_r = max(0.0, min(1.0, grime_r))

        # G: Procedural noise wear / horizontal tiling breakup
        wear_raw = n_macro * 0.55 + n_med * 0.30 + n_fine * 0.15
        wear_g = _smoothstep(0.32, 0.78, wear_raw)

        # B: Subtle ambient exposure variation
        var_b = max(0.50, min(1.0, 0.60 + 0.40 * n_med))
        return (grime_r, wear_g, var_b, 1.0)

    if domain == "POINT":
        for idx, vert in enumerate(mesh.vertices):
            color_attr.data[idx].color = _compute_rgba(vert.co)
    else:
        for idx, loop in enumerate(mesh.loops):
            color_attr.data[idx].color = _compute_rgba(mesh.vertices[loop.vertex_index].co)

    mesh.update()
    return color_attr.name


def subdivide_for_vertex_blend(obj, cuts=6, *, horizontal_cuts=None, vertical_cuts=None,
                               min_edge_length=0.45, ground_z=0.0, damp_height=1.6, seed=17):
    """Subdivide large modular faces and write the 'Col' vertex-color grime/wear attribute.

    Uses two clean directional passes (horizontal then vertical) on edges exceeding
    min_edge_length so walls acquire a crisp quad grid (e.g. 8x4 subdivisions) without
    inflating narrow mullions or thin edge thicknesses, then paints 'Col':
        R = bottom-up ground dampness/grime near Z=0
        G = procedural noise wear/damage breakup
    """
    if obj is None or obj.type != "MESH":
        raise ValueError("subdivide_for_vertex_blend requires a Blender MESH object")
    if cuts < 0:
        raise ValueError("cuts must be nonnegative")

    bpy.context.view_layer.update()
    mesh = obj.data
    world_rot = obj.matrix_world.to_3x3()

    h_cuts = int(horizontal_cuts) if horizontal_cuts is not None else int(cuts)
    v_cuts = int(vertical_cuts) if vertical_cuts is not None else max(1, int(round(cuts * 0.5))) if cuts > 0 else 0

    if h_cuts > 0 or v_cuts > 0:
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.edges.ensure_lookup_table()

        # Pass 1: subdivide long horizontal edges (creates horizontal vertex-blend columns)
        if h_cuts > 0:
            horiz_edges = []
            for edge in bm.edges:
                delta_w = world_rot @ (edge.verts[1].co - edge.verts[0].co)
                length_w = delta_w.length
                if length_w >= min_edge_length and abs(delta_w.z) < length_w * 0.5:
                    horiz_edges.append(edge)
            if horiz_edges:
                bmesh.ops.subdivide_edges(
                    bm,
                    edges=horiz_edges,
                    cuts=h_cuts,
                    use_grid_fill=True,
                )

        # Pass 2: subdivide long vertical edges (creates vertical height-gradient rows)
        if v_cuts > 0:
            vert_edges = []
            for edge in bm.edges:
                delta_w = world_rot @ (edge.verts[1].co - edge.verts[0].co)
                length_w = delta_w.length
                if length_w >= min_edge_length and abs(delta_w.z) >= length_w * 0.5:
                    vert_edges.append(edge)
            if vert_edges:
                bmesh.ops.subdivide_edges(
                    bm,
                    edges=vert_edges,
                    cuts=v_cuts,
                    use_grid_fill=True,
                )

        bm.to_mesh(mesh)
        bm.free()
        mesh.update()

    paint_vertex_blend_colors(obj, ground_z=ground_z, damp_height=damp_height, seed=seed)
    return {
        "object": obj.name,
        "vertices": len(mesh.vertices),
        "polygons": len(mesh.polygons),
        "color_attribute": VERTEX_COLOR_ATTR,
    }
