"""Generate manifest-aware catenary overhead cables, perpendicular emissive neon wall signage, and flush street details."""

import argparse
import json
import math
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector


DIRECTOR_ROOT = Path(__file__).resolve().parents[2] / "aaa-game-director"
for subdir in ("lib", "scripts"):
    candidate = str(DIRECTOR_ROOT / subdir)
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from hard_surface import add_weighted_bevel
from weathering_shader import apply_weathering


def _load_manifest_geometry(manifest_path):
    """Extract building world AABBs and streetlamp positions from scene_manifest.json."""
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8-sig"))
    asset_map = {a["id"]: a for a in manifest["assets"]}
    buildings = []
    lamps = []
    for p in manifest["placements"]:
        aid = p["asset_id"]
        asset = asset_map.get(aid)
        if not asset:
            continue
        dx, dy, dz = asset["dimensions_m"]
        sx, sy, sz = p["scale"]
        w, d, h = dx * sx, dy * sy, dz * sz
        px, py, pz = p["position"]
        rz = math.radians(p["rotation"][2])
        c, s = abs(math.cos(rz)), abs(math.sin(rz))
        wx = w * c + d * s
        wy = w * s + d * c
        entry = {
            "id": aid,
            "pos": Vector((px, py, pz)),
            "rot_z_deg": p["rotation"][2],
            "size": Vector((wx, wy, h)),
            "min": Vector((px - wx / 2.0, py - wy / 2.0, pz)),
            "max": Vector((px + wx / 2.0, py + wy / 2.0, pz + h)),
        }
        if (asset["category"] == "modular_tile" and h >= 4.0 and wx >= 3.0 and wy >= 3.0
                and not any(tok in aid.lower() for tok in ("skyline", "horizon", "flank", "connector", "neon", "sign", "road", "sidewalk"))):
            buildings.append(entry)
        elif "lamp" in aid.lower() or "light" in aid.lower() or "pole" in aid.lower():
            lamps.append(entry)
    return manifest, buildings, lamps


def _make_metal_material(name, rgb=(0.045, 0.050, 0.056), metallic=0.78, roughness=0.42):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    apply_weathering(mat, preset="metal")
    return mat


def _make_emissive_material(name, base_rgb, emit_rgb, strength=1.0, roughness=0.22):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*base_rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Emission Color"].default_value = (*emit_rgb, 1.0)
    bsdf.inputs["Emission Strength"].default_value = strength
    return mat


