"""Build wet puddle-masked asphalt road decks, raised beveled sidewalks with storm drains, and distant skyline silhouettes."""

import argparse
import json
import math
from pathlib import Path
import random
import sys

import bmesh
import bpy
from mathutils import Vector


DIRECTOR_ROOT = Path(__file__).resolve().parents[2] / "aaa-game-director"
for subdir in ("lib", "scripts"):
    candidate = str(DIRECTOR_ROOT / subdir)
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from hard_surface import add_weighted_bevel
from pbr_fetcher import apply_pbr_material, prepare_box_uv
from weathering_shader import apply_weathering


def _create_box(collection, name, center, size, material=None, bevel_width=None, segments=2):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    for vert in bm.verts:
        for axis in range(3):
            vert.co[axis] *= size[axis] / 2.0
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = center
    collection.objects.link(obj)
    if material is not None:
        mesh.materials.append(material)
    if bevel_width:
        add_weighted_bevel(obj, width=min(bevel_width, min(size) * 0.22), segments=segments)
    else:
        obj["foundry_beveled"] = True
    return obj


def _make_wet_asphalt_material(obj, asset_id="asphalt_02", real_world_scale_m=3.2, puddle_coverage=0.44):
    """Apply Poly Haven asphalt PBR and blend a noise-driven puddle mask (0.03-0.08 puddles / 0.35-0.65 damp)."""
    try:
        mat = apply_pbr_material(obj, asset_id, real_world_scale_m=real_world_scale_m, normal_strength=1.25)
    except Exception:
        mat = bpy.data.materials.new("Wet Asphalt Procedural")
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (0.045, 0.048, 0.054, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.52
        obj.data.materials.clear()
        obj.data.materials.append(mat)

    tree = mat.node_tree
    nodes = tree.nodes
    link = tree.links.new
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")

    geom = nodes.new("ShaderNodeNewGeometry")
    geom.location = (-1350, -320)

    # Macro puddle pool distribution (world-space 3D noise so seams never repeat visibly)
    macro_noise = nodes.new("ShaderNodeTexNoise")
    macro_noise.noise_dimensions = "3D"
    macro_noise.location = (-1120, -240)
    macro_noise.inputs["Scale"].default_value = 0.26
    macro_noise.inputs["Detail"].default_value = 7.0
    macro_noise.inputs["Roughness"].default_value = 0.58
    macro_noise.inputs["Distortion"].default_value = 0.35
    link(geom.outputs["Position"], macro_noise.inputs["Vector"])

    # Medium puddle-edge breakup so water edges feather organically around aggregate
    edge_noise = nodes.new("ShaderNodeTexNoise")
    edge_noise.noise_dimensions = "3D"
    edge_noise.location = (-1120, -480)
    edge_noise.inputs["Scale"].default_value = 1.65
    edge_noise.inputs["Detail"].default_value = 8.0
    edge_noise.inputs["Roughness"].default_value = 0.68
    link(geom.outputs["Position"], edge_noise.inputs["Vector"])

    # Combine macro + medium noise into crisp puddle mask (0 = damp asphalt, 1 = standing water puddle)
    edge_bias = nodes.new("ShaderNodeMath")
    edge_bias.operation = "MULTIPLY"
    edge_bias.location = (-900, -480)
    edge_bias.inputs[1].default_value = 0.24
    link(edge_noise.outputs["Fac"], edge_bias.inputs[0])

    combined = nodes.new("ShaderNodeMath")
    combined.operation = "ADD"
    combined.location = (-720, -320)
    link(macro_noise.outputs["Fac"], combined.inputs[0])
    link(edge_bias.outputs[0], combined.inputs[1])

    # Threshold shifted by puddle_coverage (higher coverage = lower threshold = broader puddles)
    thresh = max(0.36, min(0.72, 0.72 - puddle_coverage * 0.34))
    puddle_mask = nodes.new("ShaderNodeMapRange")
    puddle_mask.clamp = True
    puddle_mask.interpolation_type = "SMOOTHSTEP"
    puddle_mask.location = (-540, -320)
    puddle_mask.inputs["From Min"].default_value = thresh
    puddle_mask.inputs["From Max"].default_value = thresh + 0.09
    puddle_mask.inputs["To Min"].default_value = 0.0
    puddle_mask.inputs["To Max"].default_value = 1.0
    link(combined.outputs[0], puddle_mask.inputs["Value"])

    # Gutter-edge wetness boost along the outer road edges (|Y| near curbs)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-1120, -700)
    link(geom.outputs["Position"], sep.inputs["Vector"])
    abs_y = nodes.new("ShaderNodeMath")
    abs_y.operation = "ABSOLUTE"
    abs_y.location = (-920, -700)
    link(sep.outputs["Y"], abs_y.inputs[0])
    gutter_wet = nodes.new("ShaderNodeMapRange")
    gutter_wet.clamp = True
    gutter_wet.location = (-720, -700)
    gutter_wet.inputs["From Min"].default_value = 1.35
    gutter_wet.inputs["From Max"].default_value = 2.25
    gutter_wet.inputs["To Min"].default_value = 0.0
    gutter_wet.inputs["To Max"].default_value = 0.82
    link(abs_y.outputs[0], gutter_wet.inputs["Value"])

    final_puddle = nodes.new("ShaderNodeMath")
    final_puddle.operation = "MAXIMUM"
    final_puddle.use_clamp = True
    final_puddle.location = (-340, -360)
    link(puddle_mask.outputs["Result"], final_puddle.inputs[0])
    link(gutter_wet.outputs["Result"], final_puddle.inputs[1])

    # 1. Darken asphalt base color (rain-soaked asphalt + deeper wet darkening in puddles)
    base_in = bsdf.inputs["Base Color"]
    damp_darken = nodes.new("ShaderNodeMixRGB")
    damp_darken.blend_type = "MULTIPLY"
    damp_darken.location = (-120, 160)
    damp_darken.inputs[0].default_value = 1.0
    if base_in.is_linked:
        src = base_in.links[0].from_socket
        tree.links.remove(base_in.links[0])
        link(src, damp_darken.inputs[1])
    else:
        damp_darken.inputs[1].default_value = base_in.default_value
    damp_darken.inputs[2].default_value = (0.28, 0.30, 0.34, 1.0)

    puddle_tint = nodes.new("ShaderNodeMixRGB")
    puddle_tint.blend_type = "MULTIPLY"
    puddle_tint.location = (80, 140)
    link(final_puddle.outputs[0], puddle_tint.inputs[0])
    link(damp_darken.outputs["Color"], puddle_tint.inputs[1])
    puddle_tint.inputs[2].default_value = (0.52, 0.56, 0.62, 1.0)
    link(puddle_tint.outputs["Color"], base_in)

    # 2. Roughness: damp asphalt (0.35-0.65) blended down to puddle mirror (0.03-0.08)
    rough_in = bsdf.inputs["Roughness"]
    damp_rough = nodes.new("ShaderNodeMapRange")
    damp_rough.clamp = True
    damp_rough.location = (-200, -80)
    damp_rough.inputs["From Min"].default_value = 0.0
    damp_rough.inputs["From Max"].default_value = 1.0
    damp_rough.inputs["To Min"].default_value = 0.35
    damp_rough.inputs["To Max"].default_value = 0.65
    if rough_in.is_linked:
        r_src = rough_in.links[0].from_socket
        tree.links.remove(rough_in.links[0])
        link(r_src, damp_rough.inputs["Value"])
    else:
        damp_rough.inputs["Value"].default_value = rough_in.default_value

    puddle_rough_var = nodes.new("ShaderNodeMapRange")
    puddle_rough_var.clamp = True
    puddle_rough_var.location = (-200, -260)
    puddle_rough_var.inputs["From Min"].default_value = 0.35
    puddle_rough_var.inputs["From Max"].default_value = 0.68
    puddle_rough_var.inputs["To Min"].default_value = 0.03
    puddle_rough_var.inputs["To Max"].default_value = 0.08
    link(edge_noise.outputs["Fac"], puddle_rough_var.inputs["Value"])

    inv_p = nodes.new("ShaderNodeMath")
    inv_p.operation = "SUBTRACT"
    inv_p.use_clamp = True
    inv_p.location = (20, -140)
    inv_p.inputs[0].default_value = 1.0
    link(final_puddle.outputs[0], inv_p.inputs[1])

    term_a = nodes.new("ShaderNodeMath")
    term_a.operation = "MULTIPLY"
    term_a.location = (180, -80)
    link(damp_rough.outputs["Result"], term_a.inputs[0])
    link(inv_p.outputs[0], term_a.inputs[1])

    term_b = nodes.new("ShaderNodeMath")
    term_b.operation = "MULTIPLY"
    term_b.location = (180, -220)
    link(puddle_rough_var.outputs["Result"], term_b.inputs[0])
    link(final_puddle.outputs[0], term_b.inputs[1])

    final_rough = nodes.new("ShaderNodeMath")
    final_rough.operation = "ADD"
    final_rough.use_clamp = True
    final_rough.location = (360, -140)
    link(term_a.outputs[0], final_rough.inputs[0])
    link(term_b.outputs[0], final_rough.inputs[1])
    link(final_rough.outputs[0], rough_in)

    # 3. Flatten asphalt normal map smoothly inside standing water puddles
    normal_in = bsdf.inputs["Normal"]
    if normal_in.is_linked:
        n_src = normal_in.links[0].from_socket
        tree.links.remove(normal_in.links[0])
        damp_vec = nodes.new("ShaderNodeVectorMath")
        damp_vec.operation = "SCALE"
        damp_vec.location = (140, -420)
        link(n_src, damp_vec.inputs[0])
        link(inv_p.outputs[0], damp_vec.inputs["Scale"])

        flat_vec = nodes.new("ShaderNodeVectorMath")
        flat_vec.operation = "SCALE"
        flat_vec.location = (140, -560)
        link(geom.outputs["True Normal"], flat_vec.inputs[0])
        link(final_puddle.outputs[0], flat_vec.inputs["Scale"])

        blend_n = nodes.new("ShaderNodeVectorMath")
        blend_n.operation = "ADD"
        blend_n.location = (340, -480)
        link(damp_vec.outputs["Vector"], blend_n.inputs[0])
        link(flat_vec.outputs["Vector"], blend_n.inputs[1])

        norm_out = nodes.new("ShaderNodeVectorMath")
        norm_out.operation = "NORMALIZE"
        norm_out.location = (520, -480)
        link(blend_n.outputs["Vector"], norm_out.inputs[0])
        link(norm_out.outputs["Vector"], normal_in)

    mat["foundry_wet_asphalt"] = True
    return mat


def _make_metal_hardware_material(name, rgb=(0.065, 0.072, 0.078), metallic=0.82, roughness=0.42):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    apply_weathering(mat, preset="metal")
    return mat


def _make_sidewalk_material(obj, asset_id="concrete_floor_worn_001", real_world_scale_m=2.2, preset="concrete"):
    try:
        mat = apply_pbr_material(obj, asset_id, real_world_scale_m=real_world_scale_m, normal_strength=1.2)
    except Exception:
        mat = bpy.data.materials.new(f"Sidewalk {preset}")
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (0.28, 0.27, 0.25, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.72
        obj.data.materials.clear()
        obj.data.materials.append(mat)
    apply_weathering(mat, preset=preset, **{"Ground Height": 0.45, "Ground Grime Strength": 0.76})
    return mat


def build_road_deck(length=24.0, width=4.6, thickness=0.06, puddle_coverage=0.44,
                    asphalt_asset="asphalt_02", manhole_positions=(-5.2, 1.8), name="Alley Road Deck"):
    """Build a subdivided wet asphalt road deck with subtle crown, puddle roughness mask, and flush manhole covers."""
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    objects = []

    # Subdivided road mesh with gentle 1.2 cm road crown toward center for authentic curb drainage
    bm = bmesh.new()
    segs_x = max(12, int(length * 1.5))
    segs_y = 8
    top_grid = []
    bot_grid = []
    for ix in range(segs_x + 1):
        tx = ix / segs_x
        x = (tx - 0.5) * length
        row_t = []
        row_b = []
        for iy in range(segs_y + 1):
            ty = iy / segs_y
            y = (ty - 0.5) * width
            # Subtle crown: slightly higher in middle, draining cleanly toward gutters
            crown = 0.012 * (1.0 - (2.0 * ty - 1.0) ** 2)
            row_t.append(bm.verts.new((x, y, thickness + crown)))
            row_b.append(bm.verts.new((x, y, 0.0)))
        top_grid.append(row_t)
        bot_grid.append(row_b)

    for ix in range(segs_x):
        for iy in range(segs_y):
            bm.faces.new((top_grid[ix][iy], top_grid[ix + 1][iy],
                          top_grid[ix + 1][iy + 1], top_grid[ix][iy + 1]))
            bm.faces.new((bot_grid[ix][iy + 1], bot_grid[ix + 1][iy + 1],
                          bot_grid[ix + 1][iy], bot_grid[ix][iy]))
    # Perimeter skirts
    for ix in range(segs_x):
        bm.faces.new((bot_grid[ix][0], bot_grid[ix + 1][0], top_grid[ix + 1][0], top_grid[ix][0]))
        bm.faces.new((top_grid[ix][segs_y], top_grid[ix + 1][segs_y],
                      bot_grid[ix + 1][segs_y], bot_grid[ix][segs_y]))
    for iy in range(segs_y):
        bm.faces.new((top_grid[0][iy], top_grid[0][iy + 1], bot_grid[0][iy + 1], bot_grid[0][iy]))
        bm.faces.new((bot_grid[segs_x][iy], bot_grid[segs_x][iy + 1],
                      top_grid[segs_x][iy + 1], top_grid[segs_x][iy]))

    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    mesh = bpy.data.meshes.new("Wet Asphalt Road")
    bm.to_mesh(mesh)
    bm.free()
    road = bpy.data.objects.new("Wet Asphalt Road", mesh)
    collection.objects.link(road)
    road["foundry_beveled"] = True
    _make_wet_asphalt_material(road, asset_id=asphalt_asset, puddle_coverage=puddle_coverage)
    objects.append(road)

    # Flush cast-iron street manhole covers seated cleanly on the asphalt
    if manhole_positions:
        iron_mat = _make_metal_hardware_material("Cast Iron Manhole", (0.055, 0.058, 0.062), 0.85, 0.44)
        for idx, mx in enumerate(manhole_positions):
            my = 0.25 if idx % 2 == 0 else -0.35
            z_top = thickness + 0.012 * (1.0 - (2.0 * (my / width + 0.5) - 1.0) ** 2)
            # Outer cast-iron frame ring + inner waffle cover lid
            for label, r, h, z_off in (
                (f"Manhole Frame {idx}", 0.39, 0.010, z_top - 0.002),
                (f"Manhole Lid {idx}", 0.34, 0.012, z_top + 0.001),
            ):
                bm_m = bmesh.new()
                bmesh.ops.create_cone(bm_m, cap_ends=True, cap_tris=False, segments=20,
                                      radius1=r, radius2=r * 0.985, depth=h)
                m_mesh = bpy.data.meshes.new(label)
                bm_m.to_mesh(m_mesh)
                bm_m.free()
                m_obj = bpy.data.objects.new(label, m_mesh)
                m_obj.location = (mx, my, z_off)
                m_obj.data.materials.append(iron_mat)
                m_obj["foundry_beveled"] = True
                collection.objects.link(m_obj)
                objects.append(m_obj)
            # Raised cross-ribs on lid
            for rot_z in (0.0, math.pi / 2.0):
                rib = _create_box(collection, f"Manhole Rib {idx}", (mx, my, z_top + 0.007),
                                  (0.56, 0.022, 0.005), iron_mat, bevel_width=None)
                rib.rotation_euler = (0.0, 0.0, rot_z)
                objects.append(rib)

    return objects


def build_sidewalk_curb(length=24.0, width=4.8, height=0.15, slab_length=2.4, drain_count=3,
                        sidewalk_asset="concrete_floor_worn_001", curb_asset="chipped_concrete",
                        name="Alley Sidewalk Curb"):
    """Build a raised 0.15 m concrete sidewalk with 2-segment beveled granite curbs, expansion joints, and recessed storm drains.

    Local -Y edge is the street-facing curb (at y = -width/2); local +Y extends under the building footprint.
    """
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    objects = []

    curb_depth = 0.22
    slab_depth = width - curb_depth
    curb_y = -width / 2.0 + curb_depth / 2.0
    slab_y = curb_y + curb_depth / 2.0 + slab_depth / 2.0

    # Shared sidewalk concrete, granite curb, and cast-iron drain materials
    probe = _create_box(collection, "_mat_probe", (0, 0, -10), (0.1, 0.1, 0.1))
    sidewalk_mat = _make_sidewalk_material(probe, sidewalk_asset, real_world_scale_m=2.2, preset="concrete")
    curb_mat = _make_sidewalk_material(probe, curb_asset, real_world_scale_m=1.6, preset="trim")
    bpy.data.objects.remove(probe, do_unlink=True)
    drain_mat = _make_metal_hardware_material("Curb Storm Drain", (0.048, 0.052, 0.056), 0.86, 0.46)
    grime_mat = bpy.data.materials.new("Curb Seam Grime")
    grime_mat.use_nodes = True
    g_bsdf = grime_mat.node_tree.nodes.get("Principled BSDF")
    g_bsdf.inputs["Base Color"].default_value = (0.032, 0.034, 0.030, 1.0)
    g_bsdf.inputs["Roughness"].default_value = 0.88
    apply_weathering(grime_mat, preset="concrete", **{"Ground Height": 0.35})

    # Segmented concrete sidewalk slabs with crisp 1.2 cm expansion joints
    slab_count = max(2, int(round(length / slab_length)))
    actual_slab_len = length / slab_count
    joint_gap = 0.012
    for i in range(slab_count):
        sx = -length / 2.0 + (i + 0.5) * actual_slab_len
        slab = _create_box(
            collection, f"Sidewalk Slab {i}",
            (sx, slab_y, height / 2.0),
            (actual_slab_len - joint_gap, slab_depth, height),
            sidewalk_mat, bevel_width=0.008, segments=2,
        )
        prepare_box_uv(slab, 2.2)
        objects.append(slab)

    # Dark sub-base joint filler so expansion joints never show light leaks
    filler = _create_box(
        collection, "Sidewalk Joint Base",
        (0.0, slab_y, height * 0.45),
        (length - 0.02, slab_depth - 0.02, height * 0.88),
        grime_mat, bevel_width=None,
    )
    objects.append(filler)

    # 2-segment beveled curb stones along the street edge (-Y) with recessed storm drain openings
    drain_positions = []
    if drain_count > 0:
        margin = max(2.2, length * 0.14)
        span = max(1.0, length - 2.0 * margin)
        for d in range(drain_count):
            frac = 0.5 if drain_count == 1 else d / (drain_count - 1)
            drain_positions.append(-span / 2.0 + frac * span)

    stone_len = 1.2
    curb_count = max(2, int(round(length / stone_len)))
    actual_curb_len = length / curb_count
    drain_w = 0.72
    for i in range(curb_count):
        cx = -length / 2.0 + (i + 0.5) * actual_curb_len
        # Check if a recessed storm drain lands inside this curb stone
        near_drain = next((dx for dx in drain_positions if abs(dx - cx) < actual_curb_len * 0.55), None)
        if near_drain is not None:
            # Left/right curb cheeks + recessed dark throat + cast-iron lintel + grate bars
            throat_h = height * 0.58
            top_h = height - throat_h
            # Overhanging beveled curb lintel above drain throat
            lintel = _create_box(
                collection, f"Curb Drain Lintel {i}",
                (cx, curb_y, throat_h + top_h / 2.0),
                (actual_curb_len - 0.008, curb_depth, top_h),
                curb_mat, bevel_width=0.012, segments=2,
            )
            prepare_box_uv(lintel, 1.6)
            objects.append(lintel)
            # Cheek blocks flanking the recessed storm drain throat
            cheek_w = max(0.08, (actual_curb_len - drain_w) / 2.0)
            for side in (-1.0, 1.0):
                cheek = _create_box(
                    collection, f"Curb Drain Cheek {i}",
                    (cx + side * (drain_w / 2.0 + cheek_w / 2.0), curb_y, throat_h / 2.0),
                    (cheek_w - 0.004, curb_depth, throat_h),
                    curb_mat, bevel_width=0.010, segments=2,
                )
                prepare_box_uv(cheek, 1.6)
                objects.append(cheek)
            # Dark recessed drain backing & cast-iron intake grate frame + vertical bars
            backing = _create_box(
                collection, f"Storm Drain Throat {i}",
                (cx, curb_y + 0.04, throat_h / 2.0),
                (drain_w, 0.06, throat_h - 0.01),
                grime_mat, bevel_width=None,
            )
            objects.append(backing)
            grate_y = -width / 2.0 + 0.022
            frame_bot = _create_box(
                collection, f"Drain Frame Sill {i}",
                (cx, grate_y, 0.014),
                (drain_w, 0.05, 0.024),
                drain_mat, bevel_width=0.004, segments=1,
            )
            objects.append(frame_bot)
            bar_count = 7
            for b in range(bar_count):
                bx = cx - drain_w * 0.42 + b * (drain_w * 0.84 / (bar_count - 1))
                bar = _create_box(
                    collection, f"Drain Grate Bar {i}_{b}",
                    (bx, grate_y, throat_h / 2.0),
                    (0.018, 0.024, throat_h - 0.012),
                    drain_mat, bevel_width=None,
                )
                objects.append(bar)
        else:
            curb = _create_box(
                collection, f"Curb Stone {i}",
                (cx, curb_y, height / 2.0),
                (actual_curb_len - 0.008, curb_depth, height),
                curb_mat, bevel_width=0.018, segments=2,
            )
            prepare_box_uv(curb, 1.6)
            objects.append(curb)

    # Subtle damp grime fillet along the curb-to-wall seam (where sidewalk meets building facade at y ~ -width/2 + 1.15)
    wall_seam_y = -width / 2.0 + 1.18
    grime_strip = _create_box(
        collection, "Wall Seam Damp Grime",
        (0.0, wall_seam_y, height + 0.002),
        (length - 0.10, 0.24, 0.004),
        grime_mat, bevel_width=None,
    )
    objects.append(grime_strip)

    return objects


def _make_skyline_materials():
    dark_shell = bpy.data.materials.new("Skyline Silhouette Tower")
    dark_shell.use_nodes = True
    bsdf = dark_shell.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.018, 0.024, 0.036, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.86
    bsdf.inputs["Metallic"].default_value = 0.08

    warm_win = bpy.data.materials.new("Skyline Window Warm")
    warm_win.use_nodes = True
    wb = warm_win.node_tree.nodes.get("Principled BSDF")
    wb.inputs["Base Color"].default_value = (0.28, 0.20, 0.12, 1.0)
    wb.inputs["Roughness"].default_value = 0.35
    wb.inputs["Emission Color"].default_value = (1.0, 0.68, 0.34, 1.0)
    wb.inputs["Emission Strength"].default_value = 0.95

    cool_win = bpy.data.materials.new("Skyline Window Cool")
    cool_win.use_nodes = True
    cb = cool_win.node_tree.nodes.get("Principled BSDF")
    cb.inputs["Base Color"].default_value = (0.14, 0.22, 0.32, 1.0)
    cb.inputs["Roughness"].default_value = 0.35
    cb.inputs["Emission Color"].default_value = (0.36, 0.72, 1.0, 1.0)
    cb.inputs["Emission Strength"].default_value = 0.85

    beacon = bpy.data.materials.new("Skyline Roof Beacon")
    beacon.use_nodes = True
    bb = beacon.node_tree.nodes.get("Principled BSDF")
    bb.inputs["Base Color"].default_value = (0.35, 0.06, 0.05, 1.0)
    bb.inputs["Emission Color"].default_value = (1.0, 0.14, 0.10, 1.0)
    bb.inputs["Emission Strength"].default_value = 1.0

    return dark_shell, warm_win, cool_win, beacon


def _add_skyline_tower(collection, objects, rng, x, y, w, d, h, mats, facing_y=-1.0):
    dark_shell, warm_win, cool_win, beacon = mats
    tower = _create_box(collection, "Skyline Tower", (x, y, h / 2.0), (w, d, h), dark_shell, bevel_width=None)
    objects.append(tower)
    # Stepped mechanical penthouse + subtle spire on taller towers
    if h > 28.0:
        ph_w, ph_d, ph_h = w * 0.56, d * 0.56, rng.uniform(2.6, 5.2)
        objects.append(_create_box(collection, "Skyline Penthouse", (x, y, h + ph_h / 2.0),
                                   (ph_w, ph_d, ph_h), dark_shell, bevel_width=None))
        if rng.random() < 0.45:
            spire_h = rng.uniform(3.5, 8.0)
            objects.append(_create_box(collection, "Skyline Spire", (x, y, h + ph_h + spire_h / 2.0),
                                       (0.24, 0.24, spire_h), dark_shell, bevel_width=None))
            objects.append(_create_box(collection, "Skyline Aviation Beacon", (x, y, h + ph_h + spire_h + 0.22),
                                       (0.45, 0.45, 0.45), beacon, bevel_width=None))

    # Sparse faint emissive window strips on front-facing facade
    floors = int(h / 3.4)
    face_y = y + facing_y * (d / 2.0 + 0.06)
    for fl in range(2, floors - 1):
        if rng.random() > 0.34:
            continue
        strip_w = w * rng.uniform(0.22, 0.68)
        strip_x = x + rng.uniform(-0.22, 0.22) * (w - strip_w)
        strip_z = fl * 3.4 + 1.6
        mat = warm_win if rng.random() < 0.68 else cool_win
        objects.append(_create_box(collection, "Skyline Window Strip", (strip_x, face_y, strip_z),
                                   (strip_w, 0.08, 0.62), mat, bevel_width=None))


def build_skyline_cluster(span_x=88.0, depth_y=24.0, min_height=18.0, max_height=46.0,
                          tower_count=11, seed=41, name="Horizon Skyline Cluster"):
    """Build a modular dark low-poly skyline backdrop cluster (place 45-75 m outside playable bounds)."""
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    objects = []
    mats = _make_skyline_materials()
    rng = random.Random(seed)

    step = span_x / max(1, tower_count)
    for i in range(tower_count):
        tx = -span_x / 2.0 + (i + 0.5) * step + rng.uniform(-step * 0.16, step * 0.16)
        ty = rng.uniform(-depth_y * 0.28, depth_y * 0.28)
        tw = rng.uniform(step * 0.62, step * 1.05)
        td = rng.uniform(6.5, min(14.0, depth_y * 0.62))
        th = rng.uniform(min_height, max_height)
        _add_skyline_tower(collection, objects, rng, tx, ty, tw, td, th, mats, facing_y=-1.0)
    return objects


def build_skyline_ring(inner_radius=46.0, outer_radius=86.0, tower_count=32,
                       min_height=18.0, max_height=48.0, seed=41, name="Horizon Skyline Ring"):
    """Build a full 360-degree distant city skyline silhouette ring (40-90 m outside playable bounds)."""
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    objects = []
    mats = _make_skyline_materials()
    rng = random.Random(seed)

    for i in range(tower_count):
        angle = (i / tower_count) * math.tau + rng.uniform(-0.06, 0.06)
        radius = rng.uniform(inner_radius, outer_radius)
        tx = math.cos(angle) * radius
        ty = math.sin(angle) * radius
        tw = rng.uniform(7.0, 14.0)
        td = rng.uniform(7.0, 14.0)
        th = rng.uniform(min_height, max_height)
        before_len = len(objects)
        _add_skyline_tower(collection, objects, rng, 0.0, 0.0, tw, td, th, mats, facing_y=-1.0)
        rot_z = angle - math.pi / 2.0
        for obj in objects[before_len:]:
            local = obj.location.copy()
            c, s = math.cos(rot_z), math.sin(rot_z)
            obj.location = Vector((tx + local.x * c - local.y * s,
                                   ty + local.x * s + local.y * c,
                                   local.z))
            obj.rotation_euler = (0.0, 0.0, rot_z)
    return objects


def build_flank_shells(span_x=22.0, depth_y=6.5, count=2, min_height=11.0, max_height=17.5,
                       seed=73, name="Alley Flank Silhouette Shells"):
    """Build 2-4 dark low-poly perimeter silhouette shells placed just behind hero alley buildings."""
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    objects = []
    mats = _make_skyline_materials()
    dark_shell, warm_win, cool_win, _ = mats
    rng = random.Random(seed)

    step = span_x / max(1, count)
    for i in range(count):
        tx = -span_x / 2.0 + (i + 0.5) * step
        tw = step * rng.uniform(0.84, 0.94)
        td = depth_y * rng.uniform(0.88, 1.0)
        th = rng.uniform(min_height, max_height)
        objects.append(_create_box(collection, f"Flank Shell {i}", (tx, 0.0, th / 2.0),
                                   (tw, td, th), dark_shell, bevel_width=None))
        # Dark stepped parapet & rooftop mechanical block for clean high-angle orbit silhouettes
        objects.append(_create_box(collection, f"Flank Parapet {i}", (tx, 0.0, th + 0.35),
                                   (tw + 0.16, td + 0.16, 0.70), dark_shell, bevel_width=None))
        objects.append(_create_box(collection, f"Flank Penthouse {i}", (tx + rng.uniform(-1.2, 1.2), 0.0, th + 1.4),
                                   (tw * 0.36, td * 0.42, 1.8), dark_shell, bevel_width=None))
        # Sparse dim upper-story window strips facing the alley (-Y)
        face_y = -td / 2.0 - 0.05
        for fl in range(2, int(th / 3.4)):
            if rng.random() > 0.42:
                continue
            mat = warm_win if rng.random() < 0.65 else cool_win
            objects.append(_create_box(collection, f"Flank Window {i}_{fl}",
                                       (tx + rng.uniform(-tw * 0.25, tw * 0.25), face_y, fl * 3.4 + 1.4),
                                       (tw * rng.uniform(0.18, 0.42), 0.06, 0.55), mat, bevel_width=None))
    return objects


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("road", "sidewalk", "skyline_cluster", "skyline_ring", "flanks", "all"),
                        default="all")
    parser.add_argument("--length", type=float, default=24.0)
    parser.add_argument("--road-width", type=float, default=4.6)
    parser.add_argument("--sidewalk-width", type=float, default=4.8)
    parser.add_argument("--sidewalk-height", type=float, default=0.15)
    parser.add_argument("--puddle-coverage", type=float, default=0.44)
    parser.add_argument("--seed", type=int, default=41)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    if args.out.suffix.lower() != ".blend":
        parser.error("--out must end in .blend")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    parts = []
    if args.mode in ("road", "all"):
        parts.extend(build_road_deck(length=args.length, width=args.road_width,
                                     puddle_coverage=args.puddle_coverage))
    if args.mode in ("sidewalk", "all"):
        sw = build_sidewalk_curb(length=args.length, width=args.sidewalk_width, height=args.sidewalk_height)
        if args.mode == "all":
            offset_y = args.road_width / 2.0 + args.sidewalk_width / 2.0
            for obj in sw:
                obj.location.y += offset_y
            sw2 = build_sidewalk_curb(length=args.length, width=args.sidewalk_width, height=args.sidewalk_height,
                                      name="Alley Sidewalk Curb South")
            for obj in sw2:
                obj.location.y = -obj.location.y - offset_y
                obj.rotation_euler.z += math.pi
            parts.extend(sw2)
        parts.extend(sw)
    if args.mode == "skyline_cluster":
        parts.extend(build_skyline_cluster(seed=args.seed))
    elif args.mode == "flanks":
        parts.extend(build_flank_shells(seed=args.seed))
    elif args.mode in ("skyline_ring", "all"):
        parts.extend(build_skyline_ring(seed=args.seed))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(args.out.resolve()))
    print("[WORLD_GROUND_OK]", json.dumps({"mode": args.mode, "parts": len(parts),
                                           "output": str(args.out.resolve())}), flush=True)


if __name__ == "__main__":
    main()
