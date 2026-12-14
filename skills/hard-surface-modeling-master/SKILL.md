---
name: hard-surface-modeling-master
description: Build machined parts from exact booleans and controlled bevels with validated clearance between components; first tool is a parametric cross-drilled brake disc and hat.
metadata:
  version: "2.0.0-phase2a"
---

# Hard-Surface Modeling Master (Phase 2A)

For fitted exterior panels, use the [vehicle revision workflow](../photoreal-kitbash-director/references/vehicle-revision.md) to move mating surfaces with a shared falloff. Check tangent flow across sections, panel offsets and hinge sweeps before cutting new features. Keep the machined assembly operation below scoped to its supported parts.

Machined and cast parts built from exact booleans and controlled bevels, validated as closed solids with clearance between parts.

## Execution contract

`python skills/hard-surface-modeling-master/scripts/build_brake_assembly.py --out <dir> [--params params.json]`

Parameters follow `foundry/schemas/brake_params.schema.json` (defaults: 340 mm disc, 54 cross-drilled holes in 3 staggered rows, 5-lug hat on a 114.3 mm circle). Exit 0 = passed, 1 = built but failed validation, 2 = parameters rejected, 3 = Blender missing.

## Library (`foundry/geometry/blender_ops.py`)

`cylinder`, `join_meshes`, `boolean_difference` (exact solver, cutter materials transferred so cut faces stay identifiable), `cleanup`, `bevel_feature_edges` (angle- and region-limited), `set_origin`, `set_parent_keep_transform`, `triangulate_for_export`, `self_intersections`.

## Dependencies

Blender 4.2+ (verified on 5.3); Python 3.10+ for the wrapper. No network access.

## Limits (Phase 2A)

One demonstration part family. Calipers, vented discs and multi-part mechanical assemblies are Phase 2C.
