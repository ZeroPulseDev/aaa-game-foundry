"""Build a weathered facade, storefront, and detailed roof from one parameter object."""

import argparse
import json
import math
import os
from pathlib import Path
import random
import runpy
import sys

import bmesh
import bpy
from mathutils import Vector

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from hard_surface import add_weighted_bevel
from weathering_shader import apply_weathering


FINISHES = {
    "concrete": ((0.38, 0.34, 0.29), 0.0, 0.68),
    "brick": ((0.31, 0.145, 0.105), 0.0, 0.78),
    "trim": ((0.36, 0.32, 0.27), 0.0, 0.52),
    "metal": ((0.065, 0.075, 0.083), 0.72, 0.31),
    "glass": ((0.92, 0.95, 0.96), 0.0, 0.05),
    "roof": ((0.078, 0.083, 0.080), 0.08, 0.80),
    "interior": ((0.145, 0.125, 0.105), 0.0, 0.64),
    "blind": ((0.34, 0.29, 0.235), 0.24, 0.39),
    "warm": ((0.45, 0.24, 0.105), 0.0, 0.48),
    "cool": ((0.19, 0.30, 0.40), 0.0, 0.49),
}
WEATHERED_ROLES = {"concrete", "brick", "trim", "metal", "roof"}


def add_ao(material):
    tree = material.node_tree
    shader = tree.nodes.get("Principled BSDF")
    color = shader.inputs["Base Color"]
    ao = tree.nodes.new("ShaderNodeVertexColor")
    ao.layer_name = "FoundryAO"
    mix = tree.nodes.new("ShaderNodeMixRGB")
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 1
    if color.is_linked:
        tree.links.new(color.links[0].from_socket, mix.inputs[1])
    else:
        mix.inputs[1].default_value = color.default_value
    tree.links.new(ao.outputs["Color"], mix.inputs[2])
    tree.links.new(mix.outputs["Color"], color)


def _weathering_overrides(weathering, role):
    if isinstance(weathering, dict):
        role_cfg = weathering.get(role)
        if isinstance(role_cfg, dict):
            return role_cfg
    return {}


def finish(role, transparent, weathering=True):
    material = bpy.data.materials.new(f"Architecture {role}")
    material.use_nodes = True
    color, metallic, roughness = FINISHES[role]
    tree = material.node_tree
    shader = tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness
    if role == "glass":
        shader.inputs["IOR"].default_value = 1.52
        if transparent:
            shader.inputs["Transmission Weight"].default_value = 0.98
            material["foundry_glazing"] = True
            if hasattr(material, "use_raytrace_refraction"):
                material.use_raytrace_refraction = True
        else:
            shader.inputs["Base Color"].default_value = (0.064, 0.074, 0.082, 1)
            shader.inputs["Metallic"].default_value = 0.28
        return material
    if role in ("warm", "cool"):
        shader.inputs["Emission Color"].default_value = (
            (1.0, 0.57, 0.24, 1) if role == "warm" else (0.31, 0.69, 1.0, 1)
        )
        shader.inputs["Emission Strength"].default_value = 0.92 if role == "warm" else 0.74
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 38
    ramp = tree.nodes.new("ShaderNodeMapRange")
    ramp.inputs["To Min"].default_value = roughness - 0.07
    ramp.inputs["To Max"].default_value = roughness + 0.08
    tree.links.new(noise.outputs["Fac"], ramp.inputs["Value"])
    tree.links.new(ramp.outputs[0], shader.inputs["Roughness"])
    add_ao(material)
    if weathering and role in WEATHERED_ROLES:
        apply_weathering(material, preset=role, **_weathering_overrides(weathering, role))
    return material


def _resolve_trim_strip(label, role, center, size, story_height):
    """Map an arch_kit building component to the matching strip name in trim_manifest.json."""
    low = label.lower()
    if "vent" in low or "louver" in low:
        return "louver_vent"
    if role == "metal":
        return "metal_beam"
    if role == "glass":
        return "metal_beam"
    if role == "roof":
        return "upper_wall"
    if any(tok in low for tok in ("coping", "plinth", "water table", "curb", "footing")):
        return "curb_trim"
    if role == "trim":
        return "cornice_ledge"
    # Exterior walls (concrete / brick): lower walls use base_wall, upper lintels/spandrels/parapets use upper_wall
    cz = float(center[2]) if center is not None else 0.0
    sz = float(size[2]) if isinstance(size, (tuple, list)) and len(size) >= 3 else 0.0
    if "parapet" in low or (cz > story_height * 0.95 and sz < story_height * 1.15):
        return "upper_wall"
    return "base_wall"


def _apply_modifiers_in_place(obj):
    """Evaluate and bake modifiers (e.g. weighted bevel) into mesh data while preserving UVs and attributes."""
    if not obj.modifiers:
        return
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    new_mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=depsgraph)
    old_mesh = obj.data
    obj.modifiers.clear()
    obj.data = new_mesh
    if old_mesh.users == 0:
        bpy.data.meshes.remove(old_mesh)


