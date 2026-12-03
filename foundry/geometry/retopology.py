"""Retopology and LOD generation (import inside Blender).

retopologize(): QuadriFlow quad remesh (built into Blender, local) -> shrinkwrap projection back onto
the source surface -> UV unwrap -> deviation measurement. lod_chain(): collapse decimation with UVs
and symmetry kept, each LOD measured against the source. Deviation is a two-way sampled Hausdorff
distance computed with BVH nearest-point queries, reported in millimetres.
"""

from __future__ import annotations

import time
from typing import Any

import bmesh
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from foundry.geometry import blender_ops as B


def _tree(obj) -> BVHTree:
    mw = obj.matrix_world
    return BVHTree.FromPolygons([mw @ v.co for v in obj.data.vertices], [tuple(p.vertices) for p in obj.data.polygons], epsilon=0.0)


def _samples(obj, n: int, rng: np.random.Generator) -> np.ndarray:
    """Area-weighted random surface samples in world space (plus all vertices)."""
    mw = np.array(obj.matrix_world)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    tris = bm.calc_loop_triangles()
    pts = np.array([[l.vert.co[:] for l in t] for t in tris])
    bm.free()
    a = 0.5 * np.linalg.norm(np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0]), axis=1)
    idx = rng.choice(len(pts), size=n, p=a / a.sum())
    u, v = rng.random(n), rng.random(n)
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    p = pts[idx, 0] + u[:, None] * (pts[idx, 1] - pts[idx, 0]) + v[:, None] * (pts[idx, 2] - pts[idx, 0])
    verts = np.array([v_.co[:] for v_ in obj.data.vertices])
    allp = np.vstack([p, verts])
    return allp @ mw[:3, :3].T + mw[:3, 3]


def deviation_mm(a, b, n: int = 40000, seed: int = 0) -> dict[str, float]:
    """Two-way sampled Hausdorff distance between the surfaces of objects a and b, in mm."""
    rng = np.random.default_rng(seed)
    ta, tb = _tree(a), _tree(b)
    from mathutils import Vector
    d_ab = np.array([tb.find_nearest(Vector(p))[3] for p in _samples(a, n, rng)])
    d_ba = np.array([ta.find_nearest(Vector(p))[3] for p in _samples(b, n, rng)])
    both = np.concatenate([d_ab, d_ba]) * 1000.0
    return {"mean_mm": round(float(both.mean()), 3), "p95_mm": round(float(np.percentile(both, 95)), 3),
            "max_mm": round(float(both.max()), 3), "samples_each_way": int(n)}


def _op(obj, op, **kw):
    for o in bpy.context.scene.objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    with bpy.context.temp_override(active_object=obj, object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
        return op(**kw)


def smart_uv(obj) -> bool:
    """Smart UV project (needs edit mode). Returns False when the operator is unavailable."""
    try:
        _op(obj, bpy.ops.object.mode_set, mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=1.15192, island_margin=0.003, scale_to_bounds=True)
        bpy.ops.object.mode_set(mode="OBJECT")
        return True
    except Exception:
        try:
            bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            pass
        return False


def retopologize(source, target_faces: int, name: str, symmetric: bool = True, preserve_sharp: bool = True,
                 sharp_angle_deg: float = 50.0) -> tuple[Any, dict]:
    """Quad retopology of a closed manifold source. Returns the new object and a report."""
    t0 = time.perf_counter()
    work = B.duplicate(source, name)
    for m in list(work.modifiers):
        work.modifiers.remove(m)
    if preserve_sharp:
        # Mark feature edges (well openings, the underbody corner) so QuadriFlow aligns to them
        # instead of folding faces across them.
        work.data.set_sharp_from_angle(angle=np.radians(sharp_angle_deg))
    res = _op(work, bpy.ops.object.quadriflow_remesh, target_faces=int(target_faces), use_mesh_symmetry=symmetric,
              use_preserve_sharp=preserve_sharp, use_preserve_boundary=True, seed=0)
    ok = "FINISHED" in res
    if not ok:
        # QuadriFlow refuses meshes that fail its own manifold/orientation precheck. Never hand back
        # the unchanged copy as if it were a retopology.
        return work, {"method": "QuadriFlow remesh (Blender built-in)", "quadriflow_finished": False,
                      "error": "QuadriFlow rejected the input (its manifold / consistent-normal precheck failed)",
                      "target_faces": int(target_faces), "source_faces": len(source.data.polygons),
                      "seconds": round(time.perf_counter() - t0, 2)}
    sw = work.modifiers.new("project", "SHRINKWRAP")
    sw.target = source
    sw.wrap_method = "NEAREST_SURFACEPOINT"
    B.apply_modifiers(work)
    uv_ok = smart_uv(work)
    B.shade_smooth(work)
    faces = list(work.data.polygons)
    quads = sum(1 for p in faces if len(p.vertices) == 4)
    rep = {
        "method": "QuadriFlow remesh (Blender built-in) + nearest-surface projection + smart UV project",
        "quadriflow_finished": ok,
        "target_faces": int(target_faces),
        "faces": len(faces),
        "quad_fraction": round(quads / max(len(faces), 1), 4),
        "source_faces": len(source.data.polygons),
        "uv_unwrapped": uv_ok,
        "deviation_from_source": deviation_mm(work, source),
        "seconds": round(time.perf_counter() - t0, 2),
    }
    return work, rep


def lod_chain(source, ratios: tuple[float, ...] = (0.5, 0.25, 0.1), prefix: str = "LOD") -> list[tuple[Any, dict]]:
    """Collapse-decimate copies of source (UVs and symmetry kept)."""
    out = []
    for k, r in enumerate(ratios, start=1):
        t0 = time.perf_counter()
        lod = B.duplicate(source, f"{prefix}{k}")
        for m in list(lod.modifiers):
            lod.modifiers.remove(m)
        dec = lod.modifiers.new("decimate", "DECIMATE")
        dec.decimate_type = "COLLAPSE"
        dec.ratio = r
        dec.use_symmetry = True
        dec.symmetry_axis = "Y"
        dec.delimit = {"UV", "MATERIAL"}
        B.apply_modifiers(lod)
        B.shade_smooth(lod)
        out.append((lod, {"ratio": r, "triangles": sum(len(p.vertices) - 2 for p in lod.data.polygons),
                          "deviation_from_source": deviation_mm(lod, source), "seconds": round(time.perf_counter() - t0, 2)}))
    return out
