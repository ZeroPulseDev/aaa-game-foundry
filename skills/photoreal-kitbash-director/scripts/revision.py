"""Blender helpers for existing meshes. Coordinates in world Blender units."""
import math

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def contract(objects):
    """JSON-ready transforms, parenting and armature rest frames by stable name."""
    bpy.context.view_layer.update()
    result = {}
    for obj in objects:
        frames = {"world": list(map(list, obj.matrix_world))}
        parents = {"object": [obj.parent.name if obj.parent else None,
                              obj.parent_type, obj.parent_bone]}
        if obj.type == "ARMATURE":
            for bone in obj.data.bones:
                frames["bone/" + bone.name] = list(map(list, bone.matrix_local))
                parents["bone/" + bone.name] = bone.parent.name if bone.parent else None
        result[obj.name] = dict(kind=obj.type, parents=parents, frames=frames)
    if not result:
        raise ValueError("No controls selected")
    return result


def drift(before, after, tolerance=1e-5):
    errors = []
    for name, old in before.items():
        new = after.get(name)
        if not new or any(new[k] != old[k] for k in ("kind", "parents")):
            errors.append(name + ": missing or hierarchy changed")
            continue
        for key, frame in old["frames"].items():
            if any(not math.isclose(a, b, abs_tol=tolerance, rel_tol=0)
                   for row, other in zip(frame, new["frames"][key])
                   for a, b in zip(row, other)):
                errors.append(name + ": " + key)
    return errors


def contour(parts, label, center, radii, offset, mask=None):
    """One reversible, shared C2 displacement on undeformed, single-user panels."""
    parts = list(parts)
    c, r, d = map(Vector, (center, radii, offset))
    if (not parts or len(set(parts)) != len(parts) or not label or
            any(len(v) != 3 or not all(map(math.isfinite, v)) for v in (c, r, d))
            or min(r) <= 0 or not d.length):
        raise ValueError("Use distinct panels and valid 3D brush parameters")
    bpy.context.view_layer.update()
    plans = {}
    for obj in parts:
        if (obj.type != "MESH" or obj.mode != "OBJECT" or obj.data.users != 1
                or obj.data.shape_keys or obj.library or obj.data.library):
            raise ValueError("Expected local single-user unkeyed mesh: " + obj.name)
        group = obj.vertex_groups[mask].index if mask else None
        world = obj.matrix_world
        local = world.to_3x3().inverted() @ d
        points = []
        for vertex in obj.data.vertices:
            delta = world @ vertex.co - c
            t = max(0., 1. - math.sqrt(sum((x / y)**2 for x, y in zip(delta, r))))
            w = t**3 * (10 - 15*t + 6*t*t)
            if group is not None:
                w *= next((g.weight for g in vertex.groups if g.group == group), 0.)
            points.append(vertex.co + local*w)
        original = obj.data.vertices
        if not any(p != v.co for p, v in zip(points, original)):
            raise ValueError("Brush missed " + obj.name)
        obj.data.calc_loop_triangles()
        for tri in obj.data.loop_triangles:
            a, b, e = (points[i] for i in tri.vertices)
            if (b-a).cross(e-a).dot(tri.normal) <= 0:
                raise ValueError(f"{obj.name} triangle {tri.index} collapsed or reversed")
        plans[obj] = points
    for obj, points in plans.items():
        obj.shape_key_add(name="Basis", from_mix=False)
        key = obj.shape_key_add(name=label, from_mix=False)
        for p, co in zip(key.data, points):
            p.co = co
        key.value = 1.
    bpy.context.view_layer.update()


def sweep(moving, fixed, poses):
    """Sample evaluated surfaces. Poses are (label, world delta Matrix) pairs."""
    moving, fixed, poses = list(moving), list(fixed), list(poses)
    if not moving or not fixed or set(moving) & set(fixed) or not poses:
        raise ValueError("Need disjoint, populated mesh sets and poses")
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()

    def surface(obj):
        if obj.type != "MESH":
            raise ValueError(obj.name)
        ev = obj.evaluated_get(graph)
        mesh = ev.to_mesh()
        try:
            mesh.calc_loop_triangles()
            if not mesh.loop_triangles:
                raise ValueError("Empty surface: " + obj.name)
            return ([ev.matrix_world @ v.co for v in mesh.vertices],
                    [tuple(f.vertices) for f in mesh.loop_triangles])
        finally:
            ev.to_mesh_clear()

    def tree(vertices, faces):
        return BVHTree.FromPolygons(vertices, faces, all_triangles=True)

    obstacles = {o.name: tree(*surface(o)) for o in fixed}
    subjects = {o.name: surface(o) for o in moving}
    rows = []
    for label, transform in poses:
        contacts = []
        for name, (verts, faces) in subjects.items():
            test = tree([transform @ v for v in verts], faces)
            for other, obstacle in obstacles.items():
                hits = test.overlap(obstacle)
                if hits:
                    contacts.append(dict(moving=name, fixed=other, pairs=len(hits),
                                         first_pair=list(hits[0])))
        rows.append(dict(pose=label, contacts=contacts))
    return rows
