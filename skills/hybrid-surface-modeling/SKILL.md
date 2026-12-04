---
name: hybrid-surface-modeling
description: Build hard-surface parts (vehicle panels, armor plates, housings) by composing contract-checked Foundry modeling ops in a JSON recipe - choose the construction method per feature, run, repair from machine-readable errors, validate, render matched clay/zebra/wire views, inspect them objectively and export GLB.
---

# Hybrid surface modeling

Executable skill (Phase 2B.2.2, extended in 2B.2.3, 2B.2.4 and 2B.3). Entry point: `skills/hybrid-surface-modeling/scripts/run_recipe.py`.
Contract: `contract.json`. Op reference: `docs/modeling_ops.md` (generated from the live registry).

## 1. Interpret the reference

Write down, in metres, the part's base dimensions and its **features**: crisp lines, recesses,
openings, rolled edges, split lines, thickness, local sculpt. Name every designed tangent break
(it becomes a crease or a patch boundary, and the validators exclude declared lines from the
sharp-edge count). Do not invent detail the reference does not show.

## 2. Choose the method per feature

```
python skills/hybrid-surface-modeling/scripts/run_recipe.py --choose rounded_recess split_line shell_thickness
```

Returns a lane per feature with the benchmark evidence and what to watch. Summary of the
Phase 2B.2.2 measurements (`benchmarks/v2/phase2b22/component_benchmark.json`):

| need | lane | ops |
|---|---|---|
| designed body surfaces: exact sections, crisp lengthwise creases, rounded / mitred / variable-depth recesses, several openings per surface, rolled returns | C precision patches (default for designed automotive surfaces) | `nurbs.from_sections`, `nurbs.composite` (G0 folds or across-section joins with `nurbs.align_g1` + `nurbs.swap_uv`), `nurbs.project_uv` (3D outline -> uv), `nurbs.trimmed_openings` / `nurbs.trimmed_recess` (conforming trims), `nurbs.move_to_target`, `nurbs.trimmed_return`, `mesh.join` |
| topology-driven and closed solids: openings through shells, split lines, thickness, crowned closed shapes, interactive edits | B subdivision cage (default for subdivision solids) | `cage.from_sections/from_rows`, `cage.cap`, `cage.corner`, `cage.crease` / `cage.crease_to_angle`, `cage.support_loops`, `cage.project_uv`, `cage.open` (`wall_mode="local"` on wrapped shells), `cage.split_panels`, `cage.solidify`, `cage.move_to_target`, `subd.evaluate` |
| parts the procedural library already has, at default size | A procedural | `procedural.surfacing_panel` |
| free-form local sculpt | D (gated) | `sculpt.brush`, `candidate.gate`, `candidate.reconstruct` |
| combine parts | E | `assembly.build` with explicit interface contracts |

Never use displacement sculpting or global density increases to hide a construction problem.

Construction lessons from the Phase 2B.2.3 independent benchmark (`docs/phase2b23_report.md`):

- Author openings as **3D outlines** sampled densely (<= 5 mm on straight runs, <= 1 mm on
  fillets) and project them (`nurbs.project_uv` / `cage.project_uv`); a sparse polygon becomes a
  chord that cuts into a curved panel.
- Section stacks must follow the panel's flow; where the border turns a corner, split the stack
  there and join with `align_g1(free_ends=["end"])` (Lane C) or declare `cage.corner` (Lane B).
- Put enough construction sections where curvature changes quickly (a wrap): the loft only knows
  the sections.
- Lane B openings need >= ~4 cage faces across; the compiler adds feature-aligned rows/columns.
- Edits: use `nurbs.move_to_target` / `cage.move_to_target` (exact) instead of plain moves (a cage
  control-point move undershoots by ~40 %).
- Creases: `cage.crease_to_angle` solves the sharpness for a target dihedral; between the
  semi-sharp maximum and a fully sharp fold there is a gap (add support loops); use
  `quantize="integer"` when the cage goes to Blender (fractional sharpness differs by <= 0.8 mm).
- Validate measurements before trusting a failure: measure distance to a curve, not to its
  samples (sparse landmark polylines create false "off-feature" edges), and compare two edges only
  over the interval both cover (interpolation clamps beyond it). Check the design itself meets a
  contract before blaming a lane; a contract that conflicts with the design's own feature sizes
  is a spec question for the owner.

Construction lessons from Phase 2B.2.4 / 2B.3 (`docs/phase2b24_report.md`, `docs/phase2b3_report.md`):

