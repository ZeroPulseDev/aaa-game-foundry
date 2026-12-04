# Phase 2B.2.3: Precision Surface Mastery and Independent Validation (checkpoint)

Status: **checkpoint for owner review**. No vehicle was rebuilt and Kestrel GT V3 was not started,
as instructed.

Every number in the measured tables comes from `benchmarks/v2/phase2b23/independent_benchmark.json`.
The tables are generated from that file; none are hand-typed. Items marked *observed* are my own
reading of the renders. They are not measurements, and no realism score appears anywhere in this
phase.

Two kinds of continuity are kept apart throughout:

- **Mesh continuity** is the dihedral angle between adjacent triangles and the normal jump across
  patch seams.
- **Mathematical continuity** is what the construction guarantees: G0 folds, G1-aligned control
  legs, and the C2 interior of a cubic B-spline.

Neither one is a Class-A or "G2 everywhere" claim. Technical validation is not visual approval:
every "fixed" item below waits on owner review of the renders.

## Build and reproduce

```
PYTHONPATH=. python references/phase2b23/make_independent_spec.py   # regenerate the independent spec (numpy + math only)
PYTHONPATH=. python references/phase2b23/make_drawings.py           # orthographic drawings of the four spec components
PYTHONPATH=. python -m foundry.modeling.phase2b23                   # both lanes x 4 components, variants, contracts, trim before/after,
                                                                    # Blender renders / exports / subdivision cross-check (Blender 5.3 optional)
PYTHONPATH=. python -m foundry.modeling.phase2b23 --no-renders
PYTHONPATH=. python -m foundry modeling-contracts                   # re-export foundry/modeling/contracts.json and docs/modeling_ops.md
PYTHONPATH=. python -m pytest -q
```

## 1. Report correction (Phase 2B.2.2)

`docs/phase2b22_report.md` section 3.5 was corrected; no measurement changed. It had said Lane C
gave the best reference agreement on the door, hood and fender. Its own table shows **Lane A** is
lowest there (0.009 / 0.032 / 0.026 mm vs 0.167 / 0.064 / 0.032 mm for Lane C). That is expected,
because the design intent was derived from Lane A's library.

The correction states the actual reasons Lane C is provisionally preferred:

- lower curvature noise;
- a valid intake;
- parametric variant rebuilds;
- build time.

That dependence of the benchmark on the lanes themselves is why this phase builds an independent
spec (section 4).

## 2. Trimmed-surface repair (2B.2.2 regressions)

**Defects.** Two defects carried over from 2B.2.2:

- `P2B22_TRIM_BAND_ZEBRA_STEPS`: stepped zebra reflections around trimmed recesses.
- `P2B22_TRIM_FINE_DENSITY_FOLDS`: floor folds when the trim density was raised.

**Cause.** The legacy trim cut a regular (u, v) grid and patched the gap with a band of
triangles. The band's rows did not follow the rim, so shading normals stepped along it. On a
narrow slot the band rows also crossed the floor.

**Reproduction.** On a synthetic 4 mm / 6 mm slot, the legacy band reproduces the reported 8 floor
crossings. That is pinned by `test_legacy_band_reproduces_the_fine_density_fold`.

**Fix: geometry only, no custom normals.** `trim.conform` tessellates the trimmed surface in
rows that follow the exact rim:

- graded parameters, with adjacent-row ratio ≤ 1.35;
- rim sampling in the 3D metric, so a sheared parametrisation no longer creates false corners;
- drafted walls built from rim offset rows;
- a floor zipper that is checked in 3D.

The legacy mode stays available as `trim="legacy"` for the before/after evidence.

**Evidence.** The 2B.2.2 intake and door recipes were re-run identically except for the trim
mode, with matched cameras (table 5.5 and `comparisons/trim_before_after.png`). The density tests
cover `trim_max_edge` 12 / 6 / 4 / 3 mm.

**Not fixed.** The door re-run with the conforming trim still has floor-zipper needles at the
tight slot ends. The inset floor ring bunches to 0.15–0.26 mm edges against a 2.3 mm median.
Choosing the floor margin by 3D worst-triangle ratio did not remove them. This is tracked as
`P2B23_DOOR_CONFORM_FLOOR_SLIVERS` with the measured values, and the planned fix is to re-space
that ring. No Lane C recess in the independent benchmark has needles.

