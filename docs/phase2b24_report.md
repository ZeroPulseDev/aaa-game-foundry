# Phase 2B.2.4: Conforming trims, closed Lane C networks, shell-aware thickness, handle clearance (readiness checkpoint)

Status: **readiness checkpoint passed with recorded limitations**, which opened Phase 2B.3 (Kestrel GT V3,
`docs/phase2b3_report.md`).

Measured values come from `benchmarks/v2/phase2b24/readiness.json`. *Observed* items are my reading of
the renders, not measurements. No realism score is computed. G1 below means aligned cross-boundary
tangents within the measured angle. No G2 or Class-A claim is made.

## Build and reproduce

```
PYTHONPATH=. python references/phase2b24/make_cabin_spec.py       # independent cabin fixture spec (numpy + math only)
PYTHONPATH=. python references/phase2b24/make_door_revision.py    # door-handle revision (one dimension) + prospective calculation
PYTHONPATH=. python -m foundry.modeling.phase2b24 --wait 900      # all evidence; resource-guarded; Blender 5.3 optional (--no-renders)
PYTHONPATH=. python -m pytest -q tests/test_phase2b24.py
```

## 0. Resource-aware execution (Foundry-owned jobs only)

`foundry/resources.py` adds `guard(job, need_gb, ...)`. A heavy Foundry job checks system-wide free memory
and CPU and waits, or declines with a reason. It never lists, inspects, suspends or terminates another
process; a test asserts the module contains no process-control calls. Known peaks are recorded in
`KNOWN_PEAKS_GB`, and the phase2b24 run peaked at 5.58 GB RSS. Setting `FOUNDRY_IGNORE_RESOURCE_GUARD=1`
bypasses the guard explicitly. The guard deferred jobs several times during this phase, because the
machine was shared with other work.

## A. Conforming trim (door / intake)

**Cause.** Inward offset rows of the conforming recess wall bunch at tight slot ends, leaving floor-ring
edges of 0.15–0.26 mm, and every triangulation of that floor then holds a needle. The first fix
(decimating rows against one global spacing) also removed the curvature-graded rows at corners. That
left 8 mm fan triangles across a 3 mm roll, and the cabin shell folded there. The threshold is now
local: each kept vertex is ≥ 0.45 × the finer neighbouring rim spacing, and mitre corners are always kept.

| component / build | faces (tri) | needles | worst area ratio | self-intersections |
|---|---|---|---|---|
| door, 2B.2.3 conform (before) | 25 672 | **2** | 0.00033 | 0 |
| door, 2B.2.4 conform (after) | 25 266 | **0** | 0.00247 | 0 |
| door, legacy band (reference) | 22 024 | 0 | 0.01826 | 0 |
| intake, 2B.2.3 (before) | 16 546 | 0 | 0.0071 | 0 |
| intake, 2B.2.4 (after) | 16 528 | 0 | 0.0138 | 0 |

The matched before/after clay, wire and zebra renders (same cameras) are
`benchmarks/v2/phase2b24/renders/trim_{door,intake}_{before_2b23,after_2b24,legacy_band}_{clay,wire,zebra}_v{0,1}.png`.

*Observed:* zebra stripes on the panel around the recess are continuous before and after. The visual
difference at the recess is small. The star-shaped zipper fans at the recess corners remain (wire), and
a small wedge kink in the zebra remains at the lower inner corner. The needle defect is fixed. **The
corner-fan / wedge-zebra item stays open** (`P2B24_TRIM_CORNER_FANS`).

## B. Lane C closed surface networks (cabin-roof fixture)

New module `foundry/modeling/network.py` adds these ops: `network.build`, `cap`, `enforce_g1`,
`tessellate`, `measure`, `crown_surface` and `fill_loop`. The independent fixture spec
(`references/phase2b24/cabin_roof_spec.json`, numpy + math only, reproducible by test) defines eight ring
patches, four glazing openings (the backlight spans two patch seams), a crowned roof and a belt loop
that is the mating interface with the body.