- **Closed Lane C networks**: fit patches to shared boundary curves, `network.build` (snaps shared
  rows: exact G0), `network.enforce_g1` (aligns cross-boundary tangents), `network.tessellate`
  (welded, with per-group openings), and a crowned cap from `network.crown_surface` + `network.fill_loop`
  (the cap's boundary vertices *are* the loop). G1 here is a measured tangent alignment, not G2.
- **A four-sided patch needs four real corners.** If a panel outline has only two real corners
  (a hood: the fascia edge flows smoothly into the side shut lines) or a cut-out in one edge (a
  wheel arch in a side panel's bottom edge), the patch collapses at a "corner" of about 180 deg or folds
  where the edge turns. Use a design surface spanning the panel plus the exact trim loop
  (`network.fill_loop`), and make the arch a trim of the continuous side skin.
- **Author feature outlines in true metres.** Draw a rounded rectangle in the plane facing the
  feature and project it onto the surface. Drawn in a sheared parameter space (u/v lines at about
  38 deg near a fascia top), its corners become 3-6 mm radii and the drafted recess wall folds.
- **No sliver panel tips.** A shut line meeting another at about 20 deg leaves a tip that cannot be
  flanged. Revise the shut line in the spec to at least about 60 deg; do not accept the tip.
- **Shut lines**: `mesh.panel_edge` insets the edge by exactly gap/2 + radius (mitred corners,
  interior band relaxed monotonically, no clamping) and adds the roll and flange. Report the
  *measured* inset (distance to the original boundary), not the requested one.
- **Shells**: `mesh.shell` limits thickness by the quadric curvature radius and measured edge
  compression; `mode="strict"` refuses instead of thinning. Report thinning; never call a thinned
  shell valid against a thickness spec.

## 3. Invoke ops (write the recipe)

A recipe is data: `steps: [{id, op, args}]`, `$id` references, `${param}` substitution,
`"=expr"` arithmetic over parameters. Examples: `references/phase2b22/armor_panel_recipe.json`
(non-automotive), `benchmarks/v2/phase2b22/recipes/*.json` (benchmark components).

```
python skills/hybrid-surface-modeling/scripts/run_recipe.py --recipe R.json --out workspace/part --render --export
```

## 4. Repair

A failing step stops the recipe with `failed_step`, an error `code` and the op contract's
`repair` hint (exit 2). Fix the named argument and re-run; do not delete geometry or whitelist a
validator to get past a failure. Typical fixes: `E_EMPTY` (outline covers no cell: add rows /
sections or `trim_max_edge`), `E_TOPOLOGY` (outline touches the border), `E_ORDER` (station
fractions must increase). A validation failure (exit 1) names the defect (needles,
self-intersections, interface penetration); inspect the reported coordinates.

## 5. Inspect renders

`--render` writes clay / zebra / wire from two cameras framed on the part, neutral studio, ground
hidden. `run_report.json` → `render_inspection` checks framing, darkness and clipping (measured
image statistics, **not** a realism score). Look at the zebra yourself: wavy or broken stripes away
from declared lines are surface defects. Report what you see; do not score realism.

## 6. Export

`--export` writes `<recipe>.glb`, re-imports it in Blender and reports triangle counts,
non-manifold / zero-area faces and BVH self-overlaps per object.

## Limits (measured, Phase 2B.2.2 - 2B.3)

- Lane B semi-sharp creases soften features (hood creases about 1 mm RMS under intent); use
  `cage.crease_to_angle` to hit a stated dihedral.
- Lane B rims follow the cage polygon (several mm from the authored outline at fillets); one recess
  depth per opening (variable depth uses the mean) and no floor fillet.
- Lane B shells: a recess whose rim radius is below the shell thickness folds the solidified inner
  side (the helmet candidate fails validation for this reason).
- Lane C closed crowned shells: built and validated on the 2B.2.4 cabin fixture (network ring +
  crown cap, belt seat 0.444 mm, G1 joins <= 0.0135 deg). The roof-to-ring seam is a designed G0
  seam (about 45 deg), not G1. Not yet shown on a fully closed organic shell (helmet).
- Helmet shell (Lane B limit + `mesh.shell`): still invalid. The 4 mm wall thins at the visor and
  vent lips (26 % of vertices) and 410 self-intersection hits remain (833 in 2B.2.3).
- A single patch cannot carry a kinked edge. Side skins whose top edge kinks at the pillar bases
  (about 61 deg in plan) deviate up to about 3.9 mm from the authored loop at the kink (p95 0.06 mm).
- The 2B.2.2 trim band (stepped zebra) is replaced by conforming trims (`trim="conform"`, default).
- Conforming trims on very tight slot ends can still leave floor-zipper needles (the inset floor
  ring bunches); check `quality.needles` and the zebra close-up of every recess.
- Small openings need enough cage cells (armor vents are faceted at 3x4 cells).
- No Class-A or G2 claim: mesh continuity numbers and G1-by-construction trims are not visual quality.
