# Phase 2B.2.2: Hybrid Geometry Engine (checkpoint)

Status: **checkpoint for owner review**. No new vehicle was built, as instructed (no Kestrel GT V3).
Every number in this report comes from files under `benchmarks/v2/phase2b22/`, and the tables are
printed by `python foundry/modeling/phase2b22_tables.py`. Items marked *manually observed* are
my own reading of the renders. They are not measurements, and there is no realism score anywhere
in this phase.

"Continuity" here always means **mathematical** continuity of the evaluated mesh: dihedral angles
between triangles, and normal jumps across patch seams. Visual smoothness is judged separately in
the zebra renders. Neither one is a Class-A claim.

## Build and reproduce

```
PYTHONPATH=. python -m foundry phase2b22                      # benchmark + generalization, renders and exports (Blender 5.3 optional)
PYTHONPATH=. python -m foundry phase2b22 --only benchmark --no-renders
PYTHONPATH=. python -m foundry modeling-contracts             # re-export foundry/modeling/contracts.json and docs/modeling_ops.md
python skills/hybrid-surface-modeling/scripts/run_recipe.py --recipe references/phase2b22/armor_panel_recipe.json --out out/armor --render --export
python foundry/modeling/phase2b22_tables.py                  # the tables below
```

## 1. Architecture audit (summary)

The full audit is in [phase2b22_architecture_audit.md](phase2b22_architecture_audit.md). Main
findings, each labelled there as code fact, measured or judgement:

- **F1.** One lofted section field caps the silhouette: everything is a function of (x, angle).
- **F2.** The patch layout is hand-coded for one vehicle (named landmarks and patch lists).
- **F3.** Sculpting is displacement applied to a finished surface. There is no control
  representation to edit (F4).
- **F5.** Seams are sampled, not shared.
- **F6.** Density is uniform-adaptive, not aligned to features.
- **F7.** Flanges and returns come from offsets, which caused the folds and intersections tracked
  since 2B.2.1.
- **F8.** Assembly had no interface contracts.
- **F9.** The validators measure defects, not quality.
- **F12.** Nothing in the pipeline generalizes beyond the car.

The audit's decision was a five-lane hybrid, with ops behind machine-readable contracts and
composed by JSON recipes, plus a controlled benchmark before any new vehicle.

## 2. The engine (`foundry/modeling/`)

| Lane | Representation | Modules |
| --- | --- | --- |
| A, procedural | The existing vehicle library (`foundry/automotive/surfacing`), wrapped as ops | `lane_a.py` |
| B, feature-driven subdivision | Quad control cage with named landmark vertices, semi-sharp creases (c = sqrt(s/10)), corner vertices and support loops. It is evaluated by a numpy Catmull-Clark that is cross-checked against Blender/OpenSubdiv | `subd.py`, `cage.py` |
| C, precision patches | Tensor-product B-spline patches: section interpolation, Coons and Gordon, G1 edge alignment, knot insertion, curvature-adaptive tessellation, trimmed recesses and returns | `nurbs.py`, `curves.py` |
| D, sculpt / candidates (optional) | Brushes on evaluated meshes. External candidate meshes pass a validation gate and are reconstructed onto a cage | `sculpt.py`, `candidates.py` |
| E, assembly | Component graph with transforms, material slots, provenance and **interface contracts** (region and maximum depth). Any contact without a contract is a violation | `assembly.py` |
| V, validation | Mesh quality, topology, self-intersections, dihedral continuity off declared creases, section inflections, reference deviation | `validate.py` |

**41 ops** are registered (`registry.py`): cage 19, nurbs 10, candidate 2, curve 2, procedural 2,
validate 2, assembly 1, mesh 1, sculpt 1, subd 1.

Each op carries a contract with:

- typed parameters, with ranges and defaults;
- return type;
- validation;
- failure modes, each with a code and a repair hint;
- a runnable example.

The contracts are exported to [`foundry/modeling/contracts.json`](../foundry/modeling/contracts.json)
and [`docs/modeling_ops.md`](modeling_ops.md). The recipe runner (`recipe.py`) validates every
step against the contracts before running it. It returns structured errors:

