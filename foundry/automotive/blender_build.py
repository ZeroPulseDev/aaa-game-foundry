"""Blender stage for the automotive system (run inside Blender).

    blender --background --factory-startup --python-exit-code 1 --python foundry/automotive/blender_build.py -- \
        --bundle exterior.npz --out DIR [--renders clay,wire,zebra] [--export] [--blend]

Builds one object per component with real materials, parents them under a vehicle root with
independent wheel pivots, renders neutral-light views (front, rear, side, top, two perspectives),
wireframe and zebra passes, and exports GLB and FBX. Nothing here alters geometry except the
export triangulation, which is checked again after re-import by the validation step.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

MATS = {
    # name: (base rgb, metallic, roughness, extra)
    "paint": ((0.42, 0.43, 0.45), 0.0, 0.36, {"coat": 0.5}),
    "clay": ((0.40, 0.385, 0.37), 0.0, 0.5, {}),
    "gloss_black": ((0.012, 0.012, 0.013), 0.0, 0.12, {"coat": 0.8}),
    "satin_black": ((0.02, 0.02, 0.022), 0.0, 0.55, {}),
    "rubber": ((0.025, 0.025, 0.027), 0.0, 0.82, {}),
    "rubber_sidewall": ((0.03, 0.03, 0.032), 0.0, 0.7, {}),
    "chrome": ((0.85, 0.86, 0.88), 1.0, 0.06, {}),
    "aluminium": ((0.72, 0.73, 0.75), 1.0, 0.28, {}),
    "dark_alloy": ((0.09, 0.09, 0.1), 1.0, 0.32, {}),
    "brake_disc": ((0.32, 0.31, 0.30), 1.0, 0.45, {}),
    "caliper": ((0.62, 0.05, 0.04), 0.0, 0.35, {"coat": 0.6}),
    "glass": ((0.02, 0.025, 0.03), 0.0, 0.03, {"alpha": 0.82}),
    "lens": ((0.9, 0.9, 0.92), 0.0, 0.02, {"alpha": 0.25}),
    "lens_red": ((0.55, 0.01, 0.01), 0.0, 0.05, {"alpha": 0.7}),
    "lamp_housing": ((0.03, 0.03, 0.035), 0.4, 0.35, {}),
    "reflector": ((0.9, 0.9, 0.92), 1.0, 0.08, {}),
    "drl": ((1.0, 1.0, 1.0), 0.0, 0.3, {"emit": ((1.0, 0.97, 0.92), 6.0)}),
    "tail_emit": ((0.8, 0.02, 0.02), 0.0, 0.3, {"emit": ((1.0, 0.02, 0.01), 4.0)}),
    "grille_mesh": ((0.015, 0.015, 0.017), 0.3, 0.4, {}),
    "carbon": ((0.03, 0.03, 0.034), 0.2, 0.25, {"coat": 0.7}),
    "underbody": ((0.03, 0.03, 0.03), 0.0, 0.8, {}),
    "interior_dark": ((0.02, 0.02, 0.022), 0.0, 0.7, {}),
    "plate": ((0.85, 0.85, 0.82), 0.0, 0.5, {}),
    "exhaust": ((0.35, 0.33, 0.3), 1.0, 0.3, {}),
}


def make_mat(name: str, clay_mode: bool) -> bpy.types.Material:
    rgb, met, rough, extra = MATS.get(name, MATS["paint"])
    if clay_mode and name in ("paint",):
        rgb, met, rough, extra = MATS["clay"]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Metallic"].default_value = met
    b.inputs["Roughness"].default_value = rough
    if "coat" in extra and "Coat Weight" in b.inputs:
        b.inputs["Coat Weight"].default_value = extra["coat"]
        b.inputs["Coat Roughness"].default_value = 0.04
    if "alpha" in extra:
        b.inputs["Alpha"].default_value = extra["alpha"]
        try:
            m.surface_render_method = "BLENDED"
        except AttributeError:
            pass
    if "emit" in extra:
        col, strength = extra["emit"]
        b.inputs["Emission Color"].default_value = (*col, 1.0)
        b.inputs["Emission Strength"].default_value = strength
    return m


def load_bundle(path: str):
    z = np.load(path)
    idx = json.loads(bytes(z["index"]).decode())
    comps = []
    for c in idx["components"]:
        i = c["i"]
        v = z[f"v{i}"]
        sizes = z[f"fs{i}"]
        flat = z[f"fi{i}"]
        faces = []
        k = 0
        for s in sizes:
            faces.append(tuple(int(x) for x in flat[k:k + s]))
            k += s
        comps.append((c, v, faces))
    return comps, idx.get("extra", {})


def build_objects(comps, clay: bool):
    mats: dict = {}
    root = bpy.data.objects.new("vehicle_root", None)
    bpy.context.scene.collection.objects.link(root)
    groups: dict = {}
    objs = []
    for c, v, faces in comps:
        me = bpy.data.meshes.new(c["name"])
        me.from_pydata(v.tolist(), [], faces)
        me.validate(clean_customdata=False)
        me.update()
        ob = bpy.data.objects.new(c["name"], me)
        bpy.context.scene.collection.objects.link(ob)
        mname = c["material"]
        if mname not in mats:
            mats[mname] = make_mat(mname, clay)
        me.materials.append(mats[mname])
        for extra_mat in c["meta"].get("extra_materials", []):
            if extra_mat not in mats:
                mats[extra_mat] = make_mat(extra_mat, clay)
            me.materials.append(mats[extra_mat])
        mids = c["meta"].get("face_material_index")
        if mids:
            me.polygons.foreach_set("material_index", mids)
        for p in me.polygons:
            p.use_smooth = True
        try:
            me.set_sharpness_by_angle(angle=math.radians(c["meta"].get("smooth_angle", 38)))
        except Exception:
            pass
        grp = c["meta"].get("group", "body")
        chain = [(c["meta"].get("group_parent"), c["meta"].get("pivot")), (grp, c["meta"].get("pivot"))]
        parent_obj = root
        for gname, pivot in chain:
            if not gname:
                continue
            if gname not in groups:
                g = bpy.data.objects.new(gname, None)
                bpy.context.scene.collection.objects.link(g)
                if pivot:
                    g.location = Vector(pivot)
                bpy.context.view_layer.update()
                g.parent = parent_obj
                g.matrix_parent_inverse = parent_obj.matrix_world.inverted()
                groups[gname] = g
            parent_obj = groups[gname]
        g = groups[grp]
        ob.parent = g
        ob.matrix_parent_inverse = g.matrix_world.inverted()
        ob["category"] = c["category"]
        objs.append(ob)
    return root, objs, groups


def studio(res=(1600, 900)):
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast" if "AgX - Medium High Contrast" in [l.name for l in []] else "None"
    try:
        sc.eevee.taa_render_samples = 64
        sc.eevee.use_raytracing = True
        sc.eevee.use_shadows = True
    except AttributeError:
        pass
    for attr in dir(sc.render):
        if attr.startswith("use_stamp"):
            try:
                setattr(sc.render, attr, False)
            except (AttributeError, TypeError):
                pass
    w = bpy.data.worlds.new("studio")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    # Neutral vertical gradient: brighter above, darker below, no hue.
    tex = w.node_tree.nodes.new("ShaderNodeTexCoord")
    sep = w.node_tree.nodes.new("ShaderNodeSeparateXYZ")
    ramp = w.node_tree.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[0].color = (0.18, 0.18, 0.18, 1)
    ramp.color_ramp.elements[1].position = 0.75
    ramp.color_ramp.elements[1].color = (0.85, 0.85, 0.85, 1)
    mapn = w.node_tree.nodes.new("ShaderNodeMapRange")
    mapn.inputs["From Min"].default_value = -1
    mapn.inputs["From Max"].default_value = 1
    w.node_tree.links.new(tex.outputs["Generated"], sep.inputs[0])
    norm = w.node_tree.nodes.new("ShaderNodeVectorMath")
    norm.operation = "NORMALIZE"
    w.node_tree.links.new(tex.outputs["Generated"], norm.inputs[0])
    sep2 = w.node_tree.nodes.new("ShaderNodeSeparateXYZ")
    w.node_tree.links.new(norm.outputs[0], sep2.inputs[0])
    w.node_tree.links.new(sep2.outputs["Z"], mapn.inputs["Value"])
    w.node_tree.links.new(mapn.outputs[0], ramp.inputs["Fac"])
    w.node_tree.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.55
    # Soft key and two strip lights (studio softboxes, white).
    def area(name, loc, rot, size, energy):
        ld = bpy.data.lights.new(name, "AREA")
        ld.shape = "RECTANGLE"
        ld.size, ld.size_y = size
        ld.energy = energy
        lo = bpy.data.objects.new(name, ld)
        sc.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = rot
        return lo
    area("key_top", (0, 0, 6.0), (0, 0, 0), (6.0, 2.5), 900)
    area("strip_L", (0.0, 5.0, 2.2), (math.radians(-70), 0, 0), (6.0, 0.6), 350)
    area("strip_R", (0.0, -5.0, 2.2), (math.radians(70), 0, 0), (6.0, 0.6), 350)
    area("front_fill", (6.0, 0.0, 1.5), (0, math.radians(75), 0), (2.5, 1.5), 200)
    area("rear_fill", (-6.0, 0.0, 1.5), (0, math.radians(-75), 0), (2.5, 1.5), 160)
    # Ground: neutral, matte.
    me = bpy.data.meshes.new("ground")
    s = 30
    me.from_pydata([(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)], [], [(0, 1, 2, 3)])
    g = bpy.data.objects.new("ground", me)
    sc.collection.objects.link(g)
    gm = bpy.data.materials.new("ground")
    gm.use_nodes = True
    gb = gm.node_tree.nodes["Principled BSDF"]
    gb.inputs["Base Color"].default_value = (0.32, 0.32, 0.32, 1)
    gb.inputs["Roughness"].default_value = 0.9
    me.materials.append(gm)
    return g


def cam(name, loc, target, ortho=None, lens=50):
    cd = bpy.data.cameras.new(name)
    if ortho:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho
    else:
        cd.lens = lens
    cd.clip_end = 100
    ob = bpy.data.objects.new(name, cd)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = Vector(loc)
    d = Vector(target) - Vector(loc)
    if abs(d.normalized().z) > 0.99:
        ob.rotation_euler = (0, 0, 0)
    else:
        ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    return ob


VIEWS = {
    "front": ((9.0, 0, 0.62), (0, 0, 0.62), 2.6, None),
    "rear": ((-9.0, 0, 0.62), (0, 0, 0.62), 2.6, None),
    "side": ((0, 9.0, 0.62), (0, 0, 0.62), 5.2, None),
    "top": ((0, 0, 9.0), (0, 0, 0), 5.2, None),
    "persp_front": ((6.3, 4.6, 1.75), (0.15, 0, 0.55), None, 50),
    "persp_rear": ((-6.0, 4.4, 2.0), (-0.1, 0, 0.6), None, 50),
    # Phase 2B.2.1 close-ups (same neutral studio; 85 mm-equivalent framing, no depth of field).
    "close_front": ((4.6, 2.3, 1.05), (2.05, 0.30, 0.48), None, 60),
    "close_rear": ((-4.6, 2.4, 1.15), (-2.05, 0.30, 0.62), None, 60),
    "close_door": ((2.4, 4.3, 0.78), (-0.25, 0.85, 0.55), None, 50),
    "close_wheel_front": ((2.75, 2.75, 0.62), (1.325, 0.86, 0.40), None, 60),
    "close_wheel_rear": ((-2.75, 2.85, 0.68), (-1.325, 0.88, 0.42), None, 60),
    # Phase 2B.3 close-ups (same studio): fender / door shut line and the roof / glazing
    "close_fender_door": ((1.75, 3.55, 1.05), (0.45, 0.85, 0.62), None, 50),
    "close_roof": ((2.35, 2.85, 2.35), (-0.25, 0.30, 1.02), None, 50),
}


VIEW_FILTER: list[str] = []
NAME_PREFIX = ""


def render_set(prefix: str, out: Path, views=None, res=(1600, 900)):
    sc = bpy.context.scene
    paths = {}
    views = dict(views or {k: v for k, v in VIEWS.items() if not k.startswith("close_")})
    if VIEW_FILTER:
        views = {k: VIEWS[k] for k in VIEW_FILTER if k in VIEWS}
    prefix = NAME_PREFIX + prefix
    for name, (loc, tgt, ortho, lens) in views.items():
        c = cam("cam_" + name, loc, tgt, ortho, lens or 50)
        sc.camera = c
        sc.render.resolution_x, sc.render.resolution_y = res
        p = out / f"{prefix}_{name}.png"
        sc.render.filepath = str(p)
        bpy.ops.render.render(write_still=True)
        paths[name] = p.name
    return paths


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--renders", default="clay,paint,wire")
    ap.add_argument("--export", action="store_true")
    ap.add_argument("--blend", action="store_true")
    ap.add_argument("--res", default="1600x900")
    ap.add_argument("--views", default="", help="comma list restricting the views of every pass")
    ap.add_argument("--prefix", default="", help="prefix for output file names")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    global NAME_PREFIX
    VIEW_FILTER[:] = [v for v in a.views.split(",") if v]
    NAME_PREFIX = a.prefix
    res = tuple(int(x) for x in a.res.split("x"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    comps, extra = load_bundle(a.bundle)
    kinds = a.renders.split(",") if a.renders else []
    result = {"renders": {}}
    clay = "clay" in kinds
    root, objs, groups = build_objects(comps, clay=clay)
    ground = studio(res)
    if "clay" in kinds:
        result["renders"]["clay"] = render_set("clay", out, res=res)
    if "paint" in kinds:
        for ob in objs:
            for i, m in enumerate(ob.data.materials):
                if m.name.startswith("paint"):
                    ob.data.materials[i] = bpy.data.materials.get("paint_real") or _paint_real()
        result["renders"]["paint"] = render_set("paint", out, res=res)
    if "wire" in kinds:
        wm = bpy.data.materials.new("wire")
        wm.use_nodes = True
        wm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.0, 0.01, 0.03, 1)
        lm = make_mat("clay", True)
        wires = []
        for ob in objs:
            if ob["category"] in ("body_panel", "trim", "glass"):
                d = ob.copy()
                d.data = ob.data.copy()
                bpy.context.scene.collection.objects.link(d)
                d.data.materials.clear()
                d.data.materials.append(wm)
                mod = d.modifiers.new("w", "WIREFRAME")
                mod.thickness = 0.0016
                mod.use_replace = True
                wires.append(d)
                ob.data.materials.clear()
                ob.data.materials.append(lm)
        views = {k: VIEWS[k] for k in ("side", "persp_front", "front", "rear", "top")}
        result["renders"]["wire"] = render_set("wire", out, views=views, res=(2000, 1125))
        for d in wires:
            bpy.data.objects.remove(d)
    if "zebra" in kinds:
        # Reflection-line (zebra) pass: stripes from the world-space reflection vector, emission
        # only, so panel continuity reads directly. Non-panel parts are flat dark grey.
        zm = bpy.data.materials.new("zebra")
        zm.use_nodes = True
        nt = zm.node_tree
        for n in list(nt.nodes):
            nt.nodes.remove(n)
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = 34.0
        sn = nt.nodes.new("ShaderNodeMath")
        sn.operation = "SINE"
        gt = nt.nodes.new("ShaderNodeMath")
        gt.operation = "GREATER_THAN"
        gt.inputs[1].default_value = 0.0
        em = nt.nodes.new("ShaderNodeEmission")
        outn = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(tc.outputs["Reflection"], sep.inputs[0])
        nt.links.new(sep.outputs["Z"], mul.inputs[0])
        nt.links.new(mul.outputs[0], sn.inputs[0])
        nt.links.new(sn.outputs[0], gt.inputs[0])
        nt.links.new(gt.outputs[0], em.inputs["Color"])
        nt.links.new(em.outputs[0], outn.inputs["Surface"])
        dm = make_mat("satin_black", False)
        dm.name = "zebra_other"
        dm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.08, 0.08, 0.085, 1)
        for ob in objs:
            ob.data.materials.clear()
            ob.data.materials.append(zm if ob["category"] in ("body_panel", "trim") and not ob.name.startswith(("door_handle", "plate")) else dm)
        views = {k: VIEWS[k] for k in ("side", "persp_front", "persp_rear", "top")}
        result["renders"]["zebra"] = render_set("zebra", out, views=views, res=res)
    if a.export:
        ground.hide_set(True)
        bpy.ops.object.select_all(action="DESELECT")
        for ob in objs + list(groups.values()) + [root]:
            ob.select_set(True)  # empties carry the wheel pivots and steering hierarchy
        bpy.ops.export_scene.gltf(filepath=str(out / "exterior.glb"), use_selection=True, export_apply=True)
        bpy.ops.export_scene.fbx(filepath=str(out / "exterior.fbx"), use_selection=True, apply_scale_options="FBX_SCALE_UNITS")
        result["exports"] = ["exterior.glb", "exterior.fbx"]
    if a.blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(out / "exterior.blend"), compress=True)
    (out / "blender_result.json").write_text(json.dumps(result, indent=2))
    print("[AUTOMOTIVE_BLENDER_OK]")


def _paint_real():
    m = make_mat("paint", False)
    m.name = "paint_real"
    return m


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
