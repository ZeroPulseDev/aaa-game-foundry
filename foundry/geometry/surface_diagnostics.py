"""Surface continuity diagnostics (run inside Blender).

    blender --background --factory-startup --python foundry/geometry/surface_diagnostics.py -- \
        --blend asset.blend --object FP01_Body_Shell --label after --out DIR [--profile reference_profile.json]

Produces, for one object:

* Zebra renders (EEVEE, per pixel): stripes of a reflected striped environment. Broken stripes mean a
  position or tangent break (G0/G1); kinked stripes mean a curvature break (G2).
* A curvature map (Workbench, vertex colours): per-vertex curvature magnitude on a log scale.
* curvature_<label>.json: curvature statistics and curvature-continuity jumps on the outer skin
  (faces whose material is not a wheel-well liner), overall and near the wheel arches.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import bmesh  # noqa: E402
import bpy  # noqa: E402
import numpy as np  # noqa: E402

from foundry.geometry import blender_ops as B  # noqa: E402


def zebra_material(freq: float = 18.0) -> bpy.types.Material:
    mat = bpy.data.materials.new("Zebra")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    neg = nt.nodes.new("ShaderNodeVectorMath"); neg.operation = "SCALE"; neg.inputs[3].default_value = -1.0
    refl = nt.nodes.new("ShaderNodeVectorMath"); refl.operation = "REFLECT"
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mul = nt.nodes.new("ShaderNodeMath"); mul.operation = "MULTIPLY"; mul.inputs[1].default_value = freq * math.pi
    sin = nt.nodes.new("ShaderNodeMath"); sin.operation = "SINE"
    gt = nt.nodes.new("ShaderNodeMath"); gt.operation = "GREATER_THAN"; gt.inputs[1].default_value = 0.0
    emit = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    L = nt.links
    L.new(geo.outputs["Incoming"], neg.inputs[0])
    L.new(neg.outputs["Vector"], refl.inputs[0])
    L.new(geo.outputs["Normal"], refl.inputs[1])
    L.new(refl.outputs["Vector"], sep.inputs[0])
    L.new(sep.outputs["Z"], mul.inputs[0])
    L.new(mul.outputs[0], sin.inputs[0])
    L.new(sin.outputs[0], gt.inputs[0])
    L.new(gt.outputs[0], emit.inputs["Color"])
    L.new(emit.outputs[0], out.inputs["Surface"])
    return mat


def vertex_curvature(obj) -> tuple[np.ndarray, np.ndarray, list]:
    """Per-vertex curvature magnitude (1/m): mean angle between the vertex normal and its neighbours'
    normals divided by the edge length. Also returns which vertices touch outer-skin faces."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bm.normal_update()
    names = [m.name if m else "" for m in obj.data.materials]
    k = np.zeros(len(bm.verts))
    outer = np.zeros(len(bm.verts), dtype=bool)
    for v in bm.verts:
        vals = []
        for e in v.link_edges:
            o = e.other_vert(v)
            ang = v.normal.angle(o.normal, 0.0)
            vals.append(ang / max(e.calc_length(), 1e-6))
        k[v.index] = float(np.mean(vals)) if vals else 0.0
        outer[v.index] = all("liner" not in names[f.material_index].lower() for f in v.link_faces) if names else True
    edges = [(e.verts[0].index, e.verts[1].index, e.calc_length()) for e in bm.edges]
    bm.free()
    return k, outer, edges


