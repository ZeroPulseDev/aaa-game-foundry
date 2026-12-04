"""Blender side of the modeling adapter (run inside Blender 4.2+, verified on 5.3).

    blender --background --factory-startup --python-exit-code 1 --python foundry/modeling/blender_job.py -- \
        --bundle job.npz --out DIR

The bundle holds meshes (cages with edge creases, evaluated meshes, NURBS tessellations) and a
JSON manifest of tasks:

* ``subd_check``: build the cage with ``crease_edge`` values, add a Subdivision Surface modifier
  (Catmull-Clark, Keep Corners, creases on, limit surface on) at the given level, evaluate the
  depsgraph and write the evaluated vertex positions (the host compares them with the numpy core).
* ``render``: groups of objects rendered with matched cameras in a neutral studio: ``clay``,
  ``zebra`` (reflection-vector stripes, emission only), ``wire`` (wireframe over clay) and ``cage``
  (control cage edges drawn over clay).
* ``export``: GLB export of a group, re-import and count / topology checks (bmesh) plus a BVH
  self-overlap test.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from foundry.automotive import blender_build as BB  # noqa: E402  (studio, cam, make_mat)


def load(z, key):
    v = z[f"{key}_v"]
    sizes = z[f"{key}_fs"]
    flat = z[f"{key}_fi"]
    faces, k = [], 0
    for s in sizes:
        faces.append(tuple(int(x) for x in flat[k:k + s]))
        k += s
    ce = z[f"{key}_ce"] if f"{key}_ce" in z else np.zeros((0, 2), int)
    cv = z[f"{key}_cv"] if f"{key}_cv" in z else np.zeros(0)
    cn = z[f"{key}_cn"] if f"{key}_cn" in z else np.zeros(0, int)
    return v, faces, ce, (cv, cn)


def make_obj(name, v, faces, ce=None, cv=None, coll=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(map(float, p)) for p in v], [], faces)
    me.update()
    cn = None
    if isinstance(cv, tuple):
        cv, cn = cv
    if cn is not None and len(cn):
        at = me.attributes.get("crease_vert") or me.attributes.new("crease_vert", "FLOAT", "POINT")
        vals = np.zeros(len(me.vertices), np.float32)
        vals[np.asarray(cn, int)] = 1.0
        at.data.foreach_set("value", vals)
    if ce is not None and len(ce):
        lut = {tuple(sorted(e.vertices)): e.index for e in me.edges}
        at = me.attributes.get("crease_edge") or me.attributes.new("crease_edge", "FLOAT", "EDGE")
        vals = np.zeros(len(me.edges), np.float32)
        for (a, b), c in zip(ce, cv):
            i = lut.get((int(min(a, b)), int(max(a, b))))
            if i is not None:
                vals[i] = float(c)
        at.data.foreach_set("value", vals)
    ob = bpy.data.objects.new(name, me)
    (coll or bpy.context.scene.collection).objects.link(ob)
    return ob


def evaluated_verts(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    oe = ob.evaluated_get(dg)
    me = oe.to_mesh()
    v = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get("co", v)
    nf = len(me.polygons)
    oe.to_mesh_clear()
    return v.reshape(-1, 3), nf


def subd_check(task, z, out):
    v, faces, ce, cv = load(z, task["key"])
    ob = make_obj("chk_" + task["key"], v, faces, ce, cv)
    md = ob.modifiers.new("subd", "SUBSURF")
    md.levels = md.render_levels = int(task["levels"])
    md.subdivision_type = "CATMULL_CLARK"
    md.boundary_smooth = "PRESERVE_CORNERS"
    md.use_creases = True
    md.use_limit_surface = bool(task.get("limit", True))
    md.quality = 3
    ev, nf = evaluated_verts(ob)
    np.save(out / f"subd_{task['key']}.npy", ev)
    bpy.data.objects.remove(ob)
    return {"key": task["key"], "verts": int(len(ev)), "faces": int(nf)}


def zebra_material():
    zm = bpy.data.materials.new("zebra")
    zm.use_nodes = True
    nt = zm.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = 40.0
    sn = nt.nodes.new("ShaderNodeMath")
    sn.operation = "SINE"
    gt = nt.nodes.new("ShaderNodeMath")
    gt.operation = "GREATER_THAN"
    gt.inputs[1].default_value = 0.0
    em = nt.nodes.new("ShaderNodeEmission")
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tc.outputs["Reflection"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], mul.inputs[0])
    nt.links.new(mul.outputs[0], sn.inputs[0])
    nt.links.new(sn.outputs[0], gt.inputs[0])
    nt.links.new(gt.outputs[0], em.inputs["Color"])
    nt.links.new(em.outputs[0], o.inputs["Surface"])
    return zm


def flat_material(name, rgb):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*rgb, 1)
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs[0], o.inputs["Surface"])
    return m


def render_group(task, z, out, mats):
    sc = bpy.context.scene
    coll = bpy.data.collections.new(task["name"])
    sc.collection.children.link(coll)
    objs = []
    for it in task["items"]:
        v, faces, _, _ = load(z, it["key"])
        ob = make_obj(it["key"], v, faces, coll=coll)
        for p in ob.data.polygons:
            p.use_smooth = True
        objs.append(ob)
    cage_objs = []
    for it in task.get("cages", []):
        v, faces, _, _ = load(z, it["key"])
        ob = make_obj("cage_" + it["key"], v, faces, coll=coll)
        md = ob.modifiers.new("w", "WIREFRAME")
        md.thickness = float(task.get("cage_wire", 0.0035))
        md.use_replace = True
        ob.data.materials.append(mats["cage"])
        cage_objs.append(ob)
    cam_spec = task["camera"]
    paths = {}
    for kind in task["kinds"]:
        extra = []
        for ob in objs:
            ob.data.materials.clear()
            ob.data.materials.append(mats["zebra"] if kind == "zebra" else mats["clay"])
        for ob in cage_objs:
            ob.hide_render = kind != "cage"
        if kind == "wire":
            for ob in objs:
                d = ob.copy()
                d.data = ob.data
                coll.objects.link(d)
                md = d.modifiers.new("w", "WIREFRAME")
                md.thickness = float(task.get("wire", 0.0012))
                md.use_replace = True
                md.material_offset = 1
                d.data.materials.append(mats["wire"])
                extra.append(d)
        for vi, (loc, tgt, lens) in enumerate(cam_spec):
            c = BB.cam(f"cam_{task['name']}_{vi}", loc, tgt, None, lens)
            sc.camera = c
            sc.render.resolution_x, sc.render.resolution_y = task.get("res", [1200, 900])
            p = out / f"{task['name']}_{kind}_v{vi}.png"
            sc.render.filepath = str(p)
            bpy.ops.render.render(write_still=True)
            paths[f"{kind}_v{vi}"] = p.name
            bpy.data.objects.remove(c)
        for d in extra:
            if len(d.data.materials) > 1:
                d.data.materials.pop()
            bpy.data.objects.remove(d)
    for ob in objs + cage_objs:
        bpy.data.objects.remove(ob)
    bpy.data.collections.remove(coll)
    return paths


def _mesh_report(ob, src):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    nonman = sum(1 for e in bm.edges if not e.is_manifold and not e.is_boundary)
    zero = sum(1 for f in bm.faces if f.calc_area() < 1e-12)
    tri = sum(len(f.verts) - 2 for f in bm.faces)
    bvh = BVHTree.FromBMesh(bm)
    pairs = bvh.overlap(bvh)
    bm.faces.ensure_lookup_table()
    real = 0
    for a, b in pairs:
        if a == b:
            continue
        va = set(v.index for v in bm.faces[a].verts)
        vb = set(v.index for v in bm.faces[b].verts)
        if va & vb:
            continue
        real += 1
    bm.free()
    return {"triangles_after_reimport": tri, "non_manifold_edges": nonman, "zero_area_faces": zero, "self_overlap_pairs": real // 2, "source": src}


def _corner_normals(ob):
    me = ob.data
    pos = [tuple(me.vertices[l.vertex_index].co) for l in me.loops]
    nrm = [tuple(cn.vector) for cn in me.corner_normals]
    return pos, nrm


def _normal_consistency(src_pos, src_nrm, ob):
    """Angle between the source mesh's smooth corner normals and the re-imported mesh's, matched by
    corner position (KD tree). Measures that export/import preserves shading normals."""
    from mathutils import kdtree
    kd = kdtree.KDTree(len(src_pos))
    for i, p in enumerate(src_pos):
        kd.insert(p, i)
    kd.balance()
    pos, nrm = _corner_normals(ob)
    ang = []
    for p, n in zip(pos, nrm):
        best = None
        for (_, i, d) in kd.find_n(p, 8):
            if d > 1e-5:
                break
            a = Vector(src_nrm[i]).angle(Vector(n), 0.0)
            best = a if best is None else min(best, a)
        if best is not None:
            ang.append(math.degrees(best))
    ang.sort()
    if not ang:
        return {"matched_corners": 0}
    return {"matched_corners": len(ang), "p95_deg": round(ang[int(0.95 * (len(ang) - 1))], 4), "max_deg": round(ang[-1], 4)}


def export_group(task, z, out):
    for ob in list(bpy.context.scene.objects):
        ob.select_set(False)
    objs = []
    src = {}
    src_norm = {}
    for it in task["items"]:
        v, faces, _, _ = load(z, it["key"])
        ob = make_obj(it["key"], v, faces)
        for poly in ob.data.polygons:
            poly.use_smooth = True
        ob.select_set(True)
        objs.append(ob)
        tri = sum(len(f) - 2 for f in faces)
        src[it["key"]] = {"verts": len(v), "faces": len(faces), "triangles": tri}
        src_norm[it["key"]] = _corner_normals(ob)
    rep = {}
    fmts = task.get("formats", ["glb"])
    paths = {}
    for fmt in fmts:
        p = out / f"{task['name']}.{fmt}"
        if fmt == "glb":
            bpy.ops.export_scene.gltf(filepath=str(p), export_format="GLB", use_selection=True, export_apply=True)
        else:
            bpy.ops.export_scene.fbx(filepath=str(p), use_selection=True, apply_unit_scale=True, apply_scale_options="FBX_SCALE_ALL",
                                     axis_forward="-Z", axis_up="Y", mesh_smooth_type="FACE")
        paths[fmt] = p
    for ob in objs:
        bpy.data.objects.remove(ob)
    for fmt, p in paths.items():
        before = set(bpy.data.objects)
        if fmt == "glb":
            bpy.ops.import_scene.gltf(filepath=str(p))
        else:
            bpy.ops.import_scene.fbx(filepath=str(p), axis_forward="-Z", axis_up="Y")
        new = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
        r = {"path": p.name, "bytes": p.stat().st_size, "objects": {}}
        for ob in new:
            bpy.context.view_layer.update()
            if fmt == "fbx":
                ob.data.transform(ob.matrix_world)
                ob.matrix_world.identity()
            key = ob.name.split(".")[0]
            o = _mesh_report(ob, src.get(key))
            if key in src_norm:
                o["normals_vs_source"] = _normal_consistency(*src_norm[key], ob)
            r["objects"][ob.name] = o
        if task.get("reimport_render") and fmt == "glb":
            spec = task["reimport_render"]
            for ob in new:
                ob.data.materials.clear()
                ob.data.materials.append(spec["_mat"])
            sc = bpy.context.scene
            for vi, (loc, tgt, lens) in enumerate(spec["camera"]):
                c = BB.cam(f"cam_re_{vi}", loc, tgt, None, lens)
                sc.camera = c
                sc.render.resolution_x, sc.render.resolution_y = spec.get("res", [1200, 900])
                pp = out / f"{task['name']}_reimport_v{vi}.png"
                sc.render.filepath = str(pp)
                bpy.ops.render.render(write_still=True)
                r.setdefault("renders", []).append(pp.name)
                bpy.data.objects.remove(c)
        for ob in new:
            bpy.data.objects.remove(ob)
        for o in list(bpy.data.objects):
            if o.type == "EMPTY" and o not in before:
                bpy.data.objects.remove(o)
        rep[fmt] = r
    # backwards-compatible top level (GLB)
    if "glb" in rep:
        out_rep = dict(rep["glb"])
        out_rep["formats"] = rep
        return out_rep
    return {"formats": rep}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    z = np.load(a.bundle)
    tasks = json.loads(bytes(z["manifest"]).decode())
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    res = {"subd_check": [], "renders": {}, "exports": {}}
    need_render = any(t["type"] == "render" for t in tasks)
    if need_render:
        ground = BB.studio((1200, 900))
        ground.hide_render = True  # components float: ground hidden so it never occludes undersides
        mats = {"clay": BB.make_mat("clay", True), "zebra": zebra_material(), "wire": flat_material("wire", (0.02, 0.02, 0.025)),
                "cage": flat_material("cage", (0.95, 0.35, 0.05))}
    for t in tasks:
        if t["type"] == "subd_check":
            res["subd_check"].append(subd_check(t, z, out))
        elif t["type"] == "render":
            res["renders"][t["name"]] = render_group(t, z, out, mats)
        elif t["type"] == "export":
            if t.get("reimport_render"):
                if not need_render:
                    raise RuntimeError("reimport_render needs a render task in the same bundle")
                t["reimport_render"]["_mat"] = mats["clay"]
            res["exports"][t["name"]] = export_group(t, z, out)
    (out / "blender_job_result.json").write_text(json.dumps(res, indent=2))
    print("[MODELING_BLENDER_OK]")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