- `E_UNKNOWN_OP`;
- `E_PARAM`;
- `E_REF`;
- `E_EXPR`;
- the op's own failure modes, such as `E_GEOMETRY`;
- `E_INTERNAL` for unexpected exceptions.

The skill adds `E_SCHEMA` for recipes that fail the JSON schema. The schemas are
`foundry/schemas/modeling_recipe.schema.json` and `modeling_run_report.schema.json`.

The Blender adapter (`blender_adapter.py`, `blender_job.py`) does three jobs:

- renders matched views: clay, zebra, wireframe and cage, with two fixed cameras per component
  and neutral grey lighting;
- exports GLB and re-imports it to check triangle count, non-manifold or zero-area faces, and
  BVH self-overlap;
- cross-checks the numpy subdivision against Blender's Subdivision Surface modifier, with creases
  and corner vertices passed as attributes.

Nothing in the engine requires a paid API.

## 3. Controlled component benchmark

The spec is [`references/phase2b22/component_benchmark_spec.json`](../references/phase2b22/component_benchmark_spec.json).
Four components share one design intent:

- **fender** with arch;
- sculpted **hood** section with creases;
- concave **door** with a shoulder line and handle pocket;
- recessed aero **intake**.

The intent for the fender, door and hood equals the 2B.2.1 library base forms to 1e-12 (tested).

Each component is built three ways:

- **A**, the current procedural library;
- **B**, a feature-driven subdivision cage fitted to the intent;
- **C**, B-spline patches with trims.

All of them are measured by the same code (`foundry/modeling/phase2b22.py`). Renders use the same
two cameras per component, the same neutral grey studio light, and no fog, blur or dark grading.

### 3.1 Geometry, continuity, reference agreement, cost (measured)

| component | lane | triangles | valid | needles | self-x | sharp off declared (>8 deg) | excess section inflections | H-noise p95 (1/m) | ref RMS / max (mm) | build s | control |
|---|---|---|---|---|---|---|---|---|---|---|---|
| fender | A | 26,552 | yes | 0 | 0 | 0 | 0 | 0.2426 | 0.009 / 0.068 | 12.695 | 33 layout nodes, 20 patches, 3 sculpt features |
| fender | B | 23,040 | yes | 0 | 0 | 0 | 0 | 0.4439 | 0.178 / 0.864 | 10.819 | cage 210 v / 180 f / 20 creased |
| fender | C | 21,446 | yes | 0 | 0 | 0 | 0 | 0.2169 | 0.167 / 0.833 | 1.66 | 702 control pts / 1 patch(es) |
| hood | A | 17,760 | yes | 0 | 0 | 160 | 0 | 3.8228 | 0.032 / 0.379 | 0.39 | 48 layout nodes, 33 patches, 3 sculpt features |
| hood | B | 18,432 | yes | 0 | 0 | 0 | 0 | 0.362 | 1.017 / 1.796 | 11.823 | cage 170 v / 144 f / 18 creased |
| hood | C | 18,200 | yes | 0 | 0 | 0 | 0 | 0.1667 | 0.064 / 0.41 | 0.357 | 630 control pts / 3 patch(es) |
| door | A | 12,372 | yes | 0 | 0 | 0 | 0 | 6.4881 | 0.026 / 0.212 | 3.153 | 20 layout nodes, 12 patches, 2 sculpt features |
| door | B | 21,248 | yes | 0 | 0 | 0 | 0 | 2.3023 | 0.272 / 0.78 | 9.506 | cage 190 v / 166 f / 34 creased |
| door | C | 22,024 | yes | 0 | 0 | 0 | 0 | 0.135 | 0.032 / 0.191 | 2.236 | 480 control pts / 2 patch(es) |
| intake | A | 10,716 | NO | 0 | 21 | 0 | 0 | 0.0001 | 2.112 / 14.692 | 0.211 | 16 layout nodes, 9 patches, 0 sculpt features |
| intake | B | 32,256 | yes | 0 | 0 | 0 | 0 | 0.0776 | 1.089 / 3.52 | 19.225 | cage 279 v / 252 f / 56 creased |
| intake | C | 14,098 | yes | 0 | 0 | 0 | 0 | 0.0004 | 0.896 / 2.923 | 3.037 | 240 control pts / 1 patch(es) |

