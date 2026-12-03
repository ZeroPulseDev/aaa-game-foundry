"""Blender-side geometry operations (import only inside Blender).

Context-free where possible: modifiers are applied through the evaluated depsgraph instead of
bpy.ops, so the functions work in background mode without a 3D viewport.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from foundry.geometry.meshdata import MeshData


# ---------------------------------------------------------------- mesh bridge

def mesh_to_object(mesh: MeshData, name: str | None = None, collection: bpy.types.Collection | None = None,
                   material: bpy.types.Material | None = None) -> bpy.types.Object:
    me = bpy.data.meshes.new(name or mesh.name)
    me.from_pydata(mesh.vertices.tolist(), [], mesh.faces)
    if mesh.uvs is not None:
        layer = me.uv_layers.new(name="UVMap")
        flat = [c for face in mesh.uvs for c in face]
        layer.data.foreach_set("uv", np.asarray(flat, dtype=np.float32).ravel())
    me.validate(clean_customdata=False)
    me.update()
    obj = bpy.data.objects.new(name or mesh.name, me)
    (collection or bpy.context.scene.collection).objects.link(obj)
    if material is not None:
        me.materials.append(material)
    return obj


def object_to_meshdata(obj: bpy.types.Object, component_type: str, world: bool = True) -> MeshData:
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    n = len(me.vertices)
    co = np.empty(n * 3, dtype=np.float64)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    if world:
        mw = np.array(obj.matrix_world)
        co = co @ mw[:3, :3].T + mw[:3, 3]
    faces = [list(p.vertices) for p in me.polygons]
    material_names = [m.name if m else "" for m in obj.data.materials]
    face_materials = [material_names[p.material_index] if p.material_index < len(material_names) else "" for p in me.polygons]
    uvs = None
    if me.uv_layers.active is not None:
        data = me.uv_layers.active.data
        flat = np.empty(len(data) * 2, dtype=np.float64)
        data.foreach_get("uv", flat)
        flat = flat.reshape(-1, 2)
        uvs = [[tuple(flat[li]) for li in p.loop_indices] for p in me.polygons]
    ev.to_mesh_clear()
    return MeshData(obj.name, co, faces, uvs, component_type, metadata={"face_materials": face_materials})


def apply_modifiers(obj: bpy.types.Object) -> None:
    """Bake the evaluated mesh into the object's data and drop the modifier stack."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    new = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
    old = obj.data
    obj.modifiers.clear()
    obj.data = new
    if old.users == 0:
        bpy.data.meshes.remove(old)


def duplicate(obj: bpy.types.Object, name: str, collection: bpy.types.Collection | None = None) -> bpy.types.Object:
    dup = obj.copy()
    dup.data = obj.data.copy()
    dup.name = name
    dup.data.name = name
    (collection or bpy.context.scene.collection).objects.link(dup)
    return dup


def shade_smooth(obj: bpy.types.Object) -> None:
    obj.data.shade_smooth()


# ---------------------------------------------------------------- validation helpers