## 3. New and extended operations

The registry grew from 41 to **54 ops**; contracts are in `foundry/modeling/contracts.json` and
`docs/modeling_ops.md`. Every op has an executable example that the contract tests run.

| op | purpose |
| --- | --- |
| `nurbs.trimmed_openings` | several recessed or through openings on one surface (single or composite), each with its own conforming trim |
| `nurbs.composite` | join patches along u into one parameter domain so a trim can span the joint |
| `nurbs.swap_uv` | transpose a patch so section-by-section lofts can be joined across sections |
| `nurbs.project_uv` | closest-point (u, v) of 3D points, so outlines authored in 3D drive trims exactly |
| `nurbs.move_to_target` | exact target edit with C2 falloff (parity with Lane B) |
| `curve.rounded_outline` | per-corner radius in metres, sharp (0) or rounded, rounding done in the surface metric |
| `curve.closed_spline_uv` | free-form closed outlines (periodic centripetal Catmull-Rom) |
| `curve.surface_metric` | metres per unit u / v around a uv box |
| `cage.corner` | declared corner vertices (infinite vertex sharpness): the limit interpolates them and borders keep their corners |
| `cage.crease_to_angle` | solve crease sharpness for a target dihedral; targets in the semi-sharp/fully-sharp gap are reported, never approximated |
| `cage.move_to_target` | exact limit-surface target edit (Lane B) |
| `cage.project_uv` | 3D outline → cage uv |
| `cage.cap` | quad-strip crown cap for closed-ring shells |

Extended ops:

- `nurbs.trimmed_recess`:
  - `corner_mode` (`round` / `mitre`, with monotone mitre rows) and `corner_deg`;
  - variable depth (`depth_end`, `depth_axis`);
  - `floor_radius` / `floor_rows`, `wall_rows`, `grade`;
  - `through` openings.
- `nurbs.align_g1`: `free_ends` / `free_span` blend G1 out toward a border corner.
- `cage.open`: `wall_mode="local"` uses per-vertex normals, and the floor follows a curved panel.

The recess feasibility check is kept, not weakened. An infeasible radius or slot returns a
structured `E_GEOMETRY` with the minimum radius or a mitre hint.

**Lane B feature control** (`tests/test_lane_b_control.py`, 9 tests):

- crease-angle solving, including the reported gap;
- feature-aligned support loops;
- an undershoot measurement, then an exact `move_to_target`;
- local edit influence;
- extraordinary-vertex targets;
- mixed sharp and smooth boundaries;
- a closed creased solid;
- panel split and thickness.

The controlled cages match Blender/OpenSubdiv at integer sharpness. Fractional sharpness does not
match yet (`P2B23_FRACTIONAL_CREASE_BLENDER`).

## 4. Independent benchmark spec

`references/phase2b23/make_independent_spec.py` writes `independent_benchmark_spec.json` from
analytic design functions. It uses numpy and math only, and imports nothing from Lanes A, B or C;
a test checks this. The four components are:

| component | design content |
| --- | --- |
| fender | Double-curvature panel with a wheel arch, a haunch and an aero vent whose depth runs 18 → 30 mm along a slanted, variable-radius outline |
| door | Crowned outer panel with a 12° G0 shoulder fold fading in behind the front shut line, a concave lower flare, and a recessed handle with drafted walls and a floor fillet |
| fascia | Wrapped bumper fascia with an upper G0 fold, a 60 mm-deep grille recess, two intakes and a through splitter slot |
| helmet | Original robotic helmet (no likeness of any existing design): a closed crowned shell, a 104° wrap-around visor seat and two side vents, in a 4 mm shell |

Each component carries:

- construction sections;
- **held-out validation curves**, never given to the builders;
- landmarks and dimensions;
- 3D feature outlines;
- an edit probe;
- matched cameras;
- one **dimensional** and one **layout** variant.

Budgets are equal across lanes per component (triangle budget, max edge, subdivision level).
Lighting is neutral; cameras are matched.

Six **prospective interface contracts** were authored in the spec before any build:

- C1: fender/door shut line, gap and flush;
- C2: handle hand clearance;
- C3: grille insert seat with draft;
- C4: fascia beam clearance;
- C5: helmet head clearance;
- C6: visor seat depth.