How to read the table:

- *Sharp off declared* counts edges above 8 deg that are more than 6 mm from a declared crease,
  boundary or corner.
- *Excess section inflections* compares curvature sign changes on fixed sections with the intent's
  own (k_min 0.25 1/m, step 10 mm).
- *H-noise p95* is the 95th percentile of the local mean-curvature variation. It is comparable
  only within one component.
- *Ref RMS* is the distance from the declared reference curves to the panel surface.
- Build times are wall-clock times on the machine below; the CPU times are in the JSON.

### 3.2 Editing flexibility, reusability across dimensions, export integrity (measured)

| component | lane | edit | how | requested mm | achieved mm | changed area | valid after | rebuild s | variant: how | variant valid | variant ref RMS mm | GLB tris match / bad / overlaps |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| fender | A | haunch +8 mm | parameter change + rebuild | 8.0 | 7.99 | 0.2467 | True | 6.807 | affine scale (no rebuild) (arch r 0.4254 vs 0.4) | True | 1.978 | True / 0 / 0 |
| fender | B | haunch +8 mm | cage.move | 8.0 | 6.88 | 0.2463 | True | 14.005 | recipe rebuilt (arch r 0.3997 vs 0.4) | True | 0.294 | True / 0 / 0 |
| fender | C | haunch +8 mm | nurbs.move_controls | 8.0 | 7.65 | 0.2383 | True | 1.273 | recipe rebuilt (arch r 0.399 vs 0.4) | True | 0.601 | True / 0 / 0 |
| hood | A | bulge +6 mm | parameter change + rebuild | 6.0 | 5.98 | 0.1081 | True | 0.305 | affine scale (no rebuild) | True | 0.413 | True / 0 / 0 |
| hood | B | bulge +6 mm | cage.move | 6.0 | 4.91 | 0.1404 | True | 11.015 | recipe rebuilt | True | 0.928 | True / 0 / 0 |
| hood | C | bulge +6 mm | nurbs.move_controls | 6.0 | 5.54 | 0.1186 | True | 0.341 | recipe rebuilt | True | 0.046 | True / 0 / 0 |
| door | A | shoulder line rear end +15 mm | parameter change + rebuild | 14.25 | 15.0 | 0.1587 | True | 3.218 | affine scale (no rebuild) | True | 0.158 | True / 0 / 0 |
| door | B | shoulder line rear end +15 mm | cage.set_positions (shoulder band, linear ramp) | 14.25 | 14.16 | 0.1621 | True | 10.495 | recipe rebuilt | True | 0.298 | True / 0 / 0 |
| door | C | shoulder line rear end +15 mm | nurbs.move_controls | 14.25 | 13.15 | 0.071 | True | 2.179 | recipe rebuilt | True | 0.029 | True / 0 / 0 |
| intake | A | intake depth +15 mm | parameter change + rebuild | 15.0 | 13.83 | 0.1319 | True | 0.299 | affine scale (no rebuild) | True | 2.063 | True / 0 / 33 |
| intake | B | intake depth +15 mm | parameter change + rebuild | 15.0 | 13.71 | 0.1295 | True | 15.971 | recipe rebuilt | True | 1.074 | True / 0 / 0 |
| intake | C | intake depth +15 mm | parameter change + rebuild | 15.0 | 13.54 | 0.1331 | True | 2.936 | recipe rebuilt | True | 0.899 | True / 0 / 0 |

How to read the table:

- *Edit* is one designer change per component.
  - Lane A changes a library parameter and rebuilds.
  - Lane B moves cage vertices.
  - Lane C moves control points or changes a recipe parameter.
- *Achieved* is measured on the result:
  - fender and hood: normal displacement at the probe point;
  - door: the shoulder crease's height at the probe station, found by slicing;
  - intake: the measured recess depth.
- *Changed area* is the fraction of the candidate's area that moved by more than 0.5 mm.
- *Variant* changes the spec dimensions (fender arch radius 0.40 m, plus panel size) and rebuilds.
  Lane A has no parametric path without code changes, so its variant is an honest affine scale.
- *GLB* columns come from Blender re-import of each exported candidate:
  - whether the triangle count matches;
  - non-manifold or zero-area faces;
  - BVH self-overlap pairs.

