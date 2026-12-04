# Phase 2B.2.2 item 7: Kestrel GT V2 regression repair

Scope: the four regressions carried over from the Phase 2B.2.1 checkpoint (`0fd6a1f`):

- folded faces at panel tips;
- the surface defect candidates;
- the unintended intersection pairs;
- the intermittent retopology test.

Every number below is measured. The evidence is in `benchmarks/v2/phase2b22/vehicle/`:

- `vehicle_validation_v2.json`: a fresh V2 evaluation, with intersections classified by the new
  interface contracts;
- `before_after.json`;
- `retopo_investigation.json`.

Diagnostic scripts and their outputs are in `workspace/phase2b22/` (not part of the package).

All vehicle changes are gated behind V2 design-spec keys. V1 rebuilds with identical counts: 82
components, 279,074 faces, 289,034 vertices.

## Summary

| Item | 2B.2.1 | 2B.2.2 | Status |
| --- | --- | --- | --- |
| Faces dropped / edges collapsed by the export sliver pass | 10 / 4 | 0 / 0 | **fixed**: the pass stays on and finds nothing |
| Components with needle faces before the sliver pass | 8: fender ×2, quarter ×2, hood, rear valance, plate recess, plate | 0 | **fixed** |
| Design faces turned over by the panel finish (new finding) | 58 (33 on the belt trim) | 0 | **fixed** |
| Surface defect candidates (> 8°, off declared lines) | 5 | 2 | 1 fixed, 2 declared as a designed feature line, 2 **open** |
| Unintended intersection pairs | 21 | 0 | **fixed**: 32 pairs intended under contracts, 0 contract violations |
| Retopology test | 1 failure in a loaded full-suite run | 65 / 65 passes under controlled load | **not reproduced**, root cause unknown |

No regressions elsewhere (`before_after.json`):

| Measure | 2B.2.1 | 2B.2.2 |
| --- | --- | --- |
| Width delta | +0.2 mm | +0.2 mm |
| Mirror-plane crease | 0.85° | 0.85° |
| Minimum wheel clearance | 11.8 mm | 11.9 mm |
| Ground clearance | 115 mm | 115 mm |
| Minimum fender coverage | 9.2 mm | 8.8 mm (limit ≥ 0) |
| Recess depths | all pass | all pass |
| G1 seam jumps > 5° | 0 | 0 |
| Hood corner crease, sharp edges on the declared line | 20 | 20 |
| Deck corner crease, sharp edges on the declared line | 20 | 20 |
| Faces | 303,916 | 297,082 |

The ride height was not lowered, the wheels were not enlarged, and the mesh density was not
raised. The total face count is 6,834 lower; that change is not attributed per component here.
The only failing validation check is the one that already failed in 2B.2.1: surface defect
candidates, now 2 against a threshold of 0.

## Item 1: folded faces and needles, fixed at the source

**Before.** The 2B.2.1 export sliver pass dropped 10 zero-width folded faces and collapsed 4
roll edges; the dropped faces left sub-millimetre cracks. A needle diagnosis with the sliver pass
disabled (`needle_diag.py`, `diag_base.json`) found three separate causes:

1. **Acute patch corners at the panel tips** (fender front tip, quarter rear tip). The strip
   patches `fF_strip_front` and `q_strip_rear` had corners of about 169° and 11°. Their cells are
   about 3 mm wide, but the panel finish shrinks every boundary by gap/2 + radius = 3.55 mm, so
   the cells turned over.
2. **A slit along the symmetry plane** (hood, rear valance). Sculpt displacement moved
   symmetry-plane boundary vertices by up to about 1e-6 m, which is outside the mirror-weld
   tolerance. The halves were not welded, and the finish rolled both lips of the zero-width slit
   into needles.
3. **Plate recess and plate floor.** The recess floor is the aperture offset inward by the rim
   inset + entry radius + draft (about 11 mm). Near a rim corner, the vertices on the two edges
   are offset square to their own edges; they overshoot each other once the offset exceeds their
   4.5 mm distance from the corner. Two floor vertices landed on the same point.

A check written for this phase also found **58 design faces whose orientation the finish
reversed**. The needle test cannot see these. 33 of them were on `trim_belt`, a strip 6.7 mm wide
that narrows to 1.8 mm, inside a 3.55 mm shrink.

**Fixes** (all V2-gated):

