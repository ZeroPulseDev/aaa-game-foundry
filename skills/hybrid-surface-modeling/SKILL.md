---
name: hybrid-surface-modeling
description: Build hard-surface parts (vehicle panels, armor plates, housings) by composing contract-checked Foundry modeling ops in a JSON recipe - choose the construction method per feature, run, repair from machine-readable errors, validate, render matched clay/zebra/wire views, inspect them objectively and export GLB.
---

# Hybrid surface modeling

Executable skill (Phase 2B.2.2). Entry point: `skills/hybrid-surface-modeling/scripts/run_recipe.py`.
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
| exact sections, crisp lengthwise creases, rounded recesses, rolled returns | C precision patches | `nurbs.from_sections`, `nurbs.tessellate`, `nurbs.trimmed_recess` (`trim="band"`), `nurbs.trimmed_return`, `mesh.join` |
| openings through shells, split lines, thickness, interactive edits | B subdivision cage | `cage.from_sections/from_rows`, `cage.crease`, `cage.open`, `cage.split_panels`, `cage.solidify`, `cage.move`, `subd.evaluate` |
| parts the procedural library already has, at default size | A procedural | `procedural.surfacing_panel` |
| free-form local sculpt | D (gated) | `sculpt.brush`, `candidate.gate`, `candidate.reconstruct` |
| combine parts | E | `assembly.build` with explicit interface contracts |

Never use displacement sculpting or global density increases to hide a construction problem.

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

## Limits (measured, Phase 2B.2.2)

- Lane B semi-sharp creases soften features (hood creases about 1 mm RMS under intent).
- Lane C trim bands can show stepped reflections in zebra right at the rim.
- Small openings need enough cage cells (armor vents are faceted at 3x4 cells).
- No Class-A claim: mathematical continuity (G1 by construction at trims) is not visual quality.