def self_intersections(obj: bpy.types.Object) -> int:
    """Count pairs of faces that intersect without sharing a vertex (BVH overlap)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    tree = BVHTree.FromBMesh(bm, epsilon=0.0)
    pairs = tree.overlap(tree)
    faces = bm.faces
    count = 0
    seen = set()
    for a, b in pairs:
        if a == b:
            continue
        key = (min(a, b), max(a, b))
        if key in seen:
            continue
        seen.add(key)
        va = {v.index for v in faces[a].verts}
        if va.intersection(v.index for v in faces[b].verts):
            continue
        count += 1
    bm.free()
    return count


# ---------------------------------------------------------------- modelling operations

def make_material(name: str, rgba: tuple[float, float, float, float], metallic: float = 0.0, roughness: float = 0.5) -> bpy.types.Material:
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.diffuse_color = rgba
    mat.metallic = metallic
    mat.roughness = roughness
    return mat


def cylinder(name: str, radius: float, depth: float, segments: int, matrix: Matrix,
             material: bpy.types.Material | None = None, collection=None) -> bpy.types.Object:
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segments, radius1=radius, radius2=radius,
                          depth=depth, matrix=matrix, calc_uvs=False)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    (collection or bpy.context.scene.collection).objects.link(obj)
    if material is not None:
        me.materials.append(material)
    return obj


def join_meshes(objs: list[bpy.types.Object], name: str) -> bpy.types.Object:
    """Join several mesh objects into one (data-level, no bpy.ops)."""
    bm = bmesh.new()
    mats: list[bpy.types.Material] = []
    for o in objs:
        tmp = bmesh.new()
        tmp.from_mesh(o.data)
        tmp.transform(o.matrix_world)
        for f in tmp.faces:
            m = o.data.materials[f.material_index] if o.data.materials else None
            if m is not None and m not in mats:
                mats.append(m)
            f.material_index = mats.index(m) if m is not None else 0
        me_tmp = bpy.data.meshes.new("tmp")
        tmp.to_mesh(me_tmp)
        tmp.free()
        bm.from_mesh(me_tmp)
        bpy.data.meshes.remove(me_tmp)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    for o in objs:
        bpy.data.objects.remove(o, do_unlink=True)
    return obj


def boolean_difference(target: bpy.types.Object, cutter: bpy.types.Object, remove_cutter: bool = True) -> dict[str, Any]:
    """Exact boolean difference, applied. Cutter materials are transferred so cut faces stay identifiable."""
    before = len(target.data.polygons)
    mod = target.modifiers.new("foundry_boolean", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.solver = "EXACT"
    mod.object = cutter
    if hasattr(mod, "material_mode"):
        mod.material_mode = "TRANSFER"
    cutter.hide_render = True
    cutter.hide_viewport = True
    apply_modifiers(target)
    if remove_cutter:
        bpy.data.objects.remove(cutter, do_unlink=True)
    cleaned = cleanup(target)
    return {"faces_before": before, "faces_after": len(target.data.polygons), **cleaned}


def cleanup(obj: bpy.types.Object, merge_dist: float = 1e-6) -> dict[str, int]:
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    v0 = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=merge_dist)
    merged = v0 - len(bm.verts)
    res = bmesh.ops.dissolve_degenerate(bm, dist=merge_dist, edges=bm.edges)
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return {"merged_vertices": merged, "removed_loose_vertices": len(loose)}


def triangulate_for_export(obj: bpy.types.Object, collapse_m: float = 5e-5) -> dict[str, int]:
    """Game-mesh triangulation: beauty triangulation, edge flips that maximise the minimum angle,
    then collapse of edges shorter than collapse_m (boolean slivers that no triangulation fixes)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    f0 = len(bm.faces)
    bmesh.ops.triangulate(bm, faces=bm.faces, quad_method="BEAUTY", ngon_method="BEAUTY")
    # (edge flips via beautify_fill were tried and removed: they cross UV seams and create overlaps)
    v0 = len(bm.verts)
    bmesh.ops.dissolve_degenerate(bm, dist=collapse_m, edges=bm.edges)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3], quad_method="BEAUTY", ngon_method="BEAUTY")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    out = {"polygons_before": f0, "triangles_after": len(bm.faces), "vertices_collapsed": v0 - len(bm.verts)}
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return out


def merge_close_in_region(obj: bpy.types.Object, dist: float, region: callable) -> int:
    """Merge vertices closer than dist, only where region(co) is True. Used to remove the very
    short edges an exact boolean leaves along a cut before that cut is bevelled."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    verts = [v for v in bm.verts if region(v.co)]
    n0 = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=verts, dist=dist)
    merged = n0 - len(bm.verts)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return merged


def bevel_feature_edges(obj: bpy.types.Object, width: float, segments: int, min_angle_deg: float,
                        region: callable | None = None) -> int:
    """Bevel edges sharper than min_angle_deg (optionally only where region(midpoint) is True)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    edges = []
    for e in bm.edges:
        if len(e.link_faces) != 2:
            continue
        ang = math.degrees(e.link_faces[0].normal.angle(e.link_faces[1].normal, 0.0))
        if ang < min_angle_deg:
            continue
        mid = (e.verts[0].co + e.verts[1].co) / 2
        if region is None or region(mid):
            edges.append(e)
    if edges:
        bmesh.ops.bevel(bm, geom=edges, offset=width, offset_type="OFFSET", profile_type="SUPERELLIPSE",
                        segments=segments, profile=0.5, affect="EDGES", clamp_overlap=True)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return len(edges)