- **Tip split** (`panels.tip_split`): `fF_strip_front` becomes a rectangle plus three tip patches
  (`fF_tip_a/b/c`) around a new node KH at (K.x, T4); `q_strip_rear` is split the same way
  (`q_tip_a/b/c`). The seams K→HC and Kr→DC stay straight (`panels.tip_seam_power` = 1.0).
  - Curved seams (power 2.75 front / 2.5 rear) avoided guarding at the tips, but they made the
    end-region boundary arrive tangentially at HC and DC. That softened the hood and deck corner
    creases from 20 / 20 sharp edges to 6 / 0.
  - They also moved the rear corner column, which merged away a design column and narrowed the
    exhaust void.
  - They were rejected, and a test now guards the corner creases.
- **Mirror snap** (`panels.mirror_snap_tol` = 1e-5 m): boundary vertices within the tolerance are
  moved onto y = 0 before welding.
- **Orientation guard** (`panels.shrink_fold_guard`, `layout._guard_folds`): after the shrink,
  every quad touching a moved boundary vertex must keep at least 2% of its design area, and every
  triangle of it (on either diagonal) that was positive in the design must stay positive. Where
  one does not, the shrink of its moved vertices is halved, for up to 24 passes. The local shut
  line is narrower where this acts. Measured:

  | Panel | Guarded vertices | Smallest kept shrink (nominal 3.55 mm) |
  | --- | --- | --- |
  | fender tip | 39 | 0.89 mm |
  | quarter tip | 36 | 0.89 mm |
  | door | 6 | 1.78 mm |
  | front_bumper | 2 | 2.15 mm |
  | pillars | 9 | 0.44 mm |
  | trim_belt | 20 | 0.40 mm |
  | trim_cowl | 6 | 0.32 mm |

- **Trim finish** (`panels.trim_finish`):
  - The belt, B-pillar and cowl trims use a 0.8 mm edge radius instead of 1.8 mm; a 6.7 mm strip
    cannot carry two 1.8 mm rolls.
  - No panel takes a shut-line gap against glass: glass is bonded into its aperture and carries
    its own clearance.
- **Rounded recess offsets** (`fascia_v2.round_corners`, `openings.recessed_opening(round_corners=True)`):
  each rim vertex takes its inward direction from the rim tangent over an arc-length window of ±
  the largest offset. The offset loops then round the corner instead of overshooting.
  - Limitation: this is not a general guarantee. On a synthetic square aperture with 4.5 mm
    corner cells it still turned the four corner floor cells over.
  - On the vehicle it is verified on the actual openings: 0 needles, every recess-depth check
    passes, and the taillamp lens embedding fell from 13.3 mm to 0.8 mm.

**After.**

- 0 needles with the sliver pass disabled.
- 0 design faces turned over (also a V2 test).
- With the sliver pass enabled (shipped), `info["slivers"] == {}`: 0 edges collapsed, 0 faces
  dropped. The sliver code is unchanged.

## Item 2: surface defect candidates (8° threshold unchanged)

| # | Panel | Angle | Location (m) | Diagnosis | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | fender_front | 8.04° | (0.595, 0.900, 0.818) | The rows of patch `fF_low_b` crossed the belt-crease band (T3) obliquely near XF3, so one cell straddled the crease. Adaptive edges and square crease edges did not help (square edges were much worse and were removed). | **fixed** by `panels.belt_support_strip` = 0.01, a thin patch row just below T3 that aligns the rows with the crease. dt = 0.008 / 0.012 / 0.02 also give 0. |
| 2, 3 | rear_bumper | 9.09°, 8.44° | (−1.738, 0.936, 0.943), (−1.745, 0.930, 0.945) | Edges along the belt crease running out into the tail. | **declared**, see below |
| 4, 5 | rear_bumper | 10.58°, 9.84° | (−1.722, 0.947, 0.936), (−1.730, 0.942, 0.939) | The T3 belt crease ends exactly at the seam corner Kr of the rear Gordon end region. The Gordon blend has no twist control at that corner. | **open** |

**Run-out line.** The crease run-out into the tail is a real design feature: the belt crease
continues past Kr and fades where `belt.sharpness_x` reaches 0 (x = −2.0 m). It is now declared
as the feature line `belt_crease_T3_runout`, switched on by `rear.layout_v2.belt_runout_line`. Its
path is the end-region surface curve at belt_z(x), with a mapping residual of at most 0.91 mm at
57 of 57 stations. Edges more than 2 mm from it remain candidates.