def build_building(width=12.0, depth=9.0, floors=4, story_height=3.3, bays=4,
                   storefront=True, hvac=True, transparent_glass=None, materials=None, name="Foundry Building",
                   seed=17, parallax_interiors=None, wall_role="concrete", weathering=True, kitbash_props=None,
                   trim_sheet=None, trim_texel_density=None):
    """Create centered weathered architecture with a grounded footprint. Return its mesh objects."""
    if not all(math.isfinite(value) for value in (width, depth, story_height)):
        raise ValueError("building dimensions must be finite")
    if not (3 <= width <= 100 and 3 <= depth <= 100 and 2.7 <= story_height <= 7
            and type(floors) is int and 1 <= floors <= 24 and type(bays) is int and 1 <= bays <= 20
            and width / bays >= 1.2):
        raise ValueError("unsupported building dimensions, floor count, or bay spacing")
    if wall_role not in ("concrete", "brick"):
        raise ValueError("wall_role must be 'concrete' or 'brick'")
    config = {} if materials is None else materials
    if not isinstance(config, dict) or config.keys() - FINISHES.keys():
        raise ValueError("materials must map architectural finish names to PBR helper options")
    if any(not isinstance(settings, dict) or settings.get("mapping", "BOX") != "BOX"
           for settings in config.values()):
        raise ValueError("architecture finish overrides use metric Box projection")

    # Optional shared Trim Sheet + ORM workflow (1 material draw call across modular buildings)
    trim_manifest = None
    trim_material = None
    trim_mapper = None
    trim_td = None
    trim_single_material = False
    if trim_sheet is not None:
        trim_path = Path(trim_sheet).resolve()
        sibling_trim = Path(__file__).resolve().parents[2] / "trim-sheet-and-orm-baker/scripts/trim_uv_mapper.py"
        mapper_file = Path(os.environ.get("FOUNDRY_TRIM_SCRIPT", sibling_trim))
        if not mapper_file.is_file():
            raise ValueError("install trim-sheet-and-orm-baker beside aaa-game-director or set FOUNDRY_TRIM_SCRIPT")
        trim_mapper = runpy.run_path(str(mapper_file))
        trim_manifest = trim_mapper["load_trim_manifest"](trim_path)
        trim_material = trim_mapper["create_trim_orm_material"](
            trim_manifest, blender_grime_preview=False, reuse=True
        )
        trim_td = float(trim_texel_density or trim_manifest.get("texel_density_px_per_m", 1024.0))
        if transparent_glass is None and parallax_interiors is None and "glass" not in config:
            transparent_glass = False
            trim_single_material = True

    if transparent_glass is None:
        transparent_glass = "glass" not in config
    if transparent_glass and "glass" in config:
        raise ValueError("transparent glazing uses the supplied glass finish")
    if parallax_interiors is not None:
        parallax_interiors = Path(parallax_interiors).resolve()
        if not parallax_interiors.is_file():
            raise ValueError("parallax_interiors must reference a baked room metadata JSON")
        sibling = Path(__file__).resolve().parents[2] / "parallax-interior-baker/scripts/bake_parallax_room.py"
        baker_file = Path(os.environ.get("FOUNDRY_PARALLAX_SCRIPT", sibling))
        if not baker_file.is_file():
            raise ValueError("install parallax-interior-baker beside aaa-game-director or set FOUNDRY_PARALLAX_SCRIPT")
        baker = runpy.run_path(str(baker_file))
    library = {} if trim_single_material else {
        role: finish(role, transparent_glass, weathering=weathering) for role in FINISHES
    }
    scripts_dir = str(Path(__file__).resolve().parents[1] / "scripts")
    if config:
        sys.path.insert(0, scripts_dir)
        try:
            from pbr_fetcher import apply_pbr_material, prepare_box_uv
        finally:
            sys.path.pop(0)
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    objects = []

    trim_roles = {wall_role, "trim", "metal", "roof"}
    if trim_single_material:
        trim_roles.update({"glass", "interior", "blind", "warm", "cool"})

    def part(label, role, center, size, ao=0.94, pipe=None, bevel=True, bevel_width=None,
             segments=12, rotation=None):
        bm = bmesh.new()
        if pipe is None:
            bmesh.ops.create_cube(bm, size=2)
            for vertex in bm.verts:
                for axis in range(3):
                    vertex.co[axis] *= size[axis] / 2
        else:
            start, end = map(Vector, pipe)
            direction = end - start
            track = direction.to_track_quat("Z", "Y")
            center = (start + end) / 2
            bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segments,
                                  radius1=size, radius2=size, depth=direction.length)
            for vertex in bm.verts:
                vertex.co = track @ vertex.co
        mesh = bpy.data.meshes.new(label)
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(label, mesh)
        collection.objects.link(obj)
        obj.location = center
        if rotation is not None:
            obj.rotation_euler = rotation

        use_trim = trim_material is not None and role in trim_roles and role not in config
        if use_trim:
            # Subdivide large modular wall/roof panels (8x4 quad grid) before bevels for smooth Col vertex blending
            if pipe is None and role in (wall_role, "roof") and max(size) >= 1.2:
                trim_mapper["subdivide_for_vertex_blend"](
                    obj,
                    cuts=6,
                    horizontal_cuts=7,
                    vertical_cuts=3,
                    min_edge_length=0.55,
                    ground_z=0.0,
                    damp_height=1.6,
                    seed=seed,
                )
            if bevel:
                edge_width = min(size) * 0.18 if pipe is None else size * 0.15
                target_width = min(bevel_width or 0.012, edge_width)
                add_weighted_bevel(obj, width=max(0.002, target_width))
                _apply_modifiers_in_place(obj)
            else:
                obj["foundry_beveled"] = True
            obj.data.materials.clear()
            obj.data.materials.append(trim_material)
            strip_name = _resolve_trim_strip(label, role, center, size, story_height)
            trim_mapper["map_faces_to_trim_strip"](
                obj,
                face_indices=None,
                strip_name=strip_name,
                trim_manifest=trim_manifest,
                texel_density_px_per_m=trim_td,
                flip_v=False,
            )
            trim_mapper["paint_vertex_blend_colors"](
                obj,
                ground_z=0.0,
                damp_height=1.6,
                seed=seed,
            )
            obj["foundry_trim_strip"] = strip_name
            objects.append(obj)
            return obj

        shading = mesh.color_attributes.new(name="FoundryAO", type="FLOAT_COLOR", domain="POINT")
        heights = [vertex.co.z for vertex in mesh.vertices]
        minimum, maximum = min(heights), max(heights)
        for index, height in enumerate(heights):
            value = ao - 0.09 * (maximum - height) / max(maximum - minimum, 0.001)
            shading.data[index].color = (value, value, value, 1)
        if role in config and not library[role].get("polyhaven_asset"):
            library[role] = apply_pbr_material(obj, **config[role])
            add_ao(library[role])
            if weathering and role in WEATHERED_ROLES:
                apply_weathering(library[role], preset=role, **_weathering_overrides(weathering, role))
        else:
            if role in config:
                prepare_box_uv(obj, config[role].get("real_world_scale_m", 2.0))
            mesh.materials.append(library[role])
        if bevel:
            edge_width = min(size) * 0.18 if pipe is None else size * 0.15
            target_width = min(bevel_width or 0.012, edge_width)
            add_weighted_bevel(obj, width=max(0.002, target_width))
        else:
            obj["foundry_beveled"] = True
        if role == "glass" and transparent_glass:
            obj["foundry_glazing"] = True
        objects.append(obj)
        return obj

    def glazing(label, x, y, bottom, width, height, brightness, tint):
        if parallax_interiors is None:
            part(label, "glass", (x, y, bottom + height / 2), (width, 0.022, height), bevel=False)
            return
        obj = baker["window_plane"](f"Parallax {label}", width, height, (x, y, bottom), collection)
        obj["parallax_metadata"] = parallax_interiors.name
        baker["apply_parallax_material"](obj, parallax_interiors, brightness=brightness, tint=tint)
        objects.append(obj)

    front = -depth / 2
    facade = front + 0.71
    roof = floors * story_height
    bay_width = width / bays
    exterior_x = width / 2 - 0.15
    part("Ground plinth", "trim", (0, 0, 0.065), (width, depth, 0.13), bevel_width=0.016)
    part("Rear concrete wall", wall_role, (0, depth / 2 - 0.14, roof / 2), (width - 0.30, 0.28, roof))
    # Rear horizontal precast reveal bands to break up flat back elevation
    for level in range(1, floors):
        band_z = level * story_height - 0.08
        part("Rear belt course", "trim", (0, depth / 2 - 0.015, band_z),
             (width - 0.56, 0.03, 0.14), bevel_width=0.012)
    rng = random.Random(seed)
    for side in (-1, 1):
        wall_x = side * (exterior_x - 0.13)
        outer_wall_x = side * exterior_x
        part("Side concrete wall", wall_role, (wall_x, 0.18, roof / 2), (0.26, depth - 0.36, roof))
        # Side architectural reveal stringcourses & plinth water-table ledge
        part("Side water table", "trim", (outer_wall_x + side * 0.035, 0.18, 0.21),
             (0.07, depth - 0.96, 0.14), bevel_width=0.014)
        for level in range(1, floors):
            band_z = level * story_height - 0.08
            part("Side belt course", "trim", (outer_wall_x + side * 0.032, 0.18, band_z),
                 (0.064, depth - 0.96, 0.15), bevel_width=0.014)
            part("Side drip ledge", "metal", (outer_wall_x + side * 0.045, 0.18, band_z + 0.082),
                 (0.042, depth - 0.96, 0.022), bevel=False)

        # Recessed side mechanical louver vent on upper level (breaks up large flat side wall)
        vent_z = (floors - 1) * story_height + story_height * 0.56
        vent_y = depth * 0.05
        vent_w, vent_h = min(0.92, depth * 0.16), 0.58
        part("Side vent backing", "interior", (outer_wall_x + side * 0.006, vent_y, vent_z),
             (0.016, vent_w - 0.08, vent_h - 0.08), ao=0.62, bevel=False)
        for edge in (-1, 1):
            part("Side vent jamb", "metal", (outer_wall_x + side * 0.038, vent_y + edge * (vent_w / 2 - 0.024), vent_z),
                 (0.078, 0.048, vent_h), bevel_width=0.010)
            part("Side vent rail", "metal", (outer_wall_x + side * 0.038, vent_y, vent_z + edge * (vent_h / 2 - 0.024)),
                 (0.078, vent_w - 0.096, 0.048), bevel_width=0.010)
        for slat in range(5):
            sz = vent_z - vent_h * 0.34 + slat * (vent_h * 0.68 / 4)
            part("Side vent louver", "metal", (outer_wall_x + side * 0.034, vent_y, sz),
                 (0.056, vent_w - 0.10, 0.022), bevel=False, rotation=(0.0, side * 0.42, 0.0))

        # Ground-floor wall-mounted electrical meter box + armored bulkhead sconce on +X side
        if side == 1:
            box_y = depth * -0.10
            box_z = 1.48
            part("Utility meter box", "metal", (outer_wall_x + 0.062, box_y, box_z),
                 (0.115, 0.38, 0.52), bevel_width=0.014)
            part("Utility box bezel", "trim", (outer_wall_x + 0.118, box_y, box_z + 0.02),
                 (0.018, 0.30, 0.38), bevel_width=0.005)
            part("Utility conduit feed", "metal", None, 0.018,
                 pipe=((outer_wall_x + 0.048, box_y - 0.08, 0.14),
                       (outer_wall_x + 0.048, box_y - 0.08, box_z - 0.25)), bevel=False, segments=8)
            # Bulkhead industrial wall light above meter
            lamp_z = 2.42
            part("Bulkhead housing", "metal", (outer_wall_x + 0.052, box_y, lamp_z),
                 (0.095, 0.24, 0.14), bevel_width=0.014)
            part("Bulkhead diffuser", "warm", (outer_wall_x + 0.095, box_y, lamp_z),
                 (0.024, 0.18, 0.085), bevel=False)

        for y in (facade + 0.08, depth / 2 - 0.32):
            x = side * (width / 2 - 0.20)
            part("Corner pilaster", "trim", (x, y, roof / 2), (0.34, 0.36, roof), bevel_width=0.016)
            part("Pilaster footing", wall_role, (x, y, 0.22), (0.40, 0.48, 0.36), bevel_width=0.016)
            part("Pilaster cap", "trim", (x, y, roof - 0.10), (0.40, 0.48, 0.19), bevel_width=0.016)
        for y, radius, label in ((depth * 0.24, 0.052, "Rain downspout"),
                                 (depth * -0.10, 0.024, "Service conduit")):
            x = side * (exterior_x + 0.066)
            top = roof - 0.23 if radius > 0.04 else roof - story_height * 0.39
            part(label, "metal", None, radius, pipe=((x, y, 0.43), (x, y, top)), bevel=False)
            part(f"{label} return", "metal", None, radius,
                 pipe=((x, y, top), (wall_x, y, min(roof - 0.05, top + 0.14))), bevel=False)
            if radius > 0.04:
                # Rainwater collector leader head box at top of downspout
                part("Downspout collector box", "metal", (side * (exterior_x + 0.062), y, top + 0.05),
                     (0.135, 0.24, 0.20), bevel_width=0.012)
                part("Downspout shoe", "metal", None, radius,
                     pipe=((x, y, 0.43), (x, y - 0.20, 0.22)), bevel=False)
            for level in range(floors):
                z = level * story_height + 0.61
                if z < top:
                    part(f"{label} bracket", "metal", (side * (exterior_x + 0.026), y, z),
                         (0.15, radius * 2.55, 0.048), bevel_width=0.008)
                    part(f"{label} collar", "metal", (x, y, z),
                         (radius * 2.35, radius * 2.35, 0.056), bevel_width=0.008)

    def bay_opening(bay):
        x = -width / 2 + (bay + 0.5) * bay_width
        left = 0.41 if bay == 0 else 0.16
        right = 0.41 if bay == bays - 1 else 0.16
        return x + (left - right) / 2, bay_width - left - right

    def room(x, width, lower, upper, glass_y, is_door, role):
        height = upper - lower
        midpoint = (lower + upper) / 2
        depth = 0.40
        backing_y = glass_y + 0.022 + depth
        lining_y = glass_y + 0.022 + depth / 2
        part("Recessed room back", "interior", (x, backing_y + 0.017, midpoint),
             (width, 0.034, height), 0.77, bevel=False)
        for edge in (-1, 1):
            part("Room reveal", "interior", (x + edge * (width / 2 - 0.019), lining_y, midpoint),
                 (0.038, depth, height), 0.78, bevel=False)
            part("Room lining", "interior", (x, lining_y, midpoint + edge * (height / 2 - 0.016)),
                 (width - 0.076, depth, 0.032), 0.83, bevel=False)
        if is_door and role == "interior":
            role = "warm"
        if role != "interior":
            offset = rng.uniform(-0.14, 0.14) * width
            part("Interior light card", role, (x + offset, backing_y - 0.013, lower + height * 0.63),
                 (width * rng.uniform(0.56, 0.74), 0.024, height * 0.62), bevel=False)
        if not is_door:
            slats = rng.randint(5, 11)
            for index in range(slats):
                z = upper - 0.12 - index * min(height * 0.07, 0.105)
                part("Venetian blind slat", "blind", (x, glass_y + 0.097, z),
                     (width - 0.105, 0.056, 0.026), 0.88, bevel=False)

    for level in range(floors):
        base = level * story_height
        shop = level == 0 and storefront
        sill = 0.30 if shop else 0.78
        head = story_height - 0.28 if shop else story_height - 0.46
        frame_width = width - 0.36
        part("Lintel", wall_role, (0, facade + 0.16, base + (head + story_height) / 2),
             (frame_width, 0.32, story_height - head), bevel_width=0.014)
        if shop:
            door_x, door_width = bay_opening(bays // 2)
            for start, end in ((-frame_width / 2, door_x - door_width / 2),
                               (door_x + door_width / 2, frame_width / 2)):
                if end - start > 0.07:
                    part("Storefront plinth", wall_role, ((start + end) / 2, facade + 0.16, sill / 2),
                         (end - start, 0.32, sill), bevel_width=0.014)
        else:
            part("Spandrel", wall_role, (0, facade + 0.16, base + sill / 2), (frame_width, 0.32, sill),
                 bevel_width=0.014)
        for seam in range(bays + 1):
            offset = -width / 2 + seam * bay_width
            offset = max(-width / 2 + 0.26, min(width / 2 - 0.26, offset))
            part("Concrete pier", "trim", (offset, facade + 0.16, base + (sill + head) / 2),
                 (0.32, 0.32, head - sill), bevel_width=0.016)
        lights = []
        while len(lights) < bays:
            group = ["warm", "cool", "interior"]
            rng.shuffle(group)
            lights.extend(group)
        for bay in range(bays):
            x, opening = bay_opening(bay)
            is_door = shop and bay == bays // 2
            lower = base + (0.135 if is_door else sill)
            upper = base + head
            z = (lower + upper) / 2
            height = upper - lower
            glass_y = facade + (0.30 if is_door else 0.22)
            brightness, tint = 1.0, (1.0, 1.0, 1.0)
            if parallax_interiors is None:
                if not trim_single_material:
                    room(x, opening, lower, upper, glass_y, is_door, lights[bay])
            else:
                tint = {"warm": (1.0, 0.84, 0.69), "cool": (0.68, 0.84, 1.0),
                        "interior": (0.85, 0.88, 0.92)}[lights[bay]]
                brightness = rng.uniform(0.70, 1.20) * (0.58 if lights[bay] == "interior" else 1.0)
            if is_door:
                for side in (-1, 1):
                    leaf = x + side * opening / 4
                    glazing("Recessed glass door", leaf, glass_y, lower + 0.02, opening / 2 - 0.025,
                            height - 0.040, brightness, tint)
                    part("Door center stile", "metal", (x + side * 0.025, glass_y - 0.025, z),
                         (0.047, 0.052, height - 0.070))
                    bar = opening * 0.30
                    part("Door push bar", "metal", (leaf, glass_y - 0.12, lower + 0.98),
                         (bar, 0.044, 0.040))
                    for end in (-1, 1):
                        part("Push bar mount", "metal", (leaf + end * bar * 0.41, glass_y - 0.071, lower + 0.98),
                             (0.030, 0.078, 0.035), bevel=False)
                canopy_z = upper - 0.20
                part("Entrance awning", "metal", (x, front + 0.40, canopy_z), (opening + 0.15, 0.80, 0.105),
                     bevel_width=0.014)
                part("Awning drip edge", "trim", (x, front + 0.026, canopy_z - 0.045),
                     (opening + 0.15, 0.045, 0.064), bevel_width=0.010)
                for edge in (-1, 1):
                    p = x + edge * opening * 0.41
                    part("Awning tension rod", "metal", None, 0.015,
                         pipe=((p, front + 0.13, canopy_z + 0.05), (p, facade + 0.035, upper + 0.10)),
                         bevel=False)
            else:
                glazing("Recessed glazing", x, glass_y, lower, opening, height, brightness, tint)
                part("Projecting concrete window sill", "trim", (x, facade - 0.045, lower - 0.044),
                     (opening + 0.105, 0.39, 0.092), bevel_width=0.014)
                part("Window head drip cap", "metal", (x, facade - 0.015, upper + 0.022),
                     (opening + 0.08, 0.09, 0.032), bevel_width=0.006)
            for edge in (-1, 1):
                part("Jamb", "metal", (x + edge * (opening / 2 - 0.033), glass_y - 0.031, z),
                     (0.066, 0.082, height))
                part("Window rail", "metal", (x, glass_y - 0.031, z + edge * (height / 2 - 0.032)),
                     (opening - 0.132, 0.082, 0.064))
            if not is_door:
                part("Vertical mullion", "metal", (x, glass_y - 0.031, z), (0.047, 0.075, height - 0.128))
                part("Transom", "metal", (x, glass_y - 0.031, z + height * 0.21),
                     (opening - 0.132, 0.074, 0.05))
        part("Floor belt course", "trim", (0, facade - 0.015, base + story_height - 0.08),
             (frame_width, 0.23, 0.14), bevel_width=0.016)
        part("Belt course flashing", "metal", (0, facade - 0.035, base + story_height - 0.002),
             (frame_width + 0.02, 0.19, 0.022), bevel=False)

    hatch_y = depth * 0.24
    hatch_half = 0.35
    y_min, y_max = facade, depth / 2 - 0.12
    for start, end in ((y_min, hatch_y - hatch_half), (hatch_y + hatch_half, y_max)):
        part("Roof slab", "roof", (0, (start + end) / 2, roof - 0.09), (width - 0.20, end - start, 0.18))
    for sign in (-1, 1):
        part("Roof beside access opening", "roof", (sign * (width / 2 - 0.10 + hatch_half) / 2, hatch_y, roof - 0.09),
             (width / 2 - 0.10 - hatch_half, hatch_half * 2, 0.18))
        part("Roof hatch curb", "metal", (sign * 0.36, hatch_y, roof + 0.10), (0.092, 0.80, 0.20), bevel_width=0.012)
        part("Roof hatch curb", "metal", (0, hatch_y + sign * 0.36, roof + 0.10), (0.66, 0.092, 0.20), bevel_width=0.012)
        part("Roof hatch counter-flashing", "metal", (sign * 0.42, hatch_y, roof + 0.028),
             (0.05, 0.88, 0.056), bevel=False)
        part("Roof access ladder stile", "metal", (sign * 0.19, hatch_y + 0.23, roof - 0.49),
             (0.035, 0.050, 1.48))
        # Hydraulic gas struts supporting raised hatch cover
        part("Hatch hydraulic strut", "metal", None, 0.014,
             pipe=((sign * 0.33, hatch_y + 0.06, roof + 0.18), (sign * 0.33, hatch_y - 0.35, roof + 0.56)),
             bevel=False, segments=8)
    for step in range(6):
        part("Roof access ladder rung", "metal", (0, hatch_y + 0.23, roof - 1.09 + step * 0.235),
             (0.39, 0.049, 0.029), bevel=False)
    part("Raised roof hatch cover", "metal", (0, hatch_y - 0.39, roof + 0.54), (0.82, 0.068, 0.74), bevel_width=0.014)
    part("Roof hatch cover lip", "metal", (0, hatch_y - 0.35, roof + 0.535), (0.85, 0.032, 0.76), bevel_width=0.008)
    part("Roof hatch cover stiffener", "trim", (0, hatch_y - 0.43, roof + 0.73), (0.64, 0.032, 0.048), bevel_width=0.008)
    # Safety grab post next to hatch
    part("Hatch safety grab post", "metal", None, 0.022,
         pipe=((0.50, hatch_y + 0.34, roof), (0.50, hatch_y + 0.34, roof + 0.78)), bevel=False, segments=8)
    part("Hatch grab return", "metal", None, 0.022,
         pipe=((0.50, hatch_y + 0.34, roof + 0.78), (0.34, hatch_y + 0.34, roof + 0.78)), bevel=False, segments=8)

    for side in (-1, 1):
        height = 0.66 if side > 0 else 0.80
        part("Side parapet", "trim", (side * (width / 2 - 0.12), (y_min + y_max) / 2, roof + height / 2),
             (0.24, y_max - y_min, height), bevel_width=0.016)
        part("Side parapet coping", "metal", (side * (width / 2 - 0.13), (y_min + y_max) / 2, roof + height + 0.022),
             (0.26, y_max - y_min, 0.044), bevel_width=0.010)
        part("Roof perimeter flashing", "metal",
             (side * (width / 2 - 0.27), (y_min + y_max) / 2, roof + 0.026),
             (0.11, y_max - y_min - 0.16, 0.052), bevel_width=0.008)
    for x, length, y, height in ((0, width, depth / 2 - 0.14, 0.92),
                                 (0, width, facade + 0.12, 0.62),
                                 (-width * 0.36, width * 0.23, facade + 0.12, 0.87),
                                 (width * 0.36, width * 0.23, facade + 0.12, 0.79)):
        base = 0.62 if height in (0.87, 0.79) else 0
        part("Stepped parapet", wall_role, (x, y, roof + (base + height - 0.075) / 2),
             (length, 0.22, height - 0.075 - base), bevel_width=0.014)
        part("Precast parapet coping", "trim", (x, y, roof + height - 0.0375), (length, 0.28, 0.075),
             bevel_width=0.016)

    if hvac:
        for index in (-1, 1):
            x = index * width * 0.23
            # Stepped beveled concrete inertia pad + 4 vibration-isolation rails
            part("HVAC inertia pad", wall_role, (x, 0.0, roof + 0.085), (1.18, 1.06, 0.17), bevel_width=0.018)
            for rail_x in (-0.42, 0.42):
                part("HVAC isolation rail", "metal", (x + rail_x, 0.0, roof + 0.195),
                     (0.09, 0.92, 0.055), bevel_width=0.010)
            # Multi-panel beveled industrial chiller cabinet + overhanging rain cap
            part("HVAC cabinet", "metal", (x, 0.0, roof + 0.485), (0.98, 0.88, 0.53), bevel_width=0.018)
            part("HVAC rain cap", "trim", (x, 0.0, roof + 0.768), (1.05, 0.95, 0.044), bevel_width=0.012)
            # Corner reinforcement ribs + recessed service panel door
            for sx in (-0.475, 0.475):
                for sy in (-0.425, 0.425):
                    part("HVAC corner post", "metal", (x + sx, sy, roof + 0.485),
                         (0.055, 0.055, 0.54), bevel_width=0.010)
            part("HVAC service panel", "trim", (x + index * 0.492, 0.04, roof + 0.47),
                 (0.024, 0.52, 0.38), bevel_width=0.008)
            part("HVAC panel latch", "metal", (x + index * 0.512, -0.15, roof + 0.48),
                 (0.022, 0.035, 0.09), bevel=False)
            # Intake louver hood + angled slats
            part("HVAC louver frame", "metal", (x, -0.455, roof + 0.475), (0.86, 0.065, 0.42), bevel_width=0.012)
            for slat in range(5):
                part("HVAC louver slat", "trim", (x, -0.472, roof + 0.325 + 0.074 * slat),
                     (0.79, 0.048, 0.022), bevel=False, rotation=(0.42, 0.0, 0.0))
            # Top circular exhaust fan shroud, recessed cavity, hub, blades, and safety crossbars
            shroud_z0 = roof + 0.785
            shroud_z1 = roof + 0.88
            part("HVAC fan shroud", "metal", None, 0.33,
                 pipe=((x, 0.0, shroud_z0), (x, 0.0, shroud_z1)), bevel=True, bevel_width=0.010, segments=16)
            part("HVAC fan plenum", "interior", None, 0.285,
                 pipe=((x, 0.0, shroud_z0 + 0.01), (x, 0.0, shroud_z1 - 0.008)), ao=0.45, bevel=False, segments=16)
            part("HVAC fan hub", "metal", None, 0.075,
                 pipe=((x, 0.0, shroud_z0 + 0.015), (x, 0.0, shroud_z1 - 0.018)), bevel=False, segments=10)
            for blade_idx in range(4):
                angle = blade_idx * (math.pi / 2) + 0.35
                bx = x + math.cos(angle) * 0.145
                by = math.sin(angle) * 0.145
                part("HVAC fan blade", "trim", (bx, by, shroud_z1 - 0.035),
                     (0.20, 0.055, 0.012), bevel=False, rotation=(0.35, 0.0, angle))
            for bar_rot in (0.0, math.pi / 2):
                part("HVAC grille bar", "metal", (x, 0.0, shroud_z1 + 0.006),
                     (0.64, 0.016, 0.014), bevel=False, rotation=(0.0, 0.0, bar_rot))
            # Flanged supply ductwork + collar flanges + elbow + roof stanchions + disconnect box
            duct_z = roof + 0.46
            part("HVAC duct collar", "metal", (x, 0.455, duct_z), (0.24, 0.06, 0.24), bevel_width=0.010)
            part("Roof duct", "metal", None, 0.066,
                 pipe=((x, 0.46, duct_z), (x, 1.02, duct_z)), bevel=False, segments=12)
            part("Duct flange mid", "trim", (x, 0.74, duct_z), (0.165, 0.036, 0.165), bevel_width=0.008)
            part("Duct elbow joint", "metal", (x, 1.02, duct_z), (0.165, 0.165, 0.165), bevel_width=0.018)
            part("Duct riser", "metal", None, 0.066,
                 pipe=((x, 1.02, duct_z), (x, 1.02, roof + 0.02)), bevel=False, segments=12)
            part("Duct roof boot", "trim", (x, 1.02, roof + 0.05), (0.24, 0.24, 0.10), bevel_width=0.012)
            part("Duct stanchion", "metal", (x, 0.74, roof + (duct_z - roof) / 2 - 0.03),
                 (0.045, 0.045, duct_z - roof - 0.06), bevel=False)
            # Electrical disconnect box + rigid conduit
            disc_x = x - index * 0.54
            part("HVAC disconnect box", "metal", (disc_x, -0.22, roof + 0.44),
                 (0.11, 0.18, 0.24), bevel_width=0.010)
            part("HVAC power conduit", "metal", None, 0.016,
                 pipe=((disc_x, -0.22, roof + 0.32), (disc_x, -0.22, roof + 0.02)), bevel=False, segments=8)

    # Optional photoscanned CC0 kitbash prop placement (Poly Haven models)
    if kitbash_props:
        sys.path.insert(0, scripts_dir)
        try:
            from kitbash_fetcher import import_kitbash_asset
        finally:
            sys.path.pop(0)
        for spec in kitbash_props:
            if not isinstance(spec, dict) or "asset_id" not in spec:
                raise ValueError("each kitbash_props entry requires an 'asset_id'")
            imported = import_kitbash_asset(
                spec["asset_id"],
                location=spec.get("location", (0.0, 0.0, 0.0)),
                rotation=spec.get("rotation", (0.0, 0.0, 0.0)),
                scale=spec.get("scale", (1.0, 1.0, 1.0)),
                res=spec.get("res", "2k"),
                collection=collection,
                ground=spec.get("ground", True),
                apply_weathering=spec.get("apply_weathering", False),
                weathering_preset=spec.get("weathering_preset"),
            )
            objects.extend(imported)

    return objects


def _export_building(parts, output_path, name, *, has_trim_sheet=False):
    """Export assembled building to .glb or .fbx while preserving shared ORM materials, UVs, and Col vertex colors."""
    scene = bpy.context.scene
    bpy.ops.object.select_all(action="DESELECT")
    mesh_parts = [obj for obj in parts if obj.type == "MESH"]
    if not mesh_parts:
        raise ValueError("arch_kit generated no mesh parts to export")

    depsgraph = bpy.context.evaluated_depsgraph_get()
    baked_objs = []
    for obj in mesh_parts:
        evaluated = obj.evaluated_get(depsgraph)
        mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=depsgraph)
        mesh.transform(evaluated.matrix_world)
        copy_obj = bpy.data.objects.new(f"Export_{obj.name}", mesh)
        scene.collection.objects.link(copy_obj)
        baked_objs.append(copy_obj)

    for obj in mesh_parts:
        bpy.data.objects.remove(obj, do_unlink=True)

    joined = baked_objs[0]
    bpy.ops.object.select_all(action="DESELECT")
    for obj in baked_objs:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = joined
    if len(baked_objs) > 1:
        bpy.ops.object.join()
    joined.name = f"{name.replace(' ', '_')}_LOD0"

    mesh = joined.data
    if has_trim_sheet and "Col" in mesh.color_attributes:
        col_attr = mesh.color_attributes["Col"]
        mesh.color_attributes.active_color = col_attr
        for idx, attr in enumerate(mesh.color_attributes):
            if attr.name == "Col":
                mesh.color_attributes.render_color_index = idx
                break

    bpy.ops.object.select_all(action="DESELECT")
    joined.select_set(True)
    bpy.context.view_layer.objects.active = joined

    ext = output_path.suffix.lower()
    if ext == ".glb":
        gltf_kwargs = {
            "filepath": str(output_path),
            "export_format": "GLB",
            "use_selection": True,
            "export_yup": True,
            "export_extras": True,
            "export_animations": False,
        }
        rna_props = {p.identifier for p in bpy.ops.export_scene.gltf.get_rna_type().properties}
        if has_trim_sheet and "Col" in mesh.color_attributes:
            if "export_vertex_color" in rna_props and "export_vertex_color_name" in rna_props:
                gltf_kwargs["export_vertex_color"] = "NAME"
                gltf_kwargs["export_vertex_color_name"] = "Col"
            elif "export_colors" in rna_props:
                gltf_kwargs["export_colors"] = True
            if "export_all_vertex_colors" in rna_props:
                gltf_kwargs["export_all_vertex_colors"] = True
        result = bpy.ops.export_scene.gltf(**gltf_kwargs)
    else:
        result = bpy.ops.export_scene.fbx(
            filepath=str(output_path),
            use_selection=True,
            object_types={"MESH"},
            apply_scale_options="FBX_SCALE_UNITS",
            axis_forward="-Y",
            axis_up="Z",
            mesh_smooth_type="FACE",
            use_triangles=True,
            use_custom_props=True,
            path_mode="RELATIVE",
            bake_anim=False,
        )

    if "FINISHED" not in result or not output_path.is_file() or not output_path.stat().st_size:
        raise RuntimeError(f"export failed for {output_path.name}")
    return joined


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--parallax-interiors", type=Path, metavar="ROOM_JSON",
                        help="use a baked parallax room bundle on two-triangle panes")
    parser.add_argument("--trim-sheet", type=Path, metavar="TRIM_DIR",
                        help="map modular architecture onto a shared baked trim sheet + ORM material")
    parser.add_argument("--texel-density", type=float, metavar="PX_PER_M",
                        help="override locked trim texel density in px/m (default: manifest value)")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    ext = args.out.suffix.lower()
    if ext not in (".blend", ".glb", ".fbx"):
        parser.error("--out must end in .blend, .glb, or .fbx")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    if args.parallax_interiors:
        config["parallax_interiors"] = args.parallax_interiors
    elif config.get("parallax_interiors"):
        config["parallax_interiors"] = args.config.parent / config["parallax_interiors"]
    if args.trim_sheet:
        config["trim_sheet"] = args.trim_sheet
    elif config.get("trim_sheet"):
        config["trim_sheet"] = args.config.parent / config["trim_sheet"]
    if args.texel_density is not None:
        config["trim_texel_density"] = args.texel_density

    parts = build_building(**config)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    has_trim = bool(config.get("trim_sheet"))

    unique_mats = list(dict.fromkeys(
        mat.name for obj in parts if obj.type == "MESH" for mat in obj.data.materials if mat
    ))
    vcol_attrs = sorted({
        attr.name for obj in parts if obj.type == "MESH" for attr in obj.data.color_attributes
    })

    if ext == ".blend":
        if config.get("parallax_interiors") or has_trim:
            bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=str(args.out.resolve()))
    else:
        _export_building(parts, args.out.resolve(), config.get("name", args.out.stem), has_trim_sheet=has_trim)

    summary = {
        "parts": len(parts),
        "materials": unique_mats,
        "material_count": len(unique_mats),
        "vertex_color_attributes": vcol_attrs,
        "trim_sheet": str(Path(config["trim_sheet"]).resolve()) if has_trim else None,
        "output": str(args.out.resolve()),
    }
    print("[ARCH_KIT_OK]", json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