def well_uv(obj: bpy.types.Object, face_filter: callable, axis_point: Vector, box: tuple[float, float, float, float]) -> int:
    """UVs for a cylindrical pocket around a Y axis: walls unwrap by (angle, depth) into the left part of
    the box, end caps and other Y-facing faces project planar (x, z) into the right part."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    uv = bm.loops.layers.uv.active or bm.loops.layers.uv.new("UVMap")
    faces = [f for f in bm.faces if face_filter(f, uv)]
    if not faces:
        bm.free()
        return 0
    u0, v0, u1, v1 = box
    split = u0 + 0.7 * (u1 - u0)
    walls = [f for f in faces if abs(f.normal.y) < 0.7]
    caps = [f for f in faces if abs(f.normal.y) >= 0.7]
    if walls:
        ys = [l.vert.co.y for f in walls for l in f.loops]
        lo, hi = min(ys), max(ys)
        for f in walls:
            angs = [math.atan2(l.vert.co.z - axis_point.z, l.vert.co.x - axis_point.x) for l in f.loops]
            if max(angs) - min(angs) > math.pi:
                angs = [a + 2 * math.pi if a < 0 else a for a in angs]
            for l, a in zip(f.loops, angs):
                l[uv].uv = (u0 + (a + math.pi) / (3 * math.pi) * (split - u0 - 0.002),
                            v0 + (l.vert.co.y - lo) / max(hi - lo, 1e-9) * (v1 - v0))
    if caps:
        xs = [l.vert.co.x for f in caps for l in f.loops]
        zs = [l.vert.co.z for f in caps for l in f.loops]
        span = max(max(xs) - min(xs), max(zs) - min(zs), 1e-9)
        size = min(u1 - split, v1 - v0)
        for f in caps:
            for l in f.loops:
                l[uv].uv = (split + (l.vert.co.x - min(xs)) / span * size, v0 + (l.vert.co.z - min(zs)) / span * size)
    bm.to_mesh(obj.data)
    bm.free()
    return len(faces)


def cylindrical_uv(obj: bpy.types.Object, face_filter: callable, axis_point: Vector, axis: int, box: tuple[float, float, float, float]) -> int:
    """Unwrap the faces chosen by face_filter cylindrically around an axis into a UV box."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    uv = bm.loops.layers.uv.active or bm.loops.layers.uv.new("UVMap")
    faces = [f for f in bm.faces if face_filter(f)]
    if not faces:
        bm.free()
        return 0
    axes = [i for i in range(3) if i != axis]
    along = [l.vert.co[axis] for f in faces for l in f.loops]
    lo, hi = min(along), max(along)
    u0, v0, u1, v1 = box
    for f in faces:
        angs = []
        for l in f.loops:
            d = l.vert.co - axis_point
            angs.append(math.atan2(d[axes[1]], d[axes[0]]))
        # keep each face on one side of the seam
        if max(angs) - min(angs) > math.pi:
            angs = [a + 2 * math.pi if a < 0 else a for a in angs]
        for l, a in zip(f.loops, angs):
            t = (a + math.pi) / (3 * math.pi)  # angles span (-pi, 2pi]
            s = (l.vert.co[axis] - lo) / max(hi - lo, 1e-9)
            l[uv].uv = (u0 + t * (u1 - u0), v0 + s * (v1 - v0))
    bm.to_mesh(obj.data)
    bm.free()
    return len(faces)


# ---------------------------------------------------------------- scene, hierarchy and export

def empty(name: str, location: Iterable[float], parent: bpy.types.Object | None = None) -> bpy.types.Object:
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = "ARROWS"
    e.empty_display_size = 0.2
    bpy.context.scene.collection.objects.link(e)
    e.location = Vector(location)
    if parent is not None:
        set_parent_keep_transform(e, parent)
    return e


def set_parent_keep_transform(child: bpy.types.Object, parent: bpy.types.Object) -> None:
    bpy.context.view_layer.update()
    mw = child.matrix_world.copy()
    child.parent = parent
    child.matrix_world = mw