A first attempt used the spec's belt_y curve. It diverged from the surface by up to 63 mm and was
discarded.

What was tried for the open corner:

- curved rear seams (powers 1.6 and 2.5, and smoothstep), which gave 4 candidates and opened
  taillamp-void defects;
- extra rows and crease fading (from 2B.2.1), which gave 2 to 6 candidates.

The fix needs twist control at Kr (corner-compatible Gordon blending) or a G1 band along the end
region's top boundary. It is in the backlog.

**Belt-crease edge counts.** The number of sharp (> 8°) edges counted on the belt crease fell from
406 to 252. This is a sampling effect, not a change of surface (`belt_counts2.py`):

- The section field S(x, t) is unchanged by the layout.
- The support strip puts a 1 cm row beside the crease, which lowers the dihedral measured across
  this rounded crease. Door median 6.5° → 5.1°: under 8° either way.
- The tip patches take part of the T3 line out of the strip patches.

No edge became a defect candidate.

## Item 3: interface contracts replace the whitelist

`foundry/automotive/interfaces.py` (new) and `intersect.find_intersections(contracts=...)`.

A contract is

```
{name, a, b, kind, region, max_depth_m, reason, derivation}
```

- `kind` is one of `seated`, `bonded`, `through_mount` or `overlap_flange`.
- `region` is an AABB (optionally mirrored in y), a sphere, or a `wheel_band` (a ring around each
  wheel axis, resolved from the spec's wheel centres).
- Hit depth is the shorter part of the crossing edge, measured along the pierced triangle's
  normal.

A pair is **intended only if a contract matches it and every hit is inside the region and within
the depth limit**. Otherwise the pair is unintended, and its out-of-region and too-deep hits are
reported as `contract_violations`. Specs without contracts (V1) fall back to the old name
patterns, labelled `legacy name pattern`.

**Derivation of the 17 contracts in the V2 spec** (`make_contracts.py`, run on the final build):

- Each former `INTENDED_CONTACT` pattern that produces hits became a contract.
- Region: the measured hit extent plus 10 mm, with |y| folded. The brake disc and caliper use a
  wheel band.
- Depth limit: the measured maximum × 1.1, rounded up to 0.1 mm.
- Each contract records this in `derivation`.
- Patterns without hits were not converted, for example rim/tyre; a rim–tyre hit would be
  unintended.

The contracts catch real changes. Contracts derived on the curved-seam build flagged 7 pairs with
violations on the final build (exhaust, headlamp projectors, grille slats, intake blades), because
the end-region column change had moved those voids. They were then re-derived on the final
geometry.

Limitation: the regions and depths come from this build. They are a regression guard (a moved,
new or deeper penetration fails), not an independent proof that today's contacts are correct. The
deepest are design simplifications stated in `reason`:

| Contact | Measured depth |
| --- | --- |
| Caliper straddling the disc | up to 57 mm |
| Exhaust tips through the recess floor | 23 mm |
| Side-skirt root in the sill and fenders | 12 mm |
| Grille slat and intake blade ends in their walls | 11 mm and 9 mm |

**The 21 unintended pairs of 2B.2.1** (hit counts in brackets). None were whitelisted; all were
modelling errors and were removed in geometry.

| Pairs | Root cause | Fix |
| --- | --- | --- |
| pillars / windshield ×2 (75, 74) | Glass was excluded from the seam bisector, so the pillar flanges dived under the glass. | `panels.flange_bisector_glass` |
| decklid / rear_bumper (44); quarter / rear_bumper ×2 (5) | Bisector flanges converge over the sharp crest seams. | `panels.flange_seam_clearance` = 1.5 mm: roll and flange points stay at least 0.75 mm on their own side of the seam plane. |
| door / pillars ×2 (24); pillars / glass_side ×2 (20) | At panel corners, one averaged tangent put the seam plane askew. | One seam plane per adjacent edge where the boundary turns. |
| door / trim_belt ×2 (36); fender / trim_cowl ×2 (18); door / trim_cowl ×2 (14) | Turned-over trim faces gave reversed flanges. | Orientation guard and trim finish (item 1). |
| liner_front / underbody_centre ×2 (8) | The floor overlapped the liners. | `underbody_clear_liners` = 10 mm: floor rows near the openings are scaled in y. Scaling, not clipping, because clipping made needles. |
| front_lip / liner_front ×2 (3); rear_valance / liner_rear ×2 (3) | The liner arcs ran into the bumper ends. | `suspension.liner_bumper_end_trim_deg` = 3° |

**After:** 0 unintended pairs, 32 intended, 0 contract violations.

## Item 4: intermittent retopology test

**Before.** The test failed once with `self_intersections` during the 2B.2.1 full-suite run,
while another CPU-heavy job was running; 4 isolated reruns passed. The working hypothesis was that
QuadriFlow is non-deterministic under load.

**Investigation** (`retopo_invest*.py`; 12 logical CPUs, Blender 5.3). Each run executes the
valid-mesh half of the test exactly as the test does: a 64×32 UV sphere, target 600 faces, the
`mechanical_part` profile, LOD 0.5. Recorded per run:

- wall time and every assertion of the test;
- the report fingerprint;
- in the exact passes, hashes of the float32 vertex positions and of the face indices, and the
  measured self-intersection count.

| Condition | Runs passed | Median / max wall time | Distinct outputs |
| --- | --- | --- | --- |
| isolated | 10 / 10 | 4.0 / 4.8 s | 1 |
| 4 busy processes | 10 / 10 | 5.0 / 5.6 s | 1 |
| `--threads 1`, `OMP_NUM_THREADS=1` | 5 / 5 | 4.0 / 4.5 s | 1 |
| 4 busy processes and `--threads 1` | 5 / 5 | 4.8 / 5.3 s | 1 |
| 24 busy processes (2× CPUs) | 10 / 10 | 33.7 / 37.9 s | 1 |
| the real pytest node, 24 busy processes | 5 / 5 | 97–108 s per test | n/a |
| exact hashes, isolated | 10 / 10 | 4.2 / 4.9 s | 1 vertex hash, 1 face hash, self-intersections 0 |
| exact hashes, 24 busy processes | 10 / 10 | 36.1 / 39.5 s | 1 vertex hash, 1 face hash, self-intersections 0 |

**Findings.**

- 65 of 65 runs passed.
- The output is bit-identical in every run and under every condition. QuadriFlow is already
  called with `seed=0`. So the hypothesis that QuadriFlow is non-deterministic under load is
  **refuted** for the current code.
- Neither the test nor the tool has a timeout. CPU starvation only slows the test down.

**Root cause: not identified. The single 2B.2.1 failure could not be reproduced.**

No threshold, timeout or algorithm was changed. The test's assertion message now also reports the
measured values of failing checks and the face count, so a recurrence can be diagnosed from its
log. The backlog item stays open.

## Test changes

`tests/test_phase2b22_remediation.py` (new, synthetic, about 1 s):

- the mirror snap closes the slit;
- the orientation guard keeps a tapering one-cell strip from turning over, and leaves wide cells
  untouched;
- `gap_for` gives no gap against glass;
- the seam clearance holds at a 65° crest;
- contract schema validation;
- verdicts for in-region, too-deep, out-of-region and no-contract hits;
- the legacy fallback applies only without contracts;
- `find_intersections` reports violations;
- the V2 spec contracts load with wheel bands resolved.

`tests/test_kestrel_v2.py`. Only tightened or added; no threshold was relaxed:

- Continuity guard: total ≤ 5 → ≤ 2, and fender_front and front_bumper must have 0 candidates.
- Corner-crease test: hood and deck corner lines must keep ≥ 20 sharp edges each, in addition to
  the existing > 0.
- New:
  - the sliver pass drops and collapses nothing;
  - the finish turns no design face over;
  - the tip patches and the rear run-out line are present (residual ≤ 2 mm);
  - intersections follow the contracts (0 unintended, 0 violations).

`tests/test_phase2a1_remediation.py`: the retopology assertion message now includes the failing
checks' measured values. The assertion itself is unchanged.

## Spec keys added (V2 only)

- `panels`: `tip_split`, `tip_seam_power` (1.0), `belt_support_strip`, `mirror_snap_tol`,
  `shrink_fold_guard`, `flange_bisector_glass`, `flange_seam_clearance`, `trim_finish`
- `fascia_v2.round_corners`
- `suspension.liner_bumper_end_trim_deg`
- `underbody_clear_liners`
- `rear.layout_v2.belt_runout_line`
- `interfaces` (17 contracts)