| contract | result | measured |
|---|---|---|
| C7 belt seat ≤ 0.5 mm | pass | 0.444 mm (mesh→spec), 0.440 mm (spec→mesh) |
| C8 glazing follows outline ≤ 1 mm, flange ≥ 6 mm | pass | outline ≤ 0.283 mm (backlight across 2 seams), flanges 8–9 mm |
| C9 head clearance ≥ 30 mm | pass | 208.4 mm (head proxy as authored: lenient, reported) |
| C10 shell 2.5 mm, never < 1.5 mm, no self-intersection | pass | min 1.552 mm (31.7 % thinned, reported), 0 self-intersections, 0 needles |
| C11 closed variant watertight | pass | χ = 2, 0 non-manifold, 0 needles, 0 self-intersections |

- The G1 joins after `enforce_g1` measure ≤ 0.0135° normal jump (raw 1–1.5°).
- The roof-to-ring seam is a **designed G0 seam** (median 35.7°, max 44.8°), covered by a drip moulding.
  It is reported, not claimed G1.
- Held-out sections give: roof centreline max 1.41 mm, side / pillar / windshield sections ≤ 0.18 mm.

The first run failed C7 (4.02 mm) and C8 (2.9 mm). The ring fit was too coarse, so the sampling was
densified to 49/21 × 25 and the controls to 18/9 × 12. No tolerance was changed.

## C. Lane B shell-aware geometry (`mesh.shell`)

- Local thickness is limited to ≤ 0.8 × the offset-side curvature radius (2-ring quadric; it recovers a
  sphere radius within 0.6 %) and slope-limited.
- A measured guard on the actual offset prevents any inner edge shorter than 20 % of its outer edge, or
  reversed.
- `min_thickness` sets a floor, and `mode="strict"` refuses instead of thinning.

**Helmet benchmark: still INVALID** against its own spec. The requested 4 mm wall is not held everywhere:
5 548 vertices (26 %) are thinned, to a minimum of 0.02 mm at the visor / vent lips. **410 self-intersection
hits remain** (833 in 2B.2.3 with `cage.solidify`). The earlier status sentence in the readiness record
said "without self-intersection", which was wrong. It is now generated from the record's own
measurements (`phase2b24.helmet_status`), and the record notes the correction.

## D. Door handle (C2: 25 mm flat floor kept)

The contract is unchanged (≥ 28 mm depth, ≥ 25 mm flat floor). One dimension was revised prospectively,
before rebuilding: the handle outline height went from 45 to 52 mm (`references/phase2b24/door_handle_revision.json`).
The analytic flat floor rose from 21.874 to 28.874 mm, and depth, draft and radii are unchanged.

| lane | built | depth min | flat floor | status |
|---|---|---|---|---|
| C | yes | 31.94 mm | 29.21 mm | pass (2B.2.3: 21.54 mm fail) |
| B | yes | 31.63 mm | 49.34 mm | pass |

## E. Subdivision parity and evaluator provenance

The policy is recorded in the readiness record. Where numpy-vs-OpenSubdiv parity is not measured within
1e-5 × part size, Blender/OpenSubdiv is authoritative. Each asset records its evaluator.

| asset | parity | authoritative |
|---|---|---|
| fender_B | 3e-7 m (proven) | either |
| door_B | 5e-7 m | either |
| fascia_B | 1.98 mm, NOT proven | Blender/OpenSubdiv; the asset is not accepted |
| helmet_B | 1e-7 m (proven) | the asset is not accepted: invalid benchmark |

The fractional-crease item (`P2B23_FRACTIONAL_CREASE_BLENDER`) and the fascia mismatch
(`P2B23_FASCIA_B_SUBD_MISMATCH`) stay open. The invalid Lane B fascia and helmet are not counted.

## Readiness checkpoint (before V3)

| requirement | status | evidence |
|---|---|---|
| valid trim | met (needles 0, self-intersections 0); corner fans open | §A |
| validated cabin network | met (C7–C11 pass) | §B |
| GLB / FBX round trips | met: cabin_roof re-import 191 208 triangles, 0 non-manifold, 0 zero-area, 0 self-overlap; normals p95 0.020° (GLB), 0.0° (FBX) | `readiness.json` → `exports` |
| corrected handle clearance | met (C: 29.21 mm flat floor) | §D |
| no regression | full suite run under the resource guard; see the V3 report for the exact configuration and counts | `docs/phase2b3_report.md` |
| limitations recorded | yes | backlog `P2B24_*` |

Unsupported, reported honestly:

- The Lane C network has not been shown on a fully closed organic shell (helmet).
- Lane B thin shells at tight lips still self-intersect.
- Fractional-crease parity is unproven.