**Subdivision cross-check** (numpy vs Blender/OpenSubdiv, all four Lane B cages with creases and
corners): max vertex distance 3e-7 m. Blender job 40.3 s.

### 3.3 Matched renders

Each montage has one row per lane: clay, zebra, wireframe, and control net (cage for B, control
points for C; A has none). Images are in `benchmarks/v2/phase2b22/comparisons/`: `fender_v0.png`,
`fender_v1.png`, `hood_v0.png`, `hood_v1.png`, `door_v0.png`, `door_v1.png`, `intake_v0.png` and
`intake_v1.png`. Individual renders are in `renders/`, exports in `exports/`, recipes in `recipes/`.

### 3.4 Observations (manually reviewed, not measured)

- **Intake.** A has straight edges with sharp corners and visibly folded corner walls (the 21
  self-intersections). B and C both have rounded outlines and drafted walls.
  - B's outline wobbles. This matches its 1.09 mm RMS and its cage being fitted, not exact.
  - C's outline is the cleanest in clay, but its zebra has **stepped, broken stripes in the trim
    band around the rim**. Its wireframe also shows a vertical line where the local trim density
    starts.
  - In zebra, neither B nor C is clean at the rim.
- **Door.** C is the crispest: the pocket is sharp and the zebra above the shoulder is even. The
  wireframe shows the denser band around the pocket.
  - B's wireframe is visibly pulled around the handle, and its zebra is disturbed there.
  - A reads well in clay, but has the highest curvature noise (p95 6.49).
- **Hood.** B's creases read soft: max dihedral 3.6 deg against about 20 deg for A and C, and
  1.0 mm reference RMS. A has a second bend row beside the declared crease (160 edges).
- **Fender.** All three lanes are close in clay. B carries a 25.6 deg max dihedral inside the arch
  lip, which is a declared crease.

### 3.5 What the benchmark says

