# Revise an existing articulated model

## 1. Establish three independent inputs

- Work on an isolated copy. Find the editable master first, then the highest detail authorized interchange file. Preserve the rig, units, topology and part names. Identify any fallback to a reduced source explicitly.
- Keep the shipped runtime asset as the integration contract. Record parent paths, world matrices, hinge and spin axes, left/right hub distances, axle spacing, scale, rest bones, skin weights, sockets, animation channels and engine metadata. Measure between pivot origins. An asymmetric wheel mesh can have an off-center bounding box.
- Use the reference board for shape and the old review for regression checks. Establish front, up and ground. Match perspective before measuring. For a side view, register the two hubs and express landmark offsets as fractions of wheelbase. When the board disagrees across angles, retain the measured chassis and note the ambiguity.

## 2. Lock the clay review before editing

From the skill directory, run each command in its own background process. Use matching units, orientation (front −Y, up Z), pose and visible parts. Isolate the model, apply instances on a review copy and exclude floors, proxies and guides. The script freezes visible evaluated mesh objects, including opaque glazing, under one neutral material. It does not expand collection instances or render curves.

```sh
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P scripts/clay.py -- source.glb review before 1280
# After the correction, reuse review/rig.json
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P scripts/clay.py -- revised.blend review after 1280
```

Use a fresh directory per pair. Keep the same Blender build and resolution. Inspect the front, side, rear and both three-quarter views. Record each discrepancy with view, landmark, observed direction, confidence and intended correction. Check crop and ground alignment before comparing. Treat unexpected framing shifts as a possible transform regression.

| Symptom | Inspect and correct | Verify |
| --- | --- | --- |
| Abrupt roof runout | Sample longitudinal sections through crown, rail and quarter. Spread the slope change into the sail panel while pinning glass boundaries or carrying seals with it. | Raking reflection crosses the transition without a kink. |
| Flat or inflated arch | Measure lip radius and radial gap from the fixed hub at several angles. Adjust shoulder crown separately from the cutout. | Check section thickness, liner coverage and loaded wheel travel. |
| Slab bumper corners | Inspect horizontal slices at belt, intake and lower return. Ease corner curvature into the side while retaining the centerline and overhang. | Front width and three-quarter return agree. |
| Floating lamp or uneven shut line | Carry tray, lens perimeter, bezel and adjacent panel together first. Measure signed recess along local normals and tune offsets separately. | Check grazing views, exposed edges, panel motion and light leaks. |

## 3. Make a reversible correction

Use Blender Python on a copy. Load scripts by absolute path. Example names and dimensions below illustrate a meter-scale scene. Derive the brush from measured landmarks in the actual asset.

```python
import bpy, json, runpy
from pathlib import Path
from mathutils import Matrix as M
api = runpy.run_path(str(Path(skill_dir) / "scripts/revision.py"))
objects = bpy.data.objects
controls = [objects[n] for n in control_names]
baseline = api["contract"](controls)
Path("controls.json").write_text(json.dumps(baseline, indent=2))
api["contour"]([objects["Quarter"], objects["Lamp seat"]], "Ease return",
               center=(.78, 1.8, .84), radii=(.16, .32, .18),
               offset=(-.004, .002, .001), mask="Editable")
```

The brush applies the same world-space quintic falloff to each panel, converts offsets through its own inverse linear transform and writes a relative shape key. An optional vertex group weights the result. Match weights along common edges and pin hard points with zero weights. Use single-user unkeyed meshes in Object mode without active deformation. For existing facial keys, rig deformation or shared data, use the native cage or a bound lattice on the review copy. Preserve the originals. Check seams and self-intersection even if the local triangle check succeeds. Toggle the key between zero and one. Inspect sections, normals and an identical clay pair before accepting. Bake the approved evaluated shape only on an export duplicate if the target drops morphs.

## 4. Surface and budget the runtime copy

Match clearcoat highlight width on the corrected body. Give glass a thickness and credible interior visibility. Separate lamp housing, reflector, optic and switched emission. Keep tire sidewalls rougher than painted rims. Model silhouette gaps and recessed edges. Put subtle wear in UV-anchored roughness at handles, seals and lower trim. Avoid paint changes that obscure the contour comparison.

Choose 4K only where the nearest approved view resolves it. Check UV stretch and mip bleed. Pack master resources. Derive smaller runtime maps and verify channel order, linear data maps and normal orientation after export. Reduce hidden or flat geometry first. Keep lip edges, optical outlines, hinge interfaces and skin influences. Compare actual triangles, draw calls, texture memory and file bytes to the shipped asset.

## 5. Reimport and exercise motion

Run `python scripts/check_controls.py shipped.glb candidate.glb` for a lightweight first check. It compares the parent chain, local matrices and extras of each baseline non-mesh node by unique name. Append quoted control names to select specific nodes, including mesh pivots. A nonzero exit requires inspection. Distinguish intentional revision metadata from lost runtime bindings. This assumes structurally valid GLBs and does not inspect binary skin or animation data.

Start clean and load only the new runtime export. Repeat the same import settings and rest pose. Reload the helper, then compare all expected controls before moving anything.

```python
baseline = json.loads(Path("controls.json").read_text())
scene = bpy.context.scene
current = api["contract"]([o for o in scene.objects if o.name in baseline])
errors = api["drift"](baseline, current, tolerance=1e-5)
if errors:
    raise RuntimeError(errors)
# Use measured world-space hinge axis, pivot and angles in radians.
poses = [(angle, M.Translation(pivot) @ M.Rotation(angle, 4, axis)
          @ M.Translation(-pivot)) for angle in angles]
rows = api["sweep"](moving_meshes, stationary_meshes, poses)
Path("sweep.json").write_text(json.dumps(rows, indent=2))
```

Compare runtime controls against the old runtime import, separately from master controls. The helper checks named objects, parenting and rest matrices. Verify raw extras, inverse binds, vertex influences, animations, sockets and new or duplicate names separately.

Use actual chassis transforms for each corner. Compose hub spin, steering around the kingpin and suspension motion in rig order. Convert each evaluated pose to a world delta with `posed_world @ rest_world.inverted()`. Sample both locks, inner and outer steering angles, intermediate travel, full compression and several spin phases. Include the liner, sill and bumper. Test calipers separately from spinning geometry. For doors, sweep the hinge arc against jamb and mirror obstructions. Refine sampling near contacts and record offending object pairs.

The BVH reports sampled surface intersections only. It cannot certify continuous clearance, containment or a minimum gap. Measure closest distances or use swept volumes for tolerances. Separate intended seals and contacts from penetrations. Distinguish raw solver travel from visual limits. Fix the implicated mesh or binding, preserve physics tuning and repeat the failing samples.

## 6. Verify in the requested engine

Fit the visual copy to one existing chassis and route. Check collision proxies, lights in matched on/off frames, wheel motion and occupant entry and exit. Inspect deformed occupant geometry throughout the transition, including knees, head, hands and sill. Separate deliberate hand contacts from clipping. Exercise garage → enter → drive → brake → park → exit. Verify actual speed, brake lights, parking state and regained control. Save a short live capture when requested. Report each item as passed, failed or blocked with evidence, residual mismatches and the exact missing dependency. Keep offline renders separate from gameplay evidence.