def set_origin(obj: bpy.types.Object, pivot_world: Vector) -> None:
    """Move an object's origin to pivot_world without moving its geometry."""
    bpy.context.view_layer.update()
    mw = obj.matrix_world
    local = mw.inverted() @ pivot_world
    obj.data.transform(Matrix.Translation(-local))
    obj.matrix_world = mw @ Matrix.Translation(local)


def hierarchy_record(root: bpy.types.Object) -> list[dict[str, Any]]:
    bpy.context.view_layer.update()
    out = []

    def walk(o):
        rec = {
            "name": o.name,
            "type": o.type,
            "parent": o.parent.name if o.parent else None,
            "pivot_world_m": [round(c, 6) for c in o.matrix_world.translation],
            "matrix_world": [[round(c, 6) for c in row] for row in o.matrix_world],
        }
        if o.type == "MESH":
            rec["vertices"] = len(o.data.vertices)
            rec["faces"] = len(o.data.polygons)
            rec["materials"] = [m.name for m in o.data.materials if m]
            pts = [o.matrix_world @ v.co for v in o.data.vertices]
            rec["bbox_world_m"] = [[round(min(p[i] for p in pts), 5) for i in range(3)], [round(max(p[i] for p in pts), 5) for i in range(3)]]
        out.append(rec)
        for c in sorted(o.children, key=lambda c: c.name):
            walk(c)

    walk(root)
    return out


def select_tree(root: bpy.types.Object) -> list[bpy.types.Object]:
    for o in bpy.context.scene.objects:
        o.select_set(False)
    objs = [root, *root.children_recursive]
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = root
    return objs


# ---------------------------------------------------------------- rendering

def setup_workbench(resolution: tuple[int, int] = (1280, 720), color_type: str = "MATERIAL") -> None:
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.render.resolution_x, sc.render.resolution_y = resolution
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = False
    sh = sc.display.shading
    sh.light = "STUDIO"
    sh.color_type = color_type
    sh.show_cavity = True
    sh.cavity_type = "BOTH"
    sh.show_shadows = False
    sh.show_specular_highlight = True
    if sc.world is None:
        sc.world = bpy.data.worlds.new("World")
    sc.world.color = (1.0, 1.0, 1.0)
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "Standard"  # neutral: white stays white, no filmic dimming
    # Blender writes render metadata into PNG text chunks, including the absolute .blend path.
    # Evidence images are published, so every stamp field is switched off.
    for attr in dir(sc.render):
        if attr.startswith("use_stamp"):
            try:
                setattr(sc.render, attr, False)
            except (AttributeError, TypeError):
                pass


def camera(name: str, location, target, ortho_scale: float | None = None, lens: float = 50.0, up=(0, 0, 1)) -> bpy.types.Object:
    cam_data = bpy.data.cameras.new(name)
    if ortho_scale is not None:
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = ortho_scale
    else:
        cam_data.lens = lens
    cam_data.clip_end = 200.0
    cam = bpy.data.objects.new(name, cam_data)
    bpy.context.scene.collection.objects.link(cam)
    cam.location = Vector(location)
    direction = Vector(target) - Vector(location)
    cam.rotation_euler = direction.to_track_quat("-Z", "Y" if abs(direction.normalized().z) < 0.99 else "X").to_euler()
    if abs(direction.normalized().z) >= 0.99:
        # Looking straight down: put +X (the nose) on the left of the frame to match the reference sheets.
        cam.rotation_euler = (0.0, 0.0, math.pi)
    return cam


def render(cam: bpy.types.Object, path: str, visible: list[bpy.types.Object]) -> str:
    sc = bpy.context.scene
    keep = set(visible)
    for o in sc.objects:
        if o.type in ("MESH", "CURVE"):
            o.hide_render = o not in keep
    sc.camera = cam
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    return path


def wire_overlay(obj: bpy.types.Object, thickness: float, material: bpy.types.Material) -> bpy.types.Object:
    w = duplicate(obj, obj.name + "_wire")
    w.data.materials.clear()
    w.data.materials.append(material)
    mod = w.modifiers.new("wire", "WIREFRAME")
    mod.thickness = thickness
    mod.use_replace = True
    mod.use_even_offset = True
    return w