def colour_map(k: np.ndarray) -> np.ndarray:
    """Log-scaled curvature -> blue (flat) .. green .. red (tight) RGBA."""
    lk = np.log10(np.clip(k, 0.05, 200.0))
    t = (lk - np.log10(0.05)) / (np.log10(200.0) - np.log10(0.05))
    r = np.clip(1.5 * t - 0.25, 0, 1)
    g = np.clip(1.5 - np.abs(3 * t - 1.5), 0, 1)
    b = np.clip(1.25 - 1.5 * t, 0, 1)
    return np.column_stack([r, g, b, np.ones_like(t)])


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", required=True)
    ap.add_argument("--object", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--profile")
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()  # absolute: opening a .blend changes how relative paths resolve
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=a.blend)
    obj = bpy.data.objects[a.object]
    for o in bpy.data.objects:
        if o.type == "MESH" and o is not obj:
            o.hide_render = True
    obj.hide_render = False
    B.shade_smooth(obj)
    prof = json.loads(Path(a.profile).read_text(encoding="utf-8")) if a.profile else None
    L = prof["dimensions"]["length_m"] if prof else 4.5
    H = prof["dimensions"]["height_m"] if prof else 1.3
    front = max(prof["arches"], key=lambda r: r["x"]) if prof else {"x": 1.3, "z": 0.34}

    # ---- curvature statistics on the outer skin
    k, outer, edges = vertex_curvature(obj)
    mw = np.array(obj.matrix_world)
    co = np.array([mw[:3, :3] @ np.array(v.co) + mw[:3, 3] for v in obj.data.vertices])
    jumps, jumps_arch = [], []
    arches = prof["arches"] if prof else []
    for i, j, ln in edges:
        if outer[i] and outer[j]:
            d = abs(k[i] - k[j])
            jumps.append(d)
            mid = (co[i] + co[j]) / 2
            if any(abs(math.hypot(mid[0] - r["x"], mid[2] - r["z"]) - r["radius"]) < 0.08 for r in arches) and abs(mid[1]) > 0.5:
                jumps_arch.append(d)
    ko = k[outer]
    stats = {
        "object": a.object, "label": a.label, "vertices": int(len(k)), "outer_skin_vertices": int(outer.sum()),
        "curvature_per_m": {"p50": round(float(np.percentile(ko, 50)), 3), "p95": round(float(np.percentile(ko, 95)), 3),
                            "p99": round(float(np.percentile(ko, 99)), 3), "max": round(float(ko.max()), 3)},
        "curvature_jump_per_m": {"p95": round(float(np.percentile(jumps, 95)), 3), "p99": round(float(np.percentile(jumps, 99)), 3),
                                 "max": round(float(np.max(jumps)), 3)},
        "curvature_jump_near_arches_per_m": ({"p95": round(float(np.percentile(jumps_arch, 95)), 3), "p99": round(float(np.percentile(jumps_arch, 99)), 3),
                                              "max": round(float(np.max(jumps_arch)), 3), "edges": len(jumps_arch)} if jumps_arch else None),
        "method": "vertex curvature = mean(neighbour normal angle / edge length); jump = |k_i - k_j| across outer-skin edges",
    }
    (out / f"curvature_{a.label}.json").write_text(json.dumps(stats, indent=1) + "\n", encoding="utf-8")

    # ---- curvature map render (Workbench, vertex colours)
    me = obj.data
    attr = me.color_attributes.get("curvature") or me.color_attributes.new("curvature", "FLOAT_COLOR", "POINT")
    attr.data.foreach_set("color", colour_map(k).astype(np.float32).ravel())
    me.color_attributes.active_color = attr
    B.setup_workbench()
    bpy.context.scene.display.shading.color_type = "VERTEX"
    cams = {
        "persp": B.camera("dc_p", (5.2, 4.6, 2.1), (0.1, 0, 0.55), lens=50),
        "side": B.camera("dc_s", (0, 20, H / 2), (0, 0, H / 2), ortho_scale=L * 1.12),
        "arch": B.camera("dc_a", (front["x"] + 0.9, 2.6, 0.8), (front["x"], 0.8, front["z"]), lens=55),
    }
    for name, cam in cams.items():
        B.render(cam, str(out / f"curvature_{a.label}_{name}.png"), [obj])

    # ---- zebra renders (EEVEE, emission-only so lighting cannot hide anything)
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE"
    sc.view_settings.view_transform = "Standard"
    if sc.world is None:
        sc.world = bpy.data.worlds.new("World")
    sc.world.color = (0.5, 0.5, 0.55)
    z = zebra_material()
    obj.data.materials.clear()
    obj.data.materials.append(z)
    for name, cam in cams.items():
        B.render(cam, str(out / f"zebra_{a.label}_{name}.png"), [obj])
    print("[SURFACE_DIAGNOSTICS_OK]", json.dumps(stats), flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