**Spec errors found by the builders**, fixed in the generator and pinned by tests
(`P2B23_SPEC_DENSITY_LESSONS`):

- Sparse polygon outlines became chords cutting 19 mm and 36 mm into curved panels.
- 10-point fillets read as 5 mm radii.
- 13 fascia sections could not define the wrap.
- The helmet crown was undefined.

The builders found these; nothing was tuned to make a lane pass.

## 5. Results (measured)

Lane C (precision patches) and Lane B (feature-driven subdivision) were compiled from the same
spec by `recipe_c` / `recipe_b`. Recipes are saved under `benchmarks/v2/phase2b23/recipes/`.
"valid" means all of the following are zero:

- self-intersections;
- needles;
- degenerate faces;
- non-manifold edges;
- inconsistent winding.

### 5.1 Geometry, accuracy and validity (measured)

| component | lane | built | valid | tris | self-x | needles | degenerate | ref RMS / max mm | landmark max mm | dims max err mm | excess section inflections | off-declared sharp edges | build s | CPU s | RSS MB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fender | C | yes | **yes** | 28828 | 0 | 0 | 0 | 1.038 / 3.165 | 2.379 | 0.09 | 1 | 0 | 9.57 | 8.844 | 65.7 |
| fender | B | yes | **yes** | 32256 | 0 | 0 | 0 | 0.295 / 1.586 | 5.213 | 0.03 | 3 | 0 | 2.325 | 2.25 | 82.6 |
| door | C | yes | **yes** | 20006 | 0 | 0 | 0 | 0.365 / 2.57 | 2.868 | 0.04 | 0 | 0 | 7.037 | 6.516 | 90.1 |
| door | B | yes | **yes** | 26112 | 0 | 0 | 0 | 1.069 / 2.714 | 3.35 | 1.3 | 7 | 11 | 2.29 | 2.078 | 96.2 |
| fascia | C | yes | **yes** | 77005 | 0 | 0 | 0 | 0.346 / 1.227 | 1.199 | 0.0 | 0 | 0 | 71.852 | 70.609 | 107.0 |
| fascia | B | yes | **no** | 79104 | 820 | 8 | 0 | 1.644 / 4.64 | 6.11 | 1.28 | 13 | 138 | 8.145 | 7.938 | 133.1 |
| helmet | C | no | - | - | - | - | - | - | - | - | - | - | - | - | - |
| | | *closed shell: Lane C has single-direction composites only (patches joined along u); a crowned closed helmet ne* | | | | | | | | | | | | | |
| helmet | B | yes | **no** | 87296 | 833 | 0 | 0 | 1.788 / 8.051 | 8.805 | 5.75 | 4 | 306 | 4.576 | 4.562 | 143.1 |

### 5.2 Features, continuity, edits and exports (measured)

| component | lane | recess depth median (spec) mm | fold line mesh dihedral max / p90 deg | patch seam normal jump max deg | edit: target error mm / influence beyond 2r mm | GLB tris re-import / defects / BVH overlaps | FBX tris / defects |
| --- | --- | --- | --- | --- | --- | --- | --- |
| fender | C | vent 23.197 (18.0->30.0) | - | 1.4199 | 0.011 / 0.3131 | 28828 / 0 / 0 | 28828 / 0 |
| fender | B | vent 23.835 (18.0->30.0) | - | - | 0.0428 / 0.0 | 32256 / 0 / 0 | 32256 / 0 |
| door | C | handle 31.976 (32.0) | 11.919 / 0.855 | 11.9203 | 0.0032 / 0.0125 | 20006 / 0 / 0 | 20006 / 0 |
| door | B | handle 31.989 (32.0) | 12.556 / 12.383 | - | 0.6191 / 0.0 | 26112 / 0 / 0 | 26112 / 0 |
| fascia | C | grille 59.993 (60.0); intake_l 32.223 (40.0->25.0); intake_r 32.227 (25.0->40.0); splitter_slot through | 36.143 / 0.592 | 36.1399 | 0.0045 / 0.2646 | 77005 / 0 / 0 | 77005 / 0 |
| fascia | B | grille 57.166 (60.0); intake_l 31.548 (40.0->25.0); intake_r 30.2 (25.0->40.0); splitter_slot through | 44.338 / 38.358 | - | 1.3149 / 0.0 | 79104 / 0 / 903 | 79104 / 0 |
| helmet | B | visor 7.487 (8.0); vent_l 6.385 (6.0); vent_r 6.249 (6.0) | 17.733 / 4.327 | - | 1.0525 / 0.0019 | 87296 / 0 / 846 | 87296 / 0 |

