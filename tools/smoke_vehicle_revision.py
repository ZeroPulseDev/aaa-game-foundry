"""blender -b --factory-startup --python-exit-code 1 -P tools/smoke_vehicle_revision.py"""
import runpy
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector

scripts = Path(__file__).resolve().parents[1] / "skills/photoreal-kitbash-director/scripts"
api = runpy.run_path(str(scripts / "revision.py"))
clay = runpy.run_path(str(scripts / "clay.py"))
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
panel = bpy.context.object
panel.scale.x = 2
panel.rotation_euler.z = .4
bpy.ops.mesh.primitive_cube_add(location=(6, 0, 0))
fixed = bpy.context.object
before = api["contract"]([panel, fixed])
center = panel.matrix_world @ panel.data.vertices[0].co
args = ("dent", center, (.4, .4, .4), (.04, 0, 0))
try:
    api["contour"]([panel, fixed], *args)
except ValueError as exc:
    assert "missed" in str(exc)
else:
    raise AssertionError("Uncovered panel accepted")
assert panel.data.shape_keys is None
api["contour"]([panel], *args)
key = panel.data.shape_keys.key_blocks["dent"]
assert (panel.matrix_world @ key.data[0].co - center - Vector(args[-1])).length < 1e-5
assert key.data[1].co == panel.data.vertices[1].co
assert not api["drift"](before, api["contract"]([panel, fixed]))
rows = api["sweep"]([panel], [fixed], [
    ("rest", Matrix.Identity(4)), ("hit", Matrix.Translation((4, 0, .2)))])
assert not rows[0]["contacts"] and rows[1]["contacts"][0]["fixed"] == fixed.name
fixed.location.x += .2
assert api["drift"](before, api["contract"]([panel, fixed]))
with TemporaryDirectory() as tmp:
    for phase in ("before", "after"):
        folder = Path(tmp) / phase
        folder.mkdir()
        clay["render"](folder, 96, phase == "before")
        assert len(list(folder.glob("*.png"))) == 5
    for p in (Path(tmp) / "before").glob("*.png"):
        q = Path(tmp) / "after" / p.name
        def pixels(path):
            return list(bpy.data.images.load(str(path)).pixels)
        assert pixels(p) == pixels(q), p.name
print("Vehicle revision smoke passed")