> **Correction (Phase 2B.2.3, owner review).** An earlier version of this section said Lane C had
> the best reference agreement on the door, hood and fender. The table above shows otherwise.
> **Lane A has the lowest reference RMS** on those three components: 0.009, 0.032 and 0.026 mm,
> against 0.167, 0.064 and 0.032 mm for Lane C. That is expected, because the design intent was
> derived from Lane A's own library, so reference RMS here mostly measures closeness to Lane A.
> No measurement was changed by this correction.
>
> Lane C is provisionally preferred for four other reasons:
> - lower curvature noise on the three body components;
> - a valid intake (Lane A's is invalid);
> - parametric rebuilds of dimension variants;
> - build times well below Lane B's.
>
> None of reference RMS, curvature metrics or technical validity measures artistic realism.

- **Lane C** has the closest reference agreement of the two lanes that do not share the intent's
  source: 0.03 to 0.17 mm RMS on the door, hood and fender, against 0.18 to 1.02 mm for Lane B.
  It does not beat Lane A on this metric.
  - It has the lowest curvature noise of the three lanes on the fender, hood and door.
  - Its builds take 0.4 to 3 s, three to ten times faster than Lane B.
  - Its dimension variants rebuild from the spec at 0.03 to 0.90 mm RMS, against 0.29 to
    1.07 mm for Lane B.
  - Its weak point is trimmed features: the rim band's zebra, and the corner-radius precondition.
- **Lane B** is valid everywhere and editable through named landmarks. It is the most general
  topology tool, and the armor demo below shows it on a closed, solid object.
  - Its fitted cages are 0.2 to 1.1 mm off the intent.
  - Creases need more support than the current recipe gives.
  - Its cage edits undershoot by 1 to 18 % because subdivision smooths the cage.
- **Lane A** (the current method) matches its own intent almost exactly, since the intent is its
  own library.
  - It produced the one invalid candidate (intake) and an off-crease bend row (hood).
  - It cannot rebuild a dimension variant without code changes.

## 4. Generalization: a non-automotive object from a recipe only

The object is a **forearm armor guard with a mounting bracket**. Its recipe,
[`references/phase2b22/armor_panel_recipe.json`](../references/phase2b22/armor_panel_recipe.json),
has 34 steps; `make_armor_recipe.py` beside it writes the recipe. The recipe uses only generic ops:

- `curve.interpolate`;
- `cage.from_sections` / `from_rows` / `orient` / `crease` / `open` / `split_panels` /
  `solidify` / `shrinkwrap`;
- `subd.evaluate`;
- `validate.mesh`;
- `assembly.build`, with one `seated_contact` interface contract.

No `procedural.*` (vehicle library) op is used, and no engine code was written or changed for it.
The only engine changes made while building it were general bug fixes, each now covered by a
regression test:

- a `from_sections` indexing bug;
- `split_panels` pushing support rows clear of a tight split;
- `assembly.build` accepting material lists.

The recipe defines the guard's shape:

- 17 parametric sections;
- a creased spine;
- three vents;
- a panel split line;
- 5 mm thickness.

A separate bracket is shrinkwrapped onto the inner skin with a 0.5 mm preload.

| build | parameters changed | guard faces | validation | self-x | interface | GLB (tris / non-manifold / overlaps) | build s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| default | (length 0.42, radii 0.068/0.085, thickness 5 mm) | 8,832 | passed | 0 | intended, 0.71 mm (contract 1.5 mm) | 17,664 / 0 / 0; bracket 512 / 0 / 0 | 5.26 |
| variant | length 0.36, radii 0.058/0.072, flare, spine, thickness 4 mm | 8,832 | passed | 0 | intended, 0.93 mm | 17,664 / 0 / 0; bracket 512 / 0 / 0 | 4.61 |

Cage: 578 vertices, 552 faces, 304 creased edges. The renders are in
`benchmarks/v2/phase2b22/generalization/`: clay, zebra, wireframe and cage, two views per build.

*Manually observed:* the guard's shell, spine and split read correctly. The three vents are
3x4-cell cage openings and read faceted, with wavy zebra at their rims. This is backlog item
`P2B22_ARMOR_VENT_FACETING`, and Lane C trimmed recesses would be the better tool for them.

## 5. Skill: `hybrid-surface-modeling` (executable, not documentation)

`skills/hybrid-surface-modeling/` contains `SKILL.md`, `contract.json` and
`scripts/run_recipe.py`. The skill:

- validates a recipe against the JSON schema and the op contracts;
- chooses a lane per feature (`--choose`);
- runs the recipe;
- checks interface contracts;
- renders and inspects the renders (`--render`).
  - The inspection gives only image statistics: object coverage, mean luminance and clipping.
    It is **not** a realism score.
- exports GLB (`--export`);
- writes a `run_report.json` that is validated against its schema.

Rejections carry the failing step, the error code and the contract's repair hint. Exit codes
are 0 for passed, 1 for validation failure and 2 for rejected.

`python -m foundry audit-skills` counts it as production-complete: 7 executable production skills
(previously 6), with V1 preservation intact. Its four automated tests run the armor recipe end to
end through a subprocess, and reject a schema error and a sharp-cornered recess (`E_GEOMETRY`
with the "round the outline corners" hint).

## 6. Vehicle regression repair (Kestrel GT V2, 2B.2.1 regressions)

The details are in [phase2b22_remediation.md](phase2b22_remediation.md). The evidence is in
`benchmarks/v2/phase2b22/vehicle/`: `vehicle_validation_v2.json`, `before_after.json` and
`retopo_investigation.json`.

All vehicle changes are gated behind V2 design-spec keys. V1 rebuilds identically: 82 components,
279,074 faces, 289,034 vertices.

| Measure | 2B.2.1 | 2B.2.2 |
| --- | --- | --- |
| Faces the export sliver pass dropped / edges it collapsed | 10 / 4 | 0 / 0 (the pass stays on and finds nothing) |
| Components with needles before the sliver pass | 8 | 0 |
| Design faces turned over by the panel finish (new check) | 58 | 0 |
| Surface defect candidates (> 8 deg off declared lines; threshold unchanged) | 5 | 2 |
| Unintended intersection pairs | 21 | 0 (32 intended under explicit contracts, 0 contract violations) |
| Hood / deck corner crease sharp edges | 20 / 20 | 20 / 20 |
| Width delta, mirror crease, minimum wheel clearance, ground clearance | +0.2 mm, 0.85 deg, 11.8 mm, 115 mm | +0.2 mm, 0.85 deg, 11.9 mm, 115 mm |
| Minimum fender coverage | 9.2 mm | 8.8 mm (limit >= 0) |
| Faces | 303,916 | 297,082 |

The ride height, wheel size and global mesh density are unchanged. Some details matter for review.

- **The 5 to 2 defect count needs reading carefully:**
  - one edge was fixed in geometry (fender/cowl);
  - two rear-bumper edges along the belt crease's run-out into the tail are now on a **declared**
    feature line (`belt_crease_T3_runout`; the surface follows it within 0.91 mm at 57 of 57
    stations);
  - two edges at the rear seam corner (10.6 and 9.8 deg) stay **open**.

  The owner may judge the declaration differently. It is a designed crease fading out, not a
  whitelist, but it does change the count.
- **The 21 intersection pairs were removed in geometry**, not whitelisted. The fixes:
  - glass sits in the seam bisector;
  - seam-plane clearance for rolls and flanges, with per-edge planes at corners;
  - the narrow-trim finish;
  - floor rows scaled clear of the liners;
  - liner arcs trimmed at the bumper ends.

  Intended contacts are now classified by explicit interface contracts
  (`foundry/automotive/interfaces.py`: region plus maximum depth); any pair without a contract is a
  violation. The 17 contracts were derived from the current build, starting from the old name
  patterns. They catch contacts that move or deepen, but they do
  not prove that today's contacts are right by design (backlog `P2B22_CONTRACTS_DERIVED_FROM_BUILD`).
- **The folded faces were fixed at the source** in the layout, as the owner asked:
  - the acute tip patches are split into three;
  - the mirror-plane boundary is snapped before welding;
  - an orientation guard on the panel-finish shrink.

  The guard narrows the shut line locally: 0.89 mm at the fender and quarter tips, and down to
  0.32 mm on the cowl trim, against 3.55 mm nominal (backlog
  `P2B22_GUARDED_SHUT_LINE_NARROWING`).

  A curved-seam variant was tried and rejected because it softened the hood and deck corner
  creases (20/20 down to 6/0). A test now guards those creases.
- **Retopology test.** It was investigated under controlled load and **not reproduced**: 65 of 65
  passes across these conditions:
  - isolated;
  - 4 and 24 CPU-spinner processes on 12 CPUs;
  - `--threads 1`;
  - the real pytest node under load.

  QuadriFlow's output was bit-identical in every run. The "non-deterministic under load"
  hypothesis is refuted, and the root cause stays unknown. The only change is that the assertion
  message now reports the measured values. The item stays open.
- **Tests were tightened, not weakened.** The defect total went from <= 5 to <= 2, with the fender
  and front bumper required at 0. The corner creases must keep >= 20 sharp edges. Four new vehicle
  tests check:
  - the sliver pass finds nothing;
  - no face is turned over;
  - the tip and run-out layout exists;
  - intersections follow the contracts.

  A new file adds 10 synthetic tests (`tests/test_phase2b22_remediation.py`). No threshold was
  lowered.

No new vehicle renders were produced in this phase. The vehicle is not the subject of this
checkpoint.

## 7. Tests and measured resources

**Full suite: 216 passed, 0 failed, 0 skipped**, in 1,872 s (31 min 12 s) wall clock.

- Command: `python -m pytest -q`, with `PYTHONPATH=.`, Blender 5.3 present.
- Peak resident memory of pytest and its children: about 1,002 MB, sampled once per second.
- Machine: Windows 11, 12 logical CPUs, 15.9 GB RAM, Python 3.14.5.

The intermittent retopology test passed in this run. That is consistent with section 6, and it
is not evidence of a fix.

New in this phase:

- `tests/test_modeling_core.py`:
  - subdivision, including the Blender cross-check;
  - every op contract is complete, and every op's example runs;
  - registry and recipe errors;
  - cage, B-spline and trim regressions;
  - validators, assembly contracts and the candidate gate.
- `tests/test_modeling_lanes.py`:
  - the intent equals the library;
  - all 12 lane x component builds, with the Lane A intake asserted to self-intersect as a
    documented limitation;
  - edits and variants;
  - standalone Lane C recipes;
  - the armor default and variant.
- `tests/test_modeling_skill.py`: the skill contract, an end-to-end run, rejections with repair
  hints, lane choice and render inspection.
- `tests/test_phase2b22_remediation.py` plus four new vehicle tests in
  `tests/test_kestrel_v2.py` (section 6).

Every pre-existing test is kept.

**Benchmark resources** (`component_benchmark.json`): the whole benchmark run took 580 s, with a
Python peak RSS of 465 MB. Blender rendering and export took 40.3 s for 88 renders and 12 GLBs.
The generalization builds took 5.3 s (default) and 4.6 s (variant).



## 8. Limitations (not hidden)

- **No Class-A claim.** Continuity here is measured on the evaluated mesh (dihedral angles,
  normal jumps at seams). B-spline patches are C2 inside a patch. Seams are G1-aligned only where
  `nurbs.align_g1` is applied. Subdivision surfaces are C2 except at extraordinary vertices and
  creases. None of this was measured as G2 curvature continuity across boundaries.
- **Lane A intake is invalid** (21 self-intersections, 33 GLB overlaps). Lane A cannot rebuild
  dimension variants without code changes. The Lane A hood has an off-crease bend row (160
  edges).
- **Lane B:**
  - soft creases on the hood (max dihedral 3.6 deg vs about 20 deg intended, 1.0 mm RMS);
  - cage edits undershoot by up to 18 %;
  - zebra disturbance around the door handle (manually observed).
- **Lane C trims:**
  - stepped zebra in the trim band at the intake rim, and a visible density boundary (manually
    observed);
  - `trimmed_recess` rejects outlines whose corner radius is below 0.4 x the floor offset
    (sharp corners would need mitred walls);
  - a synthetic slot at 4 mm trim density folded its floor (8 crossings). The benchmark densities
    are clean.
- **Armor vents** are faceted.
- **The benchmark is small:** four components, one intent, and one designer edit each.
  "Editing flexibility" is one scripted edit per candidate, not a usability study.
- **The intent is the current library's own form.** That favours Lane A on reference agreement,
  which is why A's reference RMS is near zero.
- **Lane D** (sculpt and external candidates) is wired, contracted and tested on synthetic inputs.
  No local AI model is installed, so no AI candidate was evaluated.
- All vehicle-level open items stay open in the backlog, as listed below.

## 9. Backlog

[`docs/regression_backlog.md`](regression_backlog.md) and `benchmarks/v2/regression_backlog.json`
are regenerated. New items are `P2B22_*`: Lane A intake folds, Lane A hood off-crease row, Lane A
no parametric variant, Lane B soft creases, trim-band zebra steps, fine-density floor folds,
recess corner precondition, armor vent faceting, guarded shut-line narrowing, and contracts
derived from the build. 61 items in total, 48 open.

Resolved this phase, with measured evidence:

- the folded tips;
- the 21 intersection pairs;
- the fender/cowl edge.

Still open:

- the 2 rear-corner defect candidates (`P2B21_REAR_SEAM_TOP_FOLD`) and the end-region corner
  candidates;
- the intermittent retopology test (not reproduced);
- retopology/LOD;
- kingpin geometry;
- the front-bumper centre line (not diagnosed);
- the handle pocket and mirrors;
- the interior placeholder and materials;
- the visual gap to the targets.

## 10. Recommendation

1. Adopt **Lane C as the default for designed body surfaces** (panels, creased sections, blends).
   **Lane B** is for topology-driven parts: closed solids, split panels, organic or hard-surface
   kit, as in the armor demo. **Lane A** stays for package-driven mechanical parts (wheels,
   brakes, tyres) and not for body panels.
2. Before any vehicle rebuild, fix the two weaknesses this benchmark exposed:
   - conforming trim tessellation, to remove the trim-band zebra steps, plus a fold-checked floor
     relaxation;
   - mitred corners for sharp recesses.
3. Then re-run this benchmark on a second, independent intent that is not derived from the current
   library. The present intent favours Lane A.
4. **Stop for owner review.** No complete vehicle rebuild until the owner accepts the lane choice
   and these renders.


