"""Run in a disposable background Blender process with the baseline first."""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def snapshot():
    source = bpy.context.scene
    graph = bpy.context.evaluated_depsgraph_get()
    scene = bpy.data.scenes.new("Clay review")
    clay = bpy.data.materials.new("Neutral")
    clay.use_nodes = True
    shader = clay.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (.38, .38, .38, 1)
    shader.inputs["Roughness"].default_value = .68
    bounds = []
    for obj in source.objects:
        if obj.type != "MESH" or obj.hide_render or not obj.visible_get():
            continue
        ev = obj.evaluated_get(graph)
        mesh = bpy.data.meshes.new_from_object(ev)
        if not mesh.polygons:
            continue
        mesh.materials.clear()
        mesh.materials.append(clay)
        mesh.transform(ev.matrix_world)
        if ev.matrix_world.to_3x3().determinant() < 0:
            mesh.flip_normals()
        frozen = bpy.data.objects.new(obj.name + ".review", mesh)
        scene.collection.objects.link(frozen)
        bounds.extend(tuple(v.co) for v in mesh.vertices)
    if not bounds:
        raise ValueError("No visible mesh geometry")
    bpy.context.window.scene = scene
    return scene, [[min(axis), max(axis)] for axis in zip(*bounds)]


def render(folder, size, baseline):
    scene, bounds = snapshot()
    rig = folder.parent / "rig.json"
    if baseline:
        rig.write_text(json.dumps(dict(bounds=bounds, size=size), indent=2))
    spec = json.loads(rig.read_text())
    if size != spec["size"]:
        raise ValueError("Use the same resolution for both passes")
    center = Vector([(a+b)/2 for a, b in spec["bounds"]])
    span = Vector([b-a for a, b in spec["bounds"]]).length
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 8
    scene.cycles.seed = 0
    scene.cycles.use_denoising = True
    scene.render.resolution_x = size
    scene.render.resolution_y = int(size*.625)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.color = (.16, .16, .16)
    for pos, watts in [((-1,-1,2), 160), ((1,1,1), 95), ((1,-2,.4), 45)]:
        light = bpy.data.lights.new("Softbox", "AREA")
        light.energy = watts*span**2
        light.size = span*1.4
        obj = bpy.data.objects.new("Softbox", light)
        scene.collection.objects.link(obj)
        obj.location = center + Vector(pos)*span
        obj.rotation_euler = (-Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    cam = bpy.data.cameras.new("Fixed")
    cam.type = "ORTHO"
    cam.clip_start, cam.clip_end = .001*span, 10*span
    scene.camera = bpy.data.objects.new("Fixed", cam)
    scene.collection.objects.link(scene.camera)
    for view, pos in dict(front=(0,-1,0), side=(1,0,0), rear=(0,1,0),
                          front34=(1,-1,.36), rear34=(1,1,.36)).items():
        axis = Vector(pos).normalized()
        rotation = (-axis).to_track_quat("-Z", "Y")
        scene.camera.location = center + axis*span*2
        scene.camera.rotation_euler = rotation.to_euler()
        def extent(i):
            return sum(abs(v)*(b-a) for v, (a,b) in
                       zip(rotation.to_matrix().col[i], spec["bounds"]))
        cam.ortho_scale = 1.14*max(extent(0), extent(1)*1.6)
        scene.render.filepath = str(folder / (view + ".png"))
        bpy.ops.render.render(write_still=True, scene=scene.name)


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("This resets the session. Use background Blender only.")
    src, dest, phase, pixels = sys.argv[sys.argv.index("--")+1:]
    path = Path(src).resolve()
    folder = Path(dest).resolve()
    if phase not in ("before", "after"):
        raise ValueError("Expected before or after")
    if path.suffix.lower() == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    elif path.suffix.lower() == ".glb":
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(path))
    else:
        raise ValueError("Expected a GLB or Blender file")
    target = folder / phase
    target.mkdir(parents=True, exist_ok=False)
    render(target, int(pixels), phase == "before")