def _create_box(collection, name, center, size, material, bevel_width=None, rotation=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    for v in bm.verts:
        for axis in range(3):
            v.co[axis] *= size[axis] / 2.0
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = center
    obj.rotation_euler = rotation
    obj.data.materials.append(material)
    collection.objects.link(obj)
    if bevel_width:
        add_weighted_bevel(obj, width=min(bevel_width, min(size) * 0.22), segments=2)
    else:
        obj["foundry_beveled"] = True
    return obj


def _create_catenary_tube(collection, name, p0, p1, sag, radius, material, steps=16, sides=6):
    """Build a smooth hyperbolic-cosine sagging cable mesh between world points p0 and p1."""
    k = 1.65
    cosh_k = math.cosh(k)
    points = []
    for i in range(steps + 1):
        t = i / steps
        linear = p0.lerp(p1, t)
        # Hyperbolic cosine catenary profile: 0 at t=0 and t=1, maximum dip = sag at t=0.5
        dip = sag * (1.0 - (math.cosh(k * (2.0 * t - 1.0)) - 1.0) / (cosh_k - 1.0))
        points.append(Vector((linear.x, linear.y, linear.z - dip)))

    bm = bmesh.new()
    rings = []
    for idx, pt in enumerate(points):
        if idx == 0:
            tangent = (points[1] - points[0]).normalized()
        elif idx == len(points) - 1:
            tangent = (points[-1] - points[-2]).normalized()
        else:
            tangent = (points[idx + 1] - points[idx - 1]).normalized()
        up_ref = Vector((0, 0, 1)) if abs(tangent.z) < 0.95 else Vector((1, 0, 0))
        side_a = tangent.cross(up_ref).normalized()
        side_b = tangent.cross(side_a).normalized()
        ring = []
        for s in range(sides):
            ang = (s / sides) * math.tau
            offset = (side_a * math.cos(ang) + side_b * math.sin(ang)) * radius
            ring.append(bm.verts.new(pt + offset))
        rings.append(ring)

    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(sides):
            sn = (s + 1) % sides
            bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(material)
    obj["foundry_beveled"] = True
    collection.objects.link(obj)
    return obj


def build_catenary_cables(buildings, lamps, collection):
    """Span realistic sagging cable bundles across opposing building facades and utility lamp posts."""
    objects = []
    cable_mat = _make_metal_material("Overhead Cable Rubber", (0.028, 0.030, 0.034), 0.18, 0.62)
    bracket_mat = _make_metal_material("Cable Insulator Bracket", (0.075, 0.080, 0.085), 0.80, 0.40)

    north = sorted([b for b in buildings if b["pos"].y > 0], key=lambda b: b["pos"].x)
    south = sorted([b for b in buildings if b["pos"].y < 0], key=lambda b: b["pos"].x)

    spans = []
    if north and south:
        # Cross-alley roofline & upper-eave spans between opposing buildings
        for nb in north:
            for sb in south:
                if abs(nb["pos"].x - sb["pos"].x) > 9.5:
                    continue
                x_mid_n = nb["pos"].x - nb["size"].x * 0.22
                x_mid_s = sb["pos"].x + sb["size"].x * 0.18
                y_n = nb["min"].y + 0.08
                y_s = sb["max"].y - 0.08
                z_n = min(nb["max"].z - 1.15, 8.2)
                z_s = min(sb["max"].z - 1.05, 7.6)
                spans.append((Vector((x_mid_n, y_n, z_n)), Vector((x_mid_s, y_s, z_s)), 0.72, 3))
        # High diagonal feeder across the whole alley length for dramatic skyline depth
        nb0, sb1 = north[0], south[-1]
        spans.append((
            Vector((nb0["pos"].x + 1.4, nb0["min"].y + 0.08, min(nb0["max"].z - 0.85, 9.1))),
            Vector((sb1["pos"].x - 1.2, sb1["max"].y - 0.08, min(sb1["max"].z - 0.85, 8.6))),
            0.95, 2,
        ))

    # Connect nearby streetlamp posts diagonally up to the nearest opposing/adjacent building wall
    for idx, lamp in enumerate(lamps):
        lx, ly, lz = lamp["pos"]
        lamp_top = Vector((lx, ly, lz + lamp["size"].z * 0.82))
        same_side = north if ly > 0 else south
        if not same_side:
            continue
        nearest = min(same_side, key=lambda b: abs(b["pos"].x - lx))
        wall_y = nearest["min"].y + 0.06 if ly > 0 else nearest["max"].y - 0.06
        wall_pt = Vector((max(nearest["min"].x + 0.6, min(nearest["max"].x - 0.6, lx + (0.8 if idx % 2 == 0 else -0.8))),
                          wall_y, min(nearest["max"].z - 1.6, 5.4)))
        spans.append((lamp_top, wall_pt, 0.28, 1))

    for span_idx, (a, b, base_sag, count) in enumerate(spans):
        # Wall anchor brackets at endpoints
        for end_idx, pt in enumerate((a, b)):
            objects.append(_create_box(collection, f"Cable Anchor {span_idx}_{end_idx}",
                                       pt, (0.10, 0.14, 0.12), bracket_mat, bevel_width=0.012))
        for strand in range(count):
            z_off = (strand - (count - 1) / 2.0) * 0.14
            sag = base_sag + strand * 0.16
            rad = 0.016 if strand == 0 else 0.011
            p0 = Vector((a.x, a.y, a.z + z_off))
            p1 = Vector((b.x, b.y, b.z + z_off))
            objects.append(_create_catenary_tube(
                collection, f"Catenary Cable {span_idx}_{strand}", p0, p1, sag, rad, cable_mat,
            ))
    return objects


def build_neon_signage(buildings, collection):
    """Mount 3 perpendicular weathered steel-bracket emissive neon signs onto opposing facades."""
    objects = []
    frame_mat = _make_metal_material("Neon Sign Iron Frame", (0.042, 0.046, 0.052), 0.82, 0.44)
    north = sorted([b for b in buildings if b["pos"].y > 0], key=lambda b: b["pos"].x)
    south = sorted([b for b in buildings if b["pos"].y < 0], key=lambda b: b["pos"].x)

    # 3 distinct high-contrast urban neon signs casting colored reflections onto the wet street
    sign_specs = []
    if north:
        b0 = north[0]
        # Vertical crimson-magenta neon blade sign on North Tenement
        sign_specs.append({
            "name": "Neon Blade Magenta",
            "wall_x": b0["pos"].x + 1.85,
            "wall_y": b0["min"].y,
            "dir_y": -1.0,
            "z": 4.95,
            "length_out": 0.92,
            "height": 2.15,
            "thickness": 0.14,
            "vertical": True,
            "base_rgb": (0.34, 0.03, 0.12),
            "emit_rgb": (0.86, 0.06, 0.32),
            "accent_rgb": (1.0, 0.42, 0.62),
        })
    if south:
        b1 = south[0]
        # Horizontal electric-cyan neon lightbox on South Warehouse
        sign_specs.append({
            "name": "Neon Box Cyan",
            "wall_x": b1["pos"].x + 1.35,
            "wall_y": b1["max"].y,
            "dir_y": 1.0,
            "z": 4.15,
            "length_out": 1.22,
            "height": 0.72,
            "thickness": 0.15,
            "vertical": False,
            "base_rgb": (0.03, 0.24, 0.32),
            "emit_rgb": (0.04, 0.66, 0.88),
            "accent_rgb": (0.38, 0.94, 1.0),
        })
    if len(north) > 1:
        b2 = north[1]
        # Vertical warm sodium-gold neon sign on far North Warehouse
        sign_specs.append({
            "name": "Neon Blade Amber",
            "wall_x": b2["pos"].x - 1.35,
            "wall_y": b2["min"].y,
            "dir_y": -1.0,
            "z": 4.45,
            "length_out": 0.88,
            "height": 1.75,
            "thickness": 0.14,
            "vertical": True,
            "base_rgb": (0.36, 0.18, 0.03),
            "emit_rgb": (0.90, 0.44, 0.05),
            "accent_rgb": (1.0, 0.76, 0.24),
        })

    for spec in sign_specs:
        wx, wy, dy, sz = spec["wall_x"], spec["wall_y"], spec["dir_y"], spec["z"]
        l_out, h, t = spec["length_out"], spec["height"], spec["thickness"]
        standoff = 0.24
        center_y = wy + dy * (standoff + l_out / 2.0)

        primary_emit = _make_emissive_material(f"{spec['name']} Tube", spec["base_rgb"], spec["emit_rgb"], 0.52)
        accent_emit = _make_emissive_material(f"{spec['name']} Accent", spec["accent_rgb"], spec["accent_rgb"], 0.88)

        # Wall mounting plate + top/bottom iron standoff brackets
        objects.append(_create_box(collection, f"{spec['name']} Wall Plate",
                                   (wx, wy + dy * 0.03, sz), (0.22, 0.06, h * 0.86), frame_mat, bevel_width=0.010))
        for ez in (-1.0, 1.0):
            bz = sz + ez * (h * 0.36)
            objects.append(_create_box(collection, f"{spec['name']} Strut",
                                       (wx, wy + dy * (standoff / 2.0 + 0.04), bz),
                                       (0.055, standoff + 0.08, 0.055), frame_mat, bevel_width=0.008))
        # Diagonal tension brace from top outer corner back to facade
        brace_a = Vector((wx, wy + dy * (standoff + l_out * 0.78), sz + h / 2.0 + 0.02))
        brace_b = Vector((wx, wy + dy * 0.04, sz + h / 2.0 + 0.52))
        objects.append(_create_catenary_tube(collection, f"{spec['name']} Brace",
                                             brace_a, brace_b, 0.0, 0.014, frame_mat, steps=2, sides=6))

        # Main beveled steel sign housing
        objects.append(_create_box(collection, f"{spec['name']} Casing",
                                   (wx, center_y, sz), (t, l_out, h), frame_mat, bevel_width=0.014))

        # Recessed glowing acrylic lightbox panels on BOTH +/-X faces (visible from either alley direction)
        for sx in (-1.0, 1.0):
            face_x = wx + sx * (t / 2.0 + 0.006)
            objects.append(_create_box(collection, f"{spec['name']} Glow Face",
                                       (face_x, center_y, sz), (0.016, l_out - 0.14, h - 0.14),
                                       primary_emit, bevel_width=None))
            # Accent neon glyph bars projecting slightly proud of the lightbox face
            bar_x = wx + sx * (t / 2.0 + 0.024)
            glyph_count = 5 if spec["vertical"] else 3
            for g in range(glyph_count):
                if spec["vertical"]:
                    gz = sz - h * 0.34 + g * (h * 0.68 / max(1, glyph_count - 1))
                    bar_len = (l_out - 0.26) * (0.88 if g % 2 == 0 else 0.62)
                    objects.append(_create_box(collection, f"{spec['name']} Glyph {g}",
                                               (bar_x, center_y, gz), (0.020, bar_len, 0.068),
                                               accent_emit, bevel_width=None))
                else:
                    gz = sz - h * 0.22 + g * (h * 0.44 / max(1, glyph_count - 1))
                    bar_len = (l_out - 0.24) * (0.92 if g == 1 else 0.68)
                    objects.append(_create_box(collection, f"{spec['name']} Glyph {g}",
                                               (bar_x, center_y, gz), (0.020, bar_len, 0.055),
                                               accent_emit, bevel_width=None))
    return objects


def build_ground_decals(buildings, collection):
    """Build flush cast-iron manhole covers and damp grime strips along curb-to-wall seams."""
    objects = []
    iron_mat = _make_metal_material("Street Manhole Cast Iron", (0.055, 0.058, 0.062), 0.85, 0.44)
    grime_mat = bpy.data.materials.new("Curb Wall Grime Strip")
    grime_mat.use_nodes = True
    bsdf = grime_mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.028, 0.030, 0.026, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.86
    apply_weathering(grime_mat, preset="concrete", **{"Ground Height": 0.25})

    for idx, (mx, my) in enumerate(((-5.0, 0.25), (2.2, -0.30))):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=20,
                              radius1=0.38, radius2=0.37, depth=0.012)
        mesh = bpy.data.meshes.new(f"Flush Manhole {idx}")
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(f"Flush Manhole {idx}", mesh)
        obj.location = (mx, my, 0.006)
        obj.data.materials.append(iron_mat)
        obj["foundry_beveled"] = True
        collection.objects.link(obj)
        objects.append(obj)

    for idx, b in enumerate(buildings):
        seam_y = b["min"].y - 0.08 if b["pos"].y > 0 else b["max"].y + 0.08
        objects.append(_create_box(collection, f"Wall Base Grime {idx}",
                                   (b["pos"].x, seam_y, 0.003), (b["size"].x, 0.26, 0.006),
                                   grime_mat, bevel_width=None))
    return objects


def build_urban_connectors(manifest_path, mode="aerial", name="Urban Connectors"):
    """Build manifest-driven catenary overhead cables, neon wall signage, and/or street decals."""
    _, buildings, lamps = _load_manifest_geometry(manifest_path)
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    objects = []
    if mode in ("aerial", "cables", "all"):
        objects.extend(build_catenary_cables(buildings, lamps, collection))
    if mode in ("aerial", "signs", "all"):
        objects.extend(build_neon_signage(buildings, collection))
    if mode in ("ground", "all"):
        objects.extend(build_ground_decals(buildings, collection))
    return objects


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--mode", choices=("aerial", "ground", "cables", "signs", "all"), default="all")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    if args.out.suffix.lower() != ".blend":
        parser.error("--out must end in .blend")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    parts = build_urban_connectors(args.manifest.resolve(), mode=args.mode)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(args.out.resolve()))
    print("[URBAN_CONNECTORS_OK]", json.dumps({"mode": args.mode, "parts": len(parts),
                                                "output": str(args.out.resolve())}), flush=True)


if __name__ == "__main__":
    main()