### 5.3 Variants (same compiler, regenerated spec; no code changes)

| component | variant | lane | built | valid | tris | self-x | needles | ref RMS mm | recess depths mm |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fender | dimensional | C | yes | yes | 32278 | 0 | 0 | 0.924 | vent 23.358 |
| fender | dimensional | B | yes | yes | 33408 | 0 | 0 | 0.302 | vent 23.955 |
| fender | layout | C | yes | yes | 31066 | 0 | 0 | 1.001 | vent_upper 21.283, vent_lower 18.173 |
| fender | layout | B | yes | **no** | 38400 | 19 | 0 | 0.44 | vent_upper 23.084, vent_lower 18.456 |
| door | dimensional | C | yes | yes | 21548 | 0 | 0 | 0.404 | handle 31.977 |
| door | dimensional | B | yes | yes | 26880 | 0 | 0 | 1.258 | handle 31.939 |
| door | layout | C | yes | yes | 21158 | 0 | 0 | 0.4 | handle 35.985 |
| door | layout | B | yes | yes | 22272 | 0 | 0 | 1.143 | handle 36.03 |
| fascia | dimensional | C | yes | yes | 79953 | 0 | 0 | 0.211 | grille 59.994, intake_l 32.33, intake_r 32.328 |
| fascia | dimensional | B | yes | **no** | 78848 | 541 | 5 | 1.595 | grille 58.302, intake_l 31.792, intake_r 30.108 |
| fascia | layout | C | yes | yes | 71532 | 0 | 0 | 0.356 | grille_l 59.994, grille_r 59.993, intake_l 32.096, intake_r 32.092 |
| fascia | layout | B | yes | **no** | 61696 | 100 | 1 | 1.565 | grille_l 59.7, grille_r 56.065, intake_l 29.176, intake_r 29.41 |
| helmet | dimensional | C | no | - | - | - | - | - | closed shell: Lane C has single-direction composites only (patches joi |
| helmet | dimensional | B | yes | **no** | 87296 | 801 | 0 | 1.86 | visor 7.44, vent_l 6.351, vent_r 6.234 |
| helmet | layout | C | no | - | - | - | - | - | closed shell: Lane C has single-direction composites only (patches joi |
| helmet | layout | B | yes | **no** | 96512 | 2365 | 2 | 1.914 | visor 6.822, vent_l1 6.231, vent_l2 8.001, vent_r1 6.385, vent_r2 7.944 |

### 5.4 Prospective interface contracts (authored in the spec before any build)

| contract | lane | status | measured |
| --- | --- | --- | --- |
| C1_fender_door_shut_line | B | fail | {"gap_mm": [4.0, 4.0], "flush_max_mm": 2.503, "edge_tangent_diff_max_deg": 5.124, "samples": 64, "z_compared_m": [0.3686, 0.834]} |
| C1_fender_door_shut_line | C | pass | {"gap_mm": [4.0, 4.0], "flush_max_mm": 0.161, "edge_tangent_diff_max_deg": 0.334, "samples": 58, "z_compared_m": [0.3692, 0.8277]} |
| C2_door_handle_hand_clearance | B | pass | {"depth_min_mm": 31.524, "floor_width_mm": 44.72} |
| C2_door_handle_hand_clearance | C | fail | {"depth_min_mm": 31.929, "floor_width_mm": 21.54} |
| C3_fascia_grille_insert_seat | B | fail | {"depth_median_mm": 57.166, "depth_range_mm": [0.053, 59.762], "min_effective_draft_deg": "not measured in this lane (cage.open draft is a construction parameter)"} |
| C3_fascia_grille_insert_seat | C | pass | {"depth_median_mm": 59.993, "depth_range_mm": [59.953, 60.002], "min_effective_draft_deg": 3.0} |
| C4_fascia_beam_clearance | B | pass | {"min_clearance_mm": 98.04} |
| C4_fascia_beam_clearance | C | pass | {"min_clearance_mm": 79.45} |
| C5_helmet_head_clearance | B | fail | {"min_clearance_mm": -3.58, "note": "radial distance from the proxy ellipsoid to the inner shell (approximation of the true normal distance)"} |
| C5_helmet_head_clearance | C | not_evaluated | {"detail": "part not built in this lane"} |
| C6_helmet_visor_seat | B | pass | {"depth_median_mm": 7.487, "depth_range_mm": [4.141, 9.513], "min_effective_draft_deg": "not measured in this lane (cage.open draft is a construction parameter)"} |
| C6_helmet_visor_seat | C | not_evaluated | {"detail": "part not built in this lane"} |

### 5.5 Trim before / after (2B.2.2 recipes, identical except the trim mode)

| case | faces | self-x | needles | worst area ratio | rim shading-normal error p50 / p95 deg |
| --- | --- | --- | --- | --- | --- |
| intake_band | 7049 | 0 | 0 | 0.01974 | 7.4348 / 7.4815 |
| intake_conform | 8589 | 0 | 0 | 0.0071 | 1.8353 / 1.8554 |
| door_band | 11012 | 0 | 0 | 0.01826 | n/a (composite surface) |
| door_conform | 13086 | 0 | 2 | 0.00033 | n/a (composite surface) |

Blender/OpenSubdiv cross-check of the Lane B cages: ok=True; per cage max distance (m): fender_B 3e-07, door_B 5e-07, fascia_B 0.0019817, helmet_B 1e-07

Blender stage: {'ok': True, 'seconds': 78.4}; total run 1787.7 s; Python peak RSS 4450.4 MB; machine {'platform': 'Windows-11-10.0.26300-SP0', 'cpu_count': 12, 'python': '3.14.5', 'ram_gb': 15.9}.

### What the results say

These statements are read from the tables above.

**Lane C**

- Valid on fender, door and fascia, and on every Lane C variant: zero self-intersections, needles
  and degenerate faces.
- Held-out validation RMS is 1.04 / 0.37 / 0.35 mm.
- Recess depths hold the spec (handle 31.98 of 32 mm; grille 59.99 of 60 mm).
- It is the only lane to pass C1 (shut-line flush 0.16 mm) and C3 (grille seat with 3° draft).
- It fails C2; see the note below.
- It did not build the closed helmet.
- It is slower to build: the fascia takes 72 s.

**Lane B**

- Gives the better held-out fit on the fender: 0.30 vs 1.04 mm RMS.
- Builds 3–9× faster.
- Is the only lane that builds the helmet.
- Invalid on the fascia and the helmet, and on five of its eight variants.
- Its recesses are simplified: grille 57.2 of 60 mm, no floor fillet.
- Its fender edge sits up to 2.55 mm inside the design, so it fails C1.

**C2 (handle hand clearance) is probably a spec conflict**, not a lane result. Lane C measures the
flat floor, and its 6 mm floor fillets are tagged separately. By the spec's own handle numbers, the
flat floor is about 45 − 2·32·tan 4° − 2·6 ≈ 28.5 mm before the 4 mm entry-radius insets, against
a 25 mm requirement. Lane B "passes" because its recess has no draft or fillet structure. The
owner should decide what C2 means (`P2B23_CONTRACT_C2_C`); the measurement was not changed.

**Mesh continuity vs mathematical continuity**

- Lane C's door fold has mesh dihedral p90 0.86° and max 11.9°: the max is the declared 12° G0
  fold, and away from it the mesh is smooth.
- Lane B's fold reads 12.4° at p90, so its semi-sharp crease spreads the fold over a band.
- The fender seam's 1.42° normal jump is a mesh measurement at the deliberately blended-out G1
  corner. It is not a G1 claim.

**Exports and cross-check**

- GLB and FBX round-trips preserve triangle counts with zero defects for every built candidate.
- The re-imported GLB shows BVH self-overlaps only on the already-invalid fascia B and helmet B.
- The Blender/OpenSubdiv cross-check matches the fender, door and helmet cages to ≤ 5e-7 m.
- The fascia B cage differs by 1.98 mm. The cause is not diagnosed; fractional crease sharpness
  (`P2B23_FRACTIONAL_CREASE_BLENDER`) is the leading candidate (`P2B23_FASCIA_B_SUBD_MISMATCH`).

### 5.6 Measurement corrections made in this phase

Two validators were wrong and were fixed before the final run. Both fixes are recorded in
`ENGINE_CHANGES` and have regression tests.

- **Declared-feature proximity.** It measured distance to the curve's *samples*. Landmark
  polylines are 13–30 mm apart, so 40 fascia Lane C edges on the fold were reported as "sharp off
  declared". They lie 0.3 mm from the fold curve itself. The check now uses distance to the
  densified curve.
- **C1 gap/flush.** `np.interp` clamped outside the door edge's sampled z range, so fender samples
  below it were compared with the door's lowest sample. On the crowned side that gave a false
  1.96 mm flush error, although each edge is within 0.17 mm of the design and the design is
  exactly flush. The check now compares the common z interval only (`z_compared_m` is reported).
  Lane B still fails C1 for a real reason: its fender edge sits up to 2.55 mm inside the design,
  because the subdivision limit pulls the boundary inward.

### 5.7 Visual evidence

All visual evidence is in `benchmarks/v2/phase2b23/comparisons/`. Renders are Blender 5.3 clay,
zebra, wireframe and control-representation passes, at matched cameras with neutral lighting.

| file | content |
| --- | --- |
| `<component>_v0.png`, `<component>_v1.png` | Lane C vs Lane B per component (clay, zebra, wire, control net/cage) |
| `section_<component>_<opening>.png` | recess cross-sections against the spec depth and draft |
| `trim_before_after.png` | legacy vs conforming trim at matched cameras, zebra close-ups |
| `sharp_vs_rounded.png` | mitred vs rounded recess corners |
| `variants.png` | dimensional and layout variants, both lanes |
| `reimport.png` | GLB re-import views |

Per-view renders are in `renders/`; GLB/FBX exports and round-trip checks are in `exports/`.
Private reference imagery stays outside Git (`references/private_visual_targets/` is ignored).

### 5.8 Observations from the renders (*observed*, not measured)

These are my readings of the comparison sheets. They are not scores, and they need owner review.

**Trim before/after**

- **Intake:** the conforming trim removes the stepped stripe edges along the legacy band. The
  wireframe shows the zipper row at the trim as a band of triangles; its zebra stripes stay
  continuous.
- **Door:** the conforming close-up shows a **wedge-shaped stripe break** that the legacy render
  does not have. I have not checked whether it coincides with the floor-ring slivers, and I have
  not resolved it. The trim repair is **not** visually accepted for the door case
  (`P2B23_DOOR_CONFORM_FLOOR_SLIVERS`).

**Fender**

- Lane C: zebra is continuous across the patch joins. The diagonal joins are visible in the
  wireframe as density changes only.
- Lane B: a diagonal shading line runs from the upper-front border corner to the vent, and the
  vent rim is lumpy, following the cage polygon.

**Door**

- Lane C: clean fold and handle.
- Lane B: the fold is spread over a wide band, the handle region bulges, and the wireframe shows
  vertical density stripes.

**Fascia**

- Lane C: crisp grille, intakes and slot.
- Lane B: visibly crumpled around the grille and intakes, consistent with its 820
  self-intersections. Its control-cage render also shows a stray line leaving the cage to the
  left; not diagnosed.

**Helmet**

- Lane B: lumpy zebra over the crown and an uneven crest.
- The visor seat reads correctly in clay.
- The shell remains invalid (inner-side intersections).

## 6. Engine changes found while building

Each engine change is listed in `phase2b23.ENGINE_CHANGES` and in the JSON, with the component
that forced it. Recipes were otherwise compiled without per-component code. The main lessons:

- **Across-section joins need G1 that can blend out.** Where a section stack ends on a border
  corner, full G1 overshot the panel edge by 55–67 mm.
- **Fitted cages need declared corners**, otherwise the subdivision limit rounds panel-border
  corners (16 mm overshoot).
- **Lane B density must be regular and feature-aligned across each opening.** Squeezed rows
  folded and pinched the fender vent.
- **Composite tessellation must drop samples that coincide with seams.** One sample 1e-6 from a
  seam made 114 zero-length needles.
- **Recesses on wrapped shells need local normals and seam-aware selection.** One mean normal
  drove the helmet visor walls through the shell.

## 7. Vehicle backlog (no vehicle rebuild)

`benchmarks/v2/regression_backlog.json` (rendered in `docs/regression_backlog.md`) keeps every
existing defect.

- **Belt run-outs.** The two belt run-out edges that 2B.2.2 declared as a feature line are
  recorded as an **owner design decision** (`P2B23_BELT_RUNOUT_DESIGN_DECISION`). If the run-out
  is not an intended styling line, the two edges (9.09° and 8.44°) count as defects again.
- **Rear seam.** The two rear-seam corner candidates stay open.
- **Contracts.** The vehicle keeps derived contracts until the V3 rebuild. Prospective contracts
  are proven on the benchmark (section 4).
- **New items.** The new phase2b23 items are generated from the benchmark JSON (no hand-typed
  values):
  - Lane C closed shell;
  - Lane B shell-recess offset;
  - Lane B recess simplifications;
  - Lane C loft deviation;
  - fender corner G1 blend;
  - door conform slivers;
  - fractional crease mismatch;
  - crease sharpness gap;
  - invalid variants and failed contracts.

## 7a. Tests and resources

The full suite gives **266 passed** in 1844 s on the 12-core / 16 GB machine. That is the 216
tests of 73eec11 plus the new ones:

- `tests/test_trim_conform.py`: 13 cases;
- `tests/test_lane_b_control.py`: 9;
- `tests/test_phase2b23_benchmark.py`: 13, including the two measurement-correction regressions;
- executable contract examples for the 13 new ops.

A first full-suite run in parallel with the benchmark hit `MemoryError` in the trim tests. The
cause was `trim._dist_to_loop`, which allocated a dense points × segments × 3 array (366 MB). It
now works in chunks bounded to about 50 MB, with identical results.

The benchmark run took 1788 s, including 78 s of Blender. Python peak RSS was 4.45 GB.

## 8. Limitations (not hidden)

- **Helmet, Lane C: not built.** Lane C has single-direction composites only. A crowned closed
  shell needs a multi-patch G1 network around a crown cap. It is reported as a limitation, not
  simplified into an open shell.
- **Helmet, Lane B: built but invalid.** The solidified inner side self-intersects at the visor
  and vents. A uniform 4 mm offset cannot follow 1.5–2 mm entry radii.
- **Fascia, Lane B: invalid.** The deep 60 mm grille walls fold into a zig-zag rim, and its
  Blender subdivision cross-check differs (section 5).
- **Lane B recesses are simplified.** They use one depth per opening, have no floor fillet, and
  their rims follow the cage polygon.
- **Lane C loft deviation.** On the fender, Lane C lofts deviate more from the held-out curves
  than the Lane B limit fit does.
- **Fractional crease sharpness.** It does not yet match OpenSubdiv. Integer sharpness does.
- **Door re-run slivers.** The conforming trim still leaves floor needles on the 2B.2.2 door
  recipe (section 2).
- **Continuity claims.** All continuity figures are mesh measurements. G1 is guaranteed only where
  `align_g1` is applied in full. Within six control legs of the fender border corner it is
  blended out on purpose.

## 9. Recommendation: Kestrel GT V3 hybrid rebuild

The recommendation follows from the measurements above.

1. **Lane C for designed body panels**: fenders, doors, fascias, hood and deck. It met the spec
   with valid meshes on fender, door and fascia, held-out deviation in the sub-millimetre to
   ~1 mm range, exact recess depths, and the only C1 pass.
2. **Lane B for topology-driven solids**: mirrors, wheels, interior and mechanical parts. Also
   for closed shells, **after** shell-aware recesses (`P2B23_LANE_B_SHELL_RECESS_OFFSET`) and
   variable-depth walls with floor fillets.
3. **Before V3**, build the Lane C closed-shell network: multi-patch G1 with a crown cap and
   trims across patch seams. Without it the cabin/roof shell would fall back to Lane B.
4. **Write the V3 interface contracts prospectively in the vehicle spec** (shut lines,
   clearances, seats), as C1–C6 were here.
5. **Then deliver the complete hybrid vehicle with a playable Three.js runtime** as the next major
   deliverable, rather than more isolated component experiments.

Stopping here for owner review.
